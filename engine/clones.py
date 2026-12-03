"""Structural clone detection on language-neutral AST token streams.

* exact           : identical structure (identifiers / literal values renamed) in the same language
* near            : high shingle similarity in the same language (statements added/removed/reordered)
* cross-language  : same logic re-implemented in another language (e.g. Python backend vs TS frontend)
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

SHINGLE = 4


@dataclass
class FuncSig:
    node_id: str
    lang: str
    tokens: list[str]


def _shingles(tokens: list[str], k: int = SHINGLE) -> set[tuple[str, ...]]:
    if len(tokens) < k:
        return {tuple(tokens)}
    return {tuple(tokens[i:i + k]) for i in range(len(tokens) - k + 1)}


def _family(lang: str) -> str:
    return "js" if lang in ("javascript", "typescript") else lang


def _nested(a: str, b: str) -> bool:
    return a.startswith(b + ".") or b.startswith(a + ".")


def detect_clones(
    funcs: list[FuncSig],
    min_tokens: int = 20,
    near_threshold: float = 0.82,
    cross_threshold: float = 0.75,
) -> list[tuple[str, str, str, float]]:
    cands = [f for f in funcs if len(f.tokens) >= min_tokens]
    results: dict[tuple[str, str], tuple[str, float]] = {}

    # 1) exact structural duplicates (hash buckets)
    buckets: dict[tuple[str, ...], list[FuncSig]] = defaultdict(list)
    for f in cands:
        buckets[tuple(f.tokens)].append(f)
    for group in buckets.values():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if _nested(a.node_id, b.node_id):
                    continue
                kind = "exact" if _family(a.lang) == _family(b.lang) else "cross-language"
                results[tuple(sorted((a.node_id, b.node_id)))] = (kind, 1.0)

    # 2) near / cross-language duplicates (shingle Jaccard with length pruning)
    sh = [(f, _shingles(f.tokens)) for f in cands]
    sh.sort(key=lambda x: len(x[0].tokens))
    for i in range(len(sh)):
        fa, sa = sh[i]
        la = len(fa.tokens)
        for j in range(i + 1, len(sh)):
            fb, sb = sh[j]
            lb = len(fb.tokens)
            if la / lb < 0.6:
                break  # sorted by length: every later one is even longer
            key = tuple(sorted((fa.node_id, fb.node_id)))
            if key in results or _nested(fa.node_id, fb.node_id):
                continue
            same = _family(fa.lang) == _family(fb.lang)
            threshold = near_threshold if same else cross_threshold
            inter = len(sa & sb)
            if inter == 0:
                continue
            jac = inter / len(sa | sb)
            if jac < 0.35:  # cheap prefilter before the O(n*m) alignment
                continue
            # order-aware similarity: tolerant to a different tail/head, unlike set Jaccard
            sim = SequenceMatcher(None, fa.tokens, fb.tokens, autojunk=False).ratio()
            if sim >= threshold:
                results[key] = ("near" if same else "cross-language", round(sim, 3))

    return sorted(((a, b, k, s) for (a, b), (k, s) in results.items()), key=lambda r: -r[3])
