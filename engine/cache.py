"""Thread-safe LRU Analysis cache and per-session project isolation.

Implements Claude Sonnet 5.6's caching invariants:
- Cache key incorporates `os.path.normcase(str(root.resolve()))` and a SHA-256 fingerprint
  over `(rel_posix_path, st_size, st_mtime_ns)` of every discovered file, catching edits,
  additions, deletions, and renames.
- Per-path lock prevents concurrent duplicate analyses on cache misses.
- Session project map isolates active workspace selection across concurrent users.
"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import os
from pathlib import Path
import threading

from .analyzer import Analysis, analyze
from .baseline import BASELINE_FILENAME
from .util import IGNORED_DIRS, discover_files, rel


def compute_tree_fingerprint(root: Path) -> str:
    resolved = root.resolve()
    h = hashlib.sha256()
    extra: list[Path] = []
    bfile = resolved / BASELINE_FILENAME
    if bfile.is_file():
        extra.append(bfile)
    for dp, dirs, files in os.walk(resolved):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.startswith(".venv")]
        for f in files:
            if f == "jsconfig.json" or (f.startswith("tsconfig") and f.endswith(".json")):
                extra.append(Path(dp) / f)

    seen_paths: set[Path] = set()
    for p in [*discover_files(resolved), *sorted(extra)]:
        if p in seen_paths:
            continue
        seen_paths.add(p)
        try:
            st = p.stat()
            h.update(f"{rel(resolved, p)}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8"))
        except OSError:
            continue
    return h.hexdigest()


def _norm_root(root: Path) -> str:
    return os.path.normcase(str(root.resolve()))


class AnalysisCache:
    def __init__(self, max_entries: int = 16) -> None:
        self.max_entries = max(1, max_entries)
        self._guard = threading.Lock()
        self._entries: OrderedDict[tuple[str, str], Analysis] = OrderedDict()
        self._key_locks: dict[str, threading.Lock] = {}

    def _lock_for(self, norm_path: str) -> threading.Lock:
        with self._guard:
            lk = self._key_locks.get(norm_path)
            if lk is None:
                lk = threading.Lock()
                self._key_locks[norm_path] = lk
            return lk

    def lock_for(self, root: Path) -> threading.Lock:
        return self._lock_for(_norm_root(root))

    def get(self, root: Path, *, force: bool = False) -> Analysis:
        resolved = root.resolve()
        norm_path = _norm_root(resolved)
        path_lock = self._lock_for(norm_path)

        with path_lock:
            fp = compute_tree_fingerprint(resolved)
            cache_key = (norm_path, fp)

            if not force:
                with self._guard:
                    hit = self._entries.get(cache_key)
                    if hit is not None:
                        self._entries.move_to_end(cache_key)
                        return hit

            fresh = analyze(resolved)
            with self._guard:
                # Evict older fingerprints of the same root so stale snapshots don't linger
                stale_keys = [k for k in self._entries if k[0] == norm_path]
                for sk in stale_keys:
                    self._entries.pop(sk, None)
                self._entries[cache_key] = fresh
                self._entries.move_to_end(cache_key)
                while len(self._entries) > self.max_entries:
                    self._entries.popitem(last=False)
            return fresh


class SessionProjects:
    """Bounded LRU mapping session identifiers to their active project root (or None when empty)."""

    def __init__(self, default_root: Path | None = None, max_sessions: int = 256) -> None:
        self.default_root = default_root.resolve() if default_root is not None else None
        self.max_sessions = max(8, max_sessions)
        self._lock = threading.Lock()
        self._map: OrderedDict[str, Path | None] = OrderedDict()

    def get_root(self, session_key: str) -> Path | None:
        with self._lock:
            if session_key in self._map:
                found = self._map[session_key]
                self._map.move_to_end(session_key)
                return found
            return self.default_root

    def set_root(self, session_key: str, root: Path | None) -> None:
        resolved = root.resolve() if root is not None else None
        with self._lock:
            self._map[session_key] = resolved
            self._map.move_to_end(session_key)
            while len(self._map) > self.max_sessions:
                self._map.popitem(last=False)

    def clear_root(self, session_key: str) -> None:
        self.set_root(session_key, None)
