""""What-If" Architecture Refactoring & Twin Consolidation Simulator.

Parity-locked with `web/src/whatif.ts`:
- Preserves cross-file import edges when other non-moved symbols in the origin file
  still reference the target file (or when unaffected files import each other).
- Uses identical 3-tier verdict rules (`improved` | `neutral` | `caution`).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from . import models as M
from .analyzer import Analysis


def _build_file_import_edges(
    analysis: Analysis,
    moved_func: str | None = None,
    dest_file: str | None = None,
) -> set[tuple[str, str]]:
    edges: set[tuple[str, str]] = set()
    nodes = analysis.graph.nodes

    def eff_file(nid: str) -> str | None:
        if moved_func and nid == moved_func:
            return dest_file
        n = nodes.get(nid)
        return n.file if n else None

    orig_file = (nodes[moved_func].file if (moved_func and moved_func in nodes) else None)

    # 1) Symbol-level edges always reflect post-move file locations
    symbol_file_pairs: set[tuple[str, str]] = set()
    for e in analysis.graph.edges:
        if e.kind in (M.CONTAINS, M.DEFINES, M.BELONGS_TO, M.IMPORTS):
            continue
        sf = eff_file(e.source)
        tf = eff_file(e.target)
        if sf and tf and sf != tf:
            edges.add((sf, tf))
            symbol_file_pairs.add((sf, tf))

    # 2) File-level IMPORTS edges: keep unless they involved `orig_file` AND no remaining
    #    symbol-level edge connects those two files anymore, while tracking if `orig_file`
    #    only imported `tf` for `moved_func`.
    moved_callees_files: set[str] = set()
    moved_callers_files: set[str] = set()
    if moved_func:
        for e in analysis.graph.edges:
            if e.kind in (M.CONTAINS, M.DEFINES, M.BELONGS_TO, M.IMPORTS):
                continue
            if e.source == moved_func:
                tf = nodes.get(e.target).file if nodes.get(e.target) else None
                if tf and tf != orig_file:
                    moved_callees_files.add(tf)
            elif e.target == moved_func:
                sf = nodes.get(e.source).file if nodes.get(e.source) else None
                if sf and sf != orig_file:
                    moved_callers_files.add(sf)

    for e in analysis.graph.edges:
        if e.kind != M.IMPORTS:
            continue
        sn = nodes.get(e.source)
        tn = nodes.get(e.target)
        sf = sn.file if sn else None
        tf = tn.file if tn else None
        if not sf or not tf or sf == tf:
            continue
        if moved_func and orig_file:
            # Drop `orig_file -> tf` only if `moved_func` used `tf` and nothing else in `orig_file` uses `tf`
            if sf == orig_file and tf in moved_callees_files and (orig_file, tf) not in symbol_file_pairs:
                continue
            # Drop `sf -> orig_file` only if `sf` called `moved_func` and nothing else in `sf` uses `orig_file`
            if tf == orig_file and sf in moved_callers_files and (sf, orig_file) not in symbol_file_pairs:
                continue
        edges.add((sf, tf))

    # 3) If `moved_func` still calls helpers that remain in `orig_file`, `dest_file` now depends on `orig_file`
    if moved_func and orig_file and dest_file and orig_file != dest_file:
        for e in analysis.graph.edges:
            if e.source == moved_func and e.kind in (M.CALLS, M.USES):
                tn = nodes.get(e.target)
                if tn and tn.file == orig_file:
                    edges.add((dest_file, orig_file))

    return edges


# jfu:ignore distinct edge-set Tarjan simulator paired with web/src/whatif.ts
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


def compute_verdict(cycles_delta: int, coupling_delta: int) -> str:
    if cycles_delta < 0 or (cycles_delta == 0 and coupling_delta < 0):
        return "improved"
    if cycles_delta > 0 or coupling_delta > 0:
        return "caution"
    return "neutral"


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
                        "kind": "caller",
                        "action": f"Update import of '{node.label}' from '{orig_file}' -> '{clean_dest}'",
                    }
                )
        elif e.source == node_id and e.kind in (M.CALLS, M.USES):
            callee = analysis.graph.nodes.get(e.target)
            if callee and callee.file == orig_file and orig_file != clean_dest:
                rewrites.append(
                    {
                        "file": clean_dest,
                        "caller": callee.label,
                        "kind": "callee",
                        "action": f"Import local helper '{callee.label}' from '{orig_file}' into '{clean_dest}'",
                    }
                )

    delta_edges = len(after_edges) - len(before_edges)
    cycles_delta = len(after_cycles) - len(before_cycles)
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
        "cycles_delta": cycles_delta,
        "import_rewrites": rewrites,
        "verdict": compute_verdict(cycles_delta, delta_edges),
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
    eliminated = sum(1 for c in analysis.graph.clones if remove_id in (c.a, c.b))
    return {
        "action": "merge_twins",
        "keep": keep.to_dict(),
        "remove": rem.to_dict(),
        "cross_language": cross_lang,
        "saved_ast_tokens": saved_tokens,
        "eliminated_clones": eliminated,
        "rerouted_callers": rerouted,
        "verdict": "improved" if (saved_tokens > 0 or eliminated > 0) else "neutral",
    }
