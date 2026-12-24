"""Git diff & Pull Request Blast Radius Shield (`jfu diff`).

Maps unified diff hunks (`@@ -old +new @@`) to graph nodes, computes combined
cross-stack blast radius, and flags structural AST twins that were NOT updated
alongside their modified counterpart.
"""
from __future__ import annotations

import re
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import models as M
from .analyzer import Analysis

_DIFF_FILE_RE = re.compile(r"^\+\+\+\s+(?:b/)?(.+)$")
_HUNK_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,(\d+))?\s+@@")
_SAFE_REF_RE = re.compile(r"^[A-Za-z0-9_./~^@{}:\-]+$")


def validate_git_ref(base: str) -> str:
    ref = base.strip()
    if not ref or ref.startswith("-") or ".." in ref and "..." in ref and False:
        raise ValueError(f"Invalid git ref: {base}")
    if ref.startswith("-") or len(ref) > 120 or not _SAFE_REF_RE.match(ref):
        raise ValueError(f"Invalid git ref: {base}")
    return ref


def parse_unified_diff(diff_text: str) -> dict[str, list[tuple[int, int]]]:
    """Return `{rel_posix_path: [(start_line, end_line), ...]}` from unified diff text."""
    changes: dict[str, list[tuple[int, int]]] = defaultdict(list)
    current_file: str | None = None

    for raw in diff_text.splitlines():
        fm = _DIFF_FILE_RE.match(raw)
        if fm:
            path = fm.group(1).strip().replace("\\", "/")
            current_file = None if path == "/dev/null" else path
            continue
        hm = _HUNK_RE.match(raw)
        if hm and current_file:
            start = int(hm.group(1))
            count = int(hm.group(2)) if hm.group(2) is not None else 1
            end = max(start, start + count - 1)
            changes[current_file].append((start, end))

    return dict(changes)


# A windowed (no-console) executable has no usable stdin, and each git call would
# otherwise flash a console window on Windows.
_GIT_PROC_KWARGS = {
    "stdin": subprocess.DEVNULL,
    "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
}


def run_git_diff(root: Path, base: str = "HEAD~1") -> str:
    """Collect unified diff against `base` safely (rejects flag injection, uses --relative)."""
    ref = validate_git_ref(base)
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", "diff", "--relative", "--unified=0", ref, "--"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            **_GIT_PROC_KWARGS,
        )
    except OSError:
        return ""

    if proc.returncode == 0:
        return proc.stdout

    # Only fall back on default HEAD~1 when the repo has a single commit
    if ref == "HEAD~1":
        try:
            cnt = subprocess.run(
                ["git", "rev-list", "--count", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                **_GIT_PROC_KWARGS,
            )
            if cnt.returncode == 0 and cnt.stdout.strip() == "1":
                show = subprocess.run(
                    ["git", "-c", "core.quotepath=false", "show", "--relative", "--format=", "--unified=0", "HEAD", "--"],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15,
                    check=False,
                    **_GIT_PROC_KWARGS,
                )
                return show.stdout if show.returncode == 0 else ""
        except OSError:
            return ""

    raise ValueError(proc.stderr.strip() or f"Invalid git base ref: {ref}")


def _overlaps(n_start: int, n_end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(not (r_end < n_start or r_start > n_end) for r_start, r_end in ranges)


def analyze_diff(analysis: Analysis, diff_text: str) -> dict[str, Any]:
    changed_ranges = parse_unified_diff(diff_text)
    touched_ids: set[str] = set()

    for n in analysis.graph.nodes.values():
        if not n.file or n.file not in changed_ranges:
            continue
        if n.kind == M.FILE:
            continue
        start = n.line or 1
        end = n.end_line or start
        if _overlaps(start, end, changed_ranges[n.file]):
            touched_ids.add(n.id)

    # Fallback to file node if top-level code changed outside specific symbols
    for fpath in changed_ranges:
        fid = f"file:{fpath}"
        if fid in analysis.graph.nodes and not any(
            analysis.graph.nodes[tid].file == fpath for tid in touched_ids
        ):
            touched_ids.add(fid)

    combined_affected: dict[str, dict[str, Any]] = {}
    for tid in sorted(touched_ids):
        imp = analysis.impact(tid)
        for aff in imp["affected"]:
            if aff["id"] in touched_ids:
                continue
            prev = combined_affected.get(aff["id"])
            if prev is None or aff["depth"] < prev["depth"]:
                combined_affected[aff["id"]] = {**aff, "triggered_by": tid}

    # Forgotten Twin Check: A was modified in diff, its twin B was NOT modified!
    unupdated_twins: list[dict[str, Any]] = []
    for c in analysis.graph.clones:
        for modified_id, twin_id in ((c.a, c.b), (c.b, c.a)):
            if modified_id in touched_ids and twin_id not in touched_ids:
                mn = analysis.graph.nodes[modified_id]
                tn = analysis.graph.nodes[twin_id]
                unupdated_twins.append(
                    {
                        "modified": modified_id,
                        "modified_label": mn.label,
                        "modified_file": mn.file,
                        "twin": twin_id,
                        "twin_label": tn.label,
                        "twin_file": tn.file,
                        "twin_line": tn.line,
                        "kind": c.kind,
                        "similarity": c.similarity,
                    }
                )

    by_layer: dict[str, int] = defaultdict(int)
    for item in combined_affected.values():
        by_layer[item["layer"] or "other"] += 1

    score = len(combined_affected) + 5 * len(unupdated_twins) + 3 * max(0, len(by_layer) - 1)
    risk = "high" if score >= 12 or unupdated_twins else ("medium" if score >= 4 else "low")

    return {
        "changed_files": list(changed_ranges.keys()),
        "touched_nodes": [analysis.graph.nodes[i].to_dict() for i in sorted(touched_ids)],
        "affected": sorted(combined_affected.values(), key=lambda x: (x["depth"], x["label"])),
        "unupdated_twins": unupdated_twins,
        "by_layer": dict(by_layer),
        "risk": risk,
    }


PR_COMMENT_MARKER = "<!-- justforuser-pr-shield -->"
MAX_MARKDOWN_CHARS = 58_000


def _esc_md(val: object) -> str:
    s = str(val or "").replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")
    # Prevent accidental GitHub @user / @team mentions in symbol or path names
    return s.replace("@", "@\u200b")


def format_diff_markdown(res: dict[str, Any], base: str = "HEAD~1") -> str:
    risk = str(res.get("risk", "low")).upper()
    twins = res.get("unupdated_twins") or []
    affected = res.get("affected") or []
    touched = res.get("touched_nodes") or []
    changed_files = res.get("changed_files") or []

    lines: list[str] = [
        PR_COMMENT_MARKER,
        f"## `justforuser` PR Blast Radius & Twin Shield (`{_esc_md(base)}`)",
        "",
        f"- **Risk:** `{risk}`",
        f"- **Changed files:** `{len(changed_files)}` · **Touched symbols:** `{len(touched)}`",
        f"- **Downstream affected nodes:** `{len(affected)}` · **Unupdated AST twins:** `{len(twins)}`",
        "",
    ]

    if twins:
        lines.extend(
            [
                "### Unupdated Structural Twins Detected",
                "The following functions share the same normalized AST logic skeleton as code modified in this PR, "
                "but were **not** updated:",
                "",
                "| Modified Symbol | Unupdated Twin | Location | Match |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )
        for tw in twins[:40]:
            pct = f"{round(float(tw.get('similarity', 0)) * 100)}%"
            loc = f"{tw.get('twin_file') or ''}:{tw.get('twin_line') or '?'}"
            lines.append(
                f"| `{_esc_md(tw.get('modified_label'))}` (`{_esc_md(tw.get('modified_file'))}`) "
                f"| `{_esc_md(tw.get('twin_label'))}` | `{_esc_md(loc)}` | **{pct}** `{_esc_md(tw.get('kind'))}` |"
            )
        lines.append("")

    if affected:
        lines.extend(
            [
                "### Cross-Stack Blast Radius",
                "| Hop | Layer | Symbol / Endpoint | Location |",
                "| :---: | :--- | :--- | :--- |",
            ]
        )
        for item in affected[:45]:
            loc = f"{item.get('file')}:{item.get('line')}" if item.get("file") and item.get("line") else (item.get("file") or "-")
            lines.append(
                f"| `{item.get('depth')}` | `{_esc_md(item.get('layer') or '-')}` "
                f"| `{_esc_md(item.get('label'))}` | `{_esc_md(loc)}` |"
            )
        if len(affected) > 45:
            lines.append(f"\n*…and {len(affected) - 45} additional downstream nodes.*")
        lines.append("")

    if not twins and not affected:
        lines.append("_No cross-layer dependents or unupdated structural twins impacted by this diff._\n")

    body = "\n".join(lines)
    if len(body) > MAX_MARKDOWN_CHARS:
        body = body[:MAX_MARKDOWN_CHARS] + "\n\n*(Output truncated to fit GitHub comment limit.)*\n"
    return body
