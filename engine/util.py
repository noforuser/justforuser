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
        return p.read_text(encoding="utf-8")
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
