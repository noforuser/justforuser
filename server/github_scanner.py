"""Safe public GitHub repository downloader & sandbox extractor.

Streams repository zipballs from GitHub without requiring `git` inside the container,
enforcing strict owner/repo allowlist validation, download byte caps, file-count caps,
and Zip-Slip path traversal protection.
"""
from __future__ import annotations

import contextlib
import io
import re
import shutil
import ssl
from typing import Any, Callable
import zipfile
from pathlib import Path

import httpx

from engine.baseline import BASELINE_FILENAME
from engine.util import (
    GO_EXT, JAVA_EXT, JS_EXT, PRISMA_EXT, PY_EXT, SQL_EXT, TS_EXT, is_compose_file, is_env_file,
)

_SLUG_PART = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GH_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+)(?:/tree/([^/\s#?]+))?",
    re.I,
)

ALLOWED_EXTS = PY_EXT | JS_EXT | TS_EXT | JAVA_EXT | GO_EXT | SQL_EXT | PRISMA_EXT
MAX_ZIP_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_EXTRACTED_FILES = 1200


def parse_github_target(raw: str) -> tuple[str, str, str | None]:
    """Parse `https://github.com/owner/repo` or `owner/repo` -> `(owner, repo, ref)`."""
    s = raw.strip().rstrip("/")
    ref: str | None = None
    m = _GH_URL_RE.match(s)
    if m:
        owner, repo, ref = m.group(1), m.group(2), m.group(3)
    elif "/" in s and "://" not in s and s.count("/") == 1:
        owner, repo = s.split("/", 1)
    else:
        raise ValueError("Invalid GitHub repository URL or owner/repo slug.")

    if repo.endswith(".git"):
        repo = repo[:-4]

    if (
        not _SLUG_PART.match(owner)
        or not _SLUG_PART.match(repo)
        or owner in (".", "..")
        or repo in (".", "..")
    ):
        raise ValueError("Invalid GitHub owner or repository name.")

    if ref and not _SLUG_PART.match(ref):
        raise ValueError("Invalid branch or ref name.")

    return owner, repo, ref


def extract_zip_safely(zip_bytes: bytes, dest_dir: Path) -> int:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_dir.resolve()

    extracted = 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        file_infos = [i for i in zf.infolist() if not i.is_dir()]
        top_roots = {Path(i.filename).parts[0] for i in file_infos if len(Path(i.filename).parts) > 1}
        has_root_files = any(len(Path(i.filename).parts) == 1 for i in file_infos)
        strip_wrapper = (len(top_roots) == 1 and not has_root_files)

        for info in file_infos:
            if extracted >= MAX_EXTRACTED_FILES:
                break
            if info.file_size > 1_000_000:
                continue

            parts = Path(info.filename).parts
            rel_parts = parts[1:] if (strip_wrapper and len(parts) > 1) else parts
            if not rel_parts:
                continue
            if any(p in (".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__") for p in rel_parts):
                continue

            fname = rel_parts[-1]
            ext = Path(fname).suffix.lower()
            is_cfg = (
                fname in (BASELINE_FILENAME, "jsconfig.json")
                or (fname.startswith("tsconfig") and fname.endswith(".json"))
            )
            if not (ext in ALLOWED_EXTS or is_env_file(fname) or is_compose_file(fname) or is_cfg):
                continue

            out_path = (dest_resolved / Path(*rel_parts)).resolve()
            if not out_path.is_relative_to(dest_resolved):
                raise ValueError("Archive entry attempted path traversal.")

            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src:
                out_path.write_bytes(src.read(1_000_000))
            extracted += 1

    return extracted


def fetch_github_repo(
    raw_target: str,
    cache_base: Path | None = None,
    guard: Callable[[Path], Any] | None = None,
) -> tuple[Path, str]:
    owner, repo, ref = parse_github_target(raw_target)
    base_dir = (cache_base or (Path.home() / ".justforuser" / "github_repos")).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)

    slug = f"{owner}/{repo}"
    dest = base_dir / f"{owner}__{repo}"

    api_url = f"https://api.github.com/repos/{owner}/{repo}/zipball" + (f"/{ref}" if ref else "")
    ctx = ssl.create_default_context()

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "justforuser-analyzer/0.3",
    }

    buf = io.BytesIO()
    with httpx.Client(verify=ctx, follow_redirects=True, timeout=25.0) as client:
        with client.stream("GET", api_url, headers=headers) as resp:
            if resp.status_code == 404:
                raise LookupError(f"GitHub repository '{slug}' not found or is private.")
            if resp.status_code != 200:
                raise RuntimeError(f"GitHub returned HTTP {resp.status_code} for '{slug}'.")
            total = 0
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > MAX_ZIP_BYTES:
                    raise ValueError("Repository archive exceeds 25 MB public scan limit.")
                buf.write(chunk)

    lock_ctx = guard(dest) if guard is not None else contextlib.nullcontext()
    with lock_ctx:
        count = extract_zip_safely(buf.getvalue(), dest)
    if count == 0:
        raise ValueError(f"No supported source files found in '{slug}'.")
    return dest, slug
