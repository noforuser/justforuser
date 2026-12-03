"""Core data model: a single cross-stack dependency graph.

Edge direction convention: ``source`` DEPENDS ON ``target``.
So if ``target`` changes, ``source`` may break (blast radius = reverse traversal).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

# Node kinds
FILE = "file"
FUNC = "func"
ROUTE = "route"
HTTP_CALL = "http_call"
ENV = "env"
TABLE = "table"
COLUMN = "column"

# Edge kinds
IMPORTS = "imports"          # file -> file
USES = "uses"                # file/func -> func (imported symbol)
CALLS = "calls"              # func -> func
CONTAINS = "contains"        # file -> func (structural, not propagated)
HANDLED_BY = "handled_by"    # route -> func
REQUESTS = "requests"        # func/file -> route   (frontend fetch -> backend route)
READS_ENV = "reads_env"      # func/file -> env
DEFINES = "defines"          # env/table -> defining file (.env / schema.sql)
QUERIES = "queries"          # func/file -> table
USES_COLUMN = "uses_column"  # func/file -> column
FIELD_USE = "field_use"      # frontend func -> column (via JSON field name)
BELONGS_TO = "belongs_to"    # column -> table

NON_PROPAGATING = {CONTAINS}


@dataclass
class Node:
    id: str
    kind: str
    label: str
    file: str | None = None
    line: int | None = None
    end_line: int | None = None
    lang: str | None = None
    layer: str | None = None  # frontend | backend | database | config
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Edge:
    source: str
    target: str
    kind: str
    confidence: str = "high"  # high | medium | low

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Clone:
    a: str
    b: str
    kind: str  # exact | near | cross-language
    similarity: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Warning:
    kind: str
    severity: str  # high | medium | low
    message: str
    node: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: list[Edge] = []
        self._edge_keys: set[tuple[str, str, str]] = set()
        self.clones: list[Clone] = []
        self.warnings: list[Warning] = []

    def add_node(self, node: Node) -> Node:
        existing = self.nodes.get(node.id)
        if existing is None:
            self.nodes[node.id] = node
            return node
        # merge: keep first, fill missing info
        for attr in ("file", "line", "end_line", "lang", "layer"):
            if getattr(existing, attr) is None and getattr(node, attr) is not None:
                setattr(existing, attr, getattr(node, attr))
        existing.meta.update({k: v for k, v in node.meta.items() if k not in existing.meta})
        return existing

    def add_edge(self, source: str, target: str, kind: str, confidence: str = "high") -> None:
        if source == target:
            return
        key = (source, target, kind)
        if key in self._edge_keys:
            return
        self._edge_keys.add(key)
        self.edges.append(Edge(source, target, kind, confidence))

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
            "clones": [c.to_dict() for c in self.clones],
            "warnings": [w.to_dict() for w in self.warnings],
        }
