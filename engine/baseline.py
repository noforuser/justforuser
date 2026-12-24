"""Baseline suppression file (`.jfu-baseline.json`) for structural AST clones.

Following Claude Sonnet 5.6's design notes:
- Keys are canonical sorted pairs `[id_a, id_b]` using POSIX relative paths + qualnames.
- Also records each function's structural token count (`tokens_a`, `tokens_b`) so if a
  baselined clone diverges significantly in size (>35% token delta), it re-surfaces
  instead of staying silently hidden forever.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Clone, Graph

BASELINE_FILENAME = ".jfu-baseline.json"


def pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def build_baseline_payload(graph: Graph) -> dict[str, Any]:
    entries = []
    for c in sorted(graph.clones, key=lambda x: pair_key(x.a, x.b)):
        ka, kb = pair_key(c.a, c.b)
        na = graph.nodes.get(ka)
        nb = graph.nodes.get(kb)
        entries.append(
            {
                "a": ka,
                "b": kb,
                "kind": c.kind,
                "tokens_a": int((na.meta.get("tokens") if na else 0) or 0),
                "tokens_b": int((nb.meta.get("tokens") if nb else 0) or 0),
            }
        )
    return {"version": 1, "clones": entries}


def write_baseline(graph: Graph, path: Path) -> Path:
    payload = build_baseline_payload(graph)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _safe_int(val: Any) -> int:
    try:
        return int(val or 0)
    except (TypeError, ValueError):
        return 0


def load_baseline_index(path: Path) -> dict[tuple[str, str], tuple[int, int]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    clones_raw = raw.get("clones")
    if not isinstance(clones_raw, list):
        return {}
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for item in clones_raw:
        if isinstance(item, dict) and "a" in item and "b" in item:
            ka, kb = pair_key(str(item["a"]), str(item["b"]))
            ta = _safe_int(item.get("tokens_a"))
            tb = _safe_int(item.get("tokens_b"))
            out[(ka, kb)] = (ta, tb)
    return out


def is_suppressed_by_baseline(
    clone: Clone,
    graph: Graph,
    baseline_idx: dict[tuple[str, str], tuple[int, int]],
) -> bool:
    if not baseline_idx:
        return False
    ka, kb = pair_key(clone.a, clone.b)
    recorded = baseline_idx.get((ka, kb))
    if recorded is None:
        return False
    rec_ta, rec_tb = recorded
    if rec_ta > 0 and rec_tb > 0:
        na = graph.nodes.get(ka)
        nb = graph.nodes.get(kb)
        cur_ta = int((na.meta.get("tokens") if na else 0) or 0)
        cur_tb = int((nb.meta.get("tokens") if nb else 0) or 0)
        if cur_ta and abs(cur_ta - rec_ta) / rec_ta > 0.35:
            return False
        if cur_tb and abs(cur_tb - rec_tb) / rec_tb > 0.35:
            return False
    return True
