""""What-If" Architecture Refactoring & Twin Consolidation Simulator.

Allows simulating structural changes BEFORE touching source code:
1. `simulate_move`: Move a function to another file/module and compute coupling delta,
   circular-import delta (Tarjan SCC), and exact import rewrites needed.
2. `simulate_merge_twins`: Consolidate two structural AST clones into one canonical function
   and compute token bloat saved, callers re-routed, and import impact.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from . import models as M
from .analyzer import Analysis


def _file_of(analysis: Analysis, node_id: str) -> str | None:
    n = analysis.graph.nodes.get(node_id)
    return n.file if n else None


def _build_file_import_edges(analysis: Analysis, moved_func: str | None = None, dest_file: str | None = None) -> set[tuple[str, str]]:
    """Derive file -> file dependency edges from symbol calls/uses and explicit imports."""
    edges: set[tuple[str, str]] = set()
    nodes = analysis.graph.nodes

    def eff_file(nid: str) -> str | None:
        if moved_func and nid == moved_func:
            return dest_file
        n = nodes.get(nid)
        return n.file if n else None

    for e in analysis.graph.edges:
        if e.kind in (M.CONTAINS, M.DEFINES, M.BELONGS_TO):
            continue
        sf = eff_file(e.source)
        tf = eff_file(e.target)
        if sf and tf and sf != tf:
            # Skip stale file-level import edge if no symbol edge remains, unless it's a direct file import
            if e.kind == M.IMPORTS and moved_func:
                continue
            edges.add((sf, tf))

    if moved_func is None:
        for e in analysis.graph.edges:
            if e.kind == M.IMPORTS:
                sf, tf = eff_file(e.source), eff_file(e.target)
                if sf and tf and sf != tf:
                    edges.add((sf, tf))
    else:
        # Preserve unaffected file->file imports
        orig_file = _file_of(analysis, moved_func)
        for e in analysis.graph.edges:
            if e.kind == M.IMPORTS:
                sf, tf = _file_of(analysis, e.source), _file_of(analysis, e.target)
                if sf and tf and sf != tf and tf != orig_file and sf != orig_file:
                    edges.add((sf, tf))

    return edges


def _tarjan_sccs(edges: set[tuple[str, str]]) -> list[list[str]]:
    adj: dict[str, list[str]] = defaultdict(list)
    vertices: set[str] = set()
    for u, v in edges:
        adj[u].append(v)
        vertices.update((u, v))

    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    cycles: list[list[str]] = []
    counter = [0]

    for start in sorted(vertices):
        if start in index:
            continue
        work = [(start, iter(adj.get(start, [])))]
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            v, it = work[-1]
            pushed = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(adj.get(w, []))))
                    pushed = True
                    break
                elif w in on_stack:
                    low[v] = min(low[v], index[w])
            if pushed:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1:
                    cycles.append(sorted(comp))
    return cycles


def simulate_move(analysis: Analysis, node_id: str, target_file: str) -> dict[str, Any]:
    node = analysis.graph.nodes.get(node_id)
    if node is None:
        raise KeyError(node_id)
    clean_dest = target_file.strip().replace("\\", "/").lstrip("/")
    if not clean_dest:
        raise ValueError("Target file path is empty")

    orig_file = node.file or ""
    before_edges = _build_file_import_edges(analysis)
    after_edges = _build_file_import_edges(analysis, moved_func=node_id, dest_file=clean_dest)

    before_cycles = _tarjan_sccs(before_edges)
    after_cycles = _tarjan_sccs(after_edges)

    rewrites: list[dict[str, str]] = []
    for e in analysis.graph.edges:
        if e.target == node_id and e.kind in (M.CALLS, M.USES):
            caller = analysis.graph.nodes.get(e.source)
            if caller and caller.file and caller.file != clean_dest:
                rewrites.append(
                    {
                        "file": caller.file,
                        "caller": caller.label,
                        "action": f"Update import of '{node.label}' from '{orig_file}' -> '{clean_dest}'",
                    }
                )
        elif e.source == node_id and e.kind in (M.CALLS, M.USES):
            callee = analysis.graph.nodes.get(e.target)
            if callee and callee.file == orig_file and orig_file != clean_dest:
                rewrites.append(
                    {
                        "file": clean_dest,
                        "caller": node.label,
                        "action": f"Import local helper '{callee.label}' from '{orig_file}' into '{clean_dest}'",
                    }
                )

    delta_edges = len(after_edges) - len(before_edges)
    pct = round((delta_edges / max(1, len(before_edges))) * 100, 1)

    return {
        "action": "move",
        "node": node.to_dict(),
        "from_file": orig_file,
        "to_file": clean_dest,
        "coupling_before": len(before_edges),
        "coupling_after": len(after_edges),
        "coupling_delta": delta_edges,
        "coupling_delta_pct": pct,
        "cycles_before": before_cycles,
        "cycles_after": after_cycles,
        "cycles_delta": len(after_cycles) - len(before_cycles),
        "import_rewrites": rewrites,
        "verdict": (
            "improved"
            if len(after_cycles) < len(before_cycles) or (len(after_cycles) == len(before_cycles) and delta_edges <= 0)
            else "caution"
        ),
    }


def simulate_merge_twins(analysis: Analysis, keep_id: str, remove_id: str) -> dict[str, Any]:
    keep = analysis.graph.nodes.get(keep_id)
    rem = analysis.graph.nodes.get(remove_id)
    if not keep or not rem:
        raise KeyError("Unknown twin node")

    cross_lang = keep.lang != rem.lang
    rerouted: list[dict[str, str]] = []
    for e in analysis.graph.edges:
        if e.target == remove_id and e.kind in (M.CALLS, M.USES):
            caller = analysis.graph.nodes.get(e.source)
            if caller:
                rerouted.append(
                    {
                        "caller": caller.label,
                        "file": caller.file or "",
                        "action": (
                            f"Replace local {rem.lang} logic with API call to backend '{keep.label}'"
                            if cross_lang
                            else f"Re-point call from '{rem.label}' -> '{keep.label}' ({keep.file})"
                        ),
                    }
                )

    saved_tokens = int(rem.meta.get("tokens") or 0)
    return {
        "action": "merge_twins",
        "keep": keep.to_dict(),
        "remove": rem.to_dict(),
        "cross_language": cross_lang,
        "saved_ast_tokens": saved_tokens,
        "eliminated_clones": sum(
            1 for c in analysis.graph.clones if remove_id in (c.a, c.b)
        ),
        "rerouted_callers": rerouted,
        "verdict": "improved",
    }
