"""Shared helpers: file discovery, URL/path normalization, SQL reference extraction."""
from __future__ import annotations

import os
import re
from pathlib import Path

IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    "dist", "build", ".next", ".nuxt", "out", "coverage", ".pytest_cache", ".mypy_cache",
    ".idea", ".vscode", "site-packages", ".tox", ".turbo", ".cache",
}

PY_EXT = {".py"}
JS_EXT = {".js", ".jsx", ".mjs", ".cjs"}
TS_EXT = {".ts", ".tsx", ".mts", ".cts"}
JAVA_EXT = {".java"}
GO_EXT = {".go"}
SQL_EXT = {".sql"}
PRISMA_EXT = {".prisma"}
MAX_FILE_BYTES = 1_000_000


def is_env_file(name: str) -> bool:
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def is_compose_file(name: str) -> bool:
    n = name.lower()
    return (n.startswith("docker-compose") or n.startswith("compose")) and n.endswith((".yml", ".yaml"))


def discover_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".venv")]
        for fn in filenames:
            p = Path(dirpath) / fn
            ext = p.suffix.lower()
            if (
                ext in PY_EXT | JS_EXT | TS_EXT | JAVA_EXT | GO_EXT | SQL_EXT | PRISMA_EXT
                or is_env_file(fn)
                or is_compose_file(fn)
            ):
                try:
                    if p.stat().st_size <= MAX_FILE_BYTES:
                        out.append(p)
                except OSError:
                    pass
    return sorted(out)


def rel(root: Path, p: Path) -> str:
    return p.relative_to(root).as_posix()


def read_text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return p.read_text(encoding="latin-1")


# ---------------------------------------------------------------- URL paths

_PARAM_PATTERNS = [
    re.compile(r"\{[^}/]*\}"),        # {id}  {}  (FastAPI / normalized templates)
    re.compile(r"<[^>/]*>"),          # <int:id> (Flask)
    re.compile(r"(?<=/):[A-Za-z_]\w*"),  # :id (Express)
]


def normalize_path(path: str) -> str | None:
    """Normalize a route/URL path so backend routes and frontend calls can be matched.

    ``/api/users/{user_id}``, ``/api/users/:id``, ``${BASE}/api/users/${id}`` -> ``/api/users/{}``
    Returns None if this doesn't look like an HTTP path.
    """
    if not path:
        return None
    p = path.strip()
    p = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]+", "", p)  # strip scheme://host
    p = p.split("?", 1)[0].split("#", 1)[0]
    for pat in _PARAM_PATTERNS:
        p = pat.sub("{}", p)
    # leading template base url: "{}/api/x" -> "/api/x"
    while p.startswith("{}/"):
        p = p[2:]
    if p == "{}":
        return None
    if not p.startswith("/"):
        if "/" not in p or " " in p:
            return None
        p = "/" + p
    p = re.sub(r"/{2,}", "/", p)
    if len(p) > 1:
        p = p.rstrip("/")
    return p


def paths_match(route: str, call: str) -> bool:
    if route == call:
        return True
    rs, cs = route.strip("/").split("/"), call.strip("/").split("/")
    if len(rs) != len(cs):
        return False
    return all(a == b or a == "{}" or b == "{}" for a, b in zip(rs, cs))


# ---------------------------------------------------------------- SQL refs

_SQL_STMT = re.compile(
    r"(?:\bselect\b[\s\S]+?\bfrom\b|\binsert\s+into\b|\bupdate\s+[`\"\[]?[A-Za-z_]\w*[`\"\]]?\s+set\b|"
    r"\bdelete\s+from\b|\bcreate\s+table\b|\balter\s+table\b)",
    re.I,
)
_SQL_TABLE_REF = re.compile(
    r"\b(?:from|join|into|update|table)\s+(?:if\s+(?:not\s+)?exists\s+)?[`\"\[]?([A-Za-z_][\w.]*)[`\"\]]?",
    re.I,
)
_SQL_WORD = re.compile(r"[A-Za-z_]\w*")
SQL_KEYWORDS = {
    "select", "from", "where", "and", "or", "not", "null", "insert", "into", "values", "update",
    "set", "delete", "join", "left", "right", "inner", "outer", "on", "as", "order", "by", "group",
    "limit", "offset", "having", "create", "table", "if", "exists", "returning", "distinct", "count",
    "sum", "avg", "min", "max", "in", "is", "like", "asc", "desc", "primary", "key", "references",
    "the", "a", "an", "any", "all",
}


def looks_like_sql(s: str) -> bool:
    return bool(_SQL_STMT.search(s)) and bool(_SQL_TABLE_REF.search(s))


def sql_tables(s: str) -> list[str]:
    out = []
    for m in _SQL_TABLE_REF.finditer(s):
        name = m.group(1).split(".")[-1].lower()
        if name and name not in SQL_KEYWORDS:
            out.append(name)
    return out


def sql_words(s: str) -> set[str]:
    return {w.lower() for w in _SQL_WORD.findall(s)} - SQL_KEYWORDS


_CREATE_TABLE = re.compile(
    r"create\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([A-Za-z_][\w.]*)[`\"\]]?\s*\((.*?)\)\s*;",
    re.I | re.S,
)
_CONSTRAINT_START = {"primary", "foreign", "unique", "constraint", "check", "key", "index"}


def parse_schema(sql: str) -> list[tuple[str, int, list[tuple[str, int]]]]:
    """Return [(table, line, [(column, line), ...])] for CREATE TABLE statements."""
    out = []
    for m in _CREATE_TABLE.finditer(sql):
        table = m.group(1).split(".")[-1].lower()
        tline = sql.count("\n", 0, m.start()) + 1
        body_start = m.start(2)
        cols = []
        depth, start = 0, 0
        body = m.group(2)
        parts: list[tuple[str, int]] = []
        for i, ch in enumerate(body):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append((body[start:i], start))
                start = i + 1
        parts.append((body[start:], start))
        for text, off in parts:
            t = text.strip()
            if not t:
                continue
            first = re.split(r"\s+", t, 1)[0].strip('`"[]')
            if first.lower() in _CONSTRAINT_START:
                continue
            cline = sql.count("\n", 0, body_start + off + (len(text) - len(text.lstrip()))) + 1
            cols.append((first.lower(), cline))
        out.append((table, tline, cols))
    return out


# ---------------------------------------------------------------- JSONC / tsconfig & field names

def normalize_field_key(name: str) -> str:
    """Case- and underscore-insensitive key so `full_name`, `fullName`, `user_id`, `userID` align."""
    return name.replace("_", "").lower()


def join_url_paths(*parts: str) -> str:
    cleaned = [p.strip("/") for p in parts if p and p.strip("/")]
    return "/" + "/".join(cleaned) if cleaned else "/"


def strip_jsonc(raw: str) -> str:
    """Strip `//` and `/* */` comments and trailing commas WITHOUT corrupting string literals like `"@/*"`."""
    out: list[str] = []
    i, n = 0, len(raw)
    in_str = False
    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(raw[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue

        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] not in "\r\n":
                i += 1
        elif ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1

    # Remove trailing commas outside strings
    cleaned = "".join(out)
    res: list[str] = []
    i, n = 0, len(cleaned)
    in_str = False
    while i < n:
        ch = cleaned[i]
        if in_str:
            res.append(ch)
            if ch == "\\" and i + 1 < n:
                res.append(cleaned[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            res.append(ch)
            i += 1
        elif ch == ",":
            j = i + 1
            while j < n and cleaned[j] in " \t\r\n":
                j += 1
            if j < n and cleaned[j] in "}]":
                i += 1
                continue
            res.append(ch)
            i += 1
        else:
            res.append(ch)
            i += 1
    return "".join(res)


def load_tsconfig_paths(root: Path) -> list[tuple[str, str, dict[str, list[str]]]]:
    """Discover tsconfig/jsconfig files and return `[(scope_dir_posix, base_dir_posix, paths_dict)]`."""
    import json
    import posixpath

    configs: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".venv")]
        for fn in filenames:
            if fn == "jsconfig.json" or (fn.startswith("tsconfig") and fn.endswith(".json")):
                configs.append(Path(dirpath) / fn)

    def read_cfg(cfg_path: Path, seen: set[Path]) -> tuple[str | None, dict[str, list[str]]]:
        resolved = cfg_path.resolve()
        if resolved in seen or not resolved.is_file():
            return None, {}
        seen.add(resolved)
        try:
            data = json.loads(strip_jsonc(read_text(resolved)))
        except Exception:
            return None, {}
        if not isinstance(data, dict):
            return None, {}

        parent_base: str | None = None
        parent_paths: dict[str, list[str]] = {}
        ext = data.get("extends")
        ext_list = [ext] if isinstance(ext, str) else (ext if isinstance(ext, list) else [])
        for ext_item in ext_list:
            if isinstance(ext_item, str) and (ext_item.startswith(".") or "/" in ext_item):
                cand = (resolved.parent / ext_item)
                if cand.is_dir():
                    cand = cand / "tsconfig.json"
                elif not cand.is_file():
                    cand_json = Path(str(cand) + ".json")
                    if cand_json.is_file():
                        cand = cand_json
                pb, pp = read_cfg(cand, seen)
                if pb is not None:
                    parent_base = pb
                parent_paths.update(pp)

        raw_co = data.get("compilerOptions")
        co = raw_co if isinstance(raw_co, dict) else {}
        raw_base = co.get("baseUrl")
        if isinstance(raw_base, str):
            base_abs = (resolved.parent / raw_base).resolve()
            base_rel = rel(root, base_abs) if (base_abs == root or root in base_abs.parents) else ""
        elif parent_base is not None:
            base_rel = parent_base
        else:
            # TypeScript 4.1+: `paths` without `baseUrl` resolves relative to the tsconfig directory
            base_rel = rel(root, resolved.parent) if resolved.parent != root else ""

        merged_paths = dict(parent_paths)
        raw_paths = co.get("paths")
        if isinstance(raw_paths, dict):
            for k, v in raw_paths.items():
                if isinstance(v, list):
                    merged_paths[str(k)] = [str(item) for item in v if isinstance(item, str)]
        return base_rel, merged_paths

    out: list[tuple[str, str, dict[str, list[str]]]] = []
    for cfg in sorted(configs):
        scope_dir = rel(root, cfg.parent) if cfg.parent != root else ""
        base_rel, paths_map = read_cfg(cfg, set())
        if paths_map or base_rel is not None:
            out.append((scope_dir, posixpath.normpath(base_rel or ".").lstrip("./"), paths_map))
    # Sort most-specific directory first
    out.sort(key=lambda item: -len(item[0]))
    return out
