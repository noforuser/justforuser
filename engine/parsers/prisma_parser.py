"""Prisma schema (`schema.prisma`) parser producing `(table, line, [(column, line)])` tuples."""
from __future__ import annotations

import re

_MODEL_RE = re.compile(r"\bmodel\s+([A-Za-z_]\w*)\s*\{([^}]*)\}", re.S)
_MAP_TABLE_RE = re.compile(r'@@map\(\s*"([^"]+)"\s*\)')
_MAP_FIELD_RE = re.compile(r'@map\(\s*"([^"]+)"\s*\)')
_SCALAR_TYPES = {
    "string", "int", "bigint", "float", "decimal", "boolean", "datetime", "json", "bytes",
}


def parse_prisma(text: str) -> list[tuple[str, int, list[tuple[str, int]]]]:
    models: list[tuple[str, int, list[tuple[str, int]]]] = []
    model_names = {m.group(1) for m in _MODEL_RE.finditer(text)}

    for m in _MODEL_RE.finditer(text):
        raw_name = m.group(1)
        body = m.group(2)
        tline = text.count("\n", 0, m.start()) + 1
        mapped = _MAP_TABLE_RE.search(body)
        table = (mapped.group(1) if mapped else raw_name).lower()

        body_start = m.start(2)
        cols: list[tuple[str, int]] = []
        offset = 0
        for raw_line in body.splitlines(keepends=True):
            stripped = raw_line.strip()
            line_no = text.count("\n", 0, body_start + offset) + 1
            offset += len(raw_line)
            if not stripped or stripped.startswith(("//", "@@")):
                continue
            parts = stripped.split()
            if len(parts) < 2:
                continue
            fname, ftype = parts[0], parts[1].rstrip("?[]")
            # Skip relation array/object virtual fields unless scalar or foreign key scalar
            if ftype in model_names and not stripped[len(fname):].lstrip().startswith(tuple(_SCALAR_TYPES)):
                if ftype.lower() not in _SCALAR_TYPES:
                    continue
            fmap = _MAP_FIELD_RE.search(stripped)
            col_name = (fmap.group(1) if fmap else fname).lower()
            cols.append((col_name, line_no))

        models.append((table, tline, cols))
    return models
