"""Language-neutral facts extracted from a single source file."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Usage:
    """Things a code scope (function or module top-level) references."""
    calls: set[str] = field(default_factory=set)          # "name" or "alias.attr"
    env: dict[str, int] = field(default_factory=dict)     # env key -> line
    sql: list[tuple[str, int]] = field(default_factory=list)  # (sql string, line)
    http: list[tuple[str, str, int]] = field(default_factory=list)  # (METHOD, raw url, line)
    props: set[str] = field(default_factory=set)          # member/attribute names accessed
    orm_tables: set[str] = field(default_factory=set)


@dataclass
class FuncFacts:
    qualname: str
    name: str
    line: int
    end_line: int
    tokens: list[str] = field(default_factory=list)  # normalized structural tokens
    usage: Usage = field(default_factory=Usage)


@dataclass
class ImportFacts:
    spec: str                     # module path / specifier
    names: list[tuple[str, str]]  # (imported name, local alias); ("*", "*") for star
    level: int = 0                # python relative level
    module_alias: str | None = None  # `import x as y` / `import * as y`
    line: int = 0


@dataclass
class RouteFacts:
    method: str
    path: str
    handler: str | None  # qualname of handler function in this file
    line: int


@dataclass
class FileFacts:
    path: str
    lang: str
    functions: list[FuncFacts] = field(default_factory=list)
    module: Usage = field(default_factory=Usage)
    imports: list[ImportFacts] = field(default_factory=list)
    routes: list[RouteFacts] = field(default_factory=list)
    orm_models: list[tuple[str, int, list[tuple[str, int]]]] = field(default_factory=list)
    is_server: bool = False
