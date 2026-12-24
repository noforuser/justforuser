"""Orchestrates parsing, cross-stack linking, clone detection and impact analysis."""
from __future__ import annotations

import posixpath
import re
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from . import models as M
from .baseline import BASELINE_FILENAME, is_suppressed_by_baseline, load_baseline_index
from .clones import FuncSig, detect_clones
from .models import Clone, Graph, Node, Warning
from .parsers.base import FileFacts, Usage
from .parsers.go_parser import parse_go
from .parsers.java_parser import parse_java
from .parsers.js_parser import parse_js
from .parsers.prisma_parser import parse_prisma
from .parsers.python_parser import parse_python
from .stack_inference import infer_function_role, infer_stacks
from .util import (
    GO_EXT, JAVA_EXT, JS_EXT, PRISMA_EXT, PY_EXT, SQL_EXT, TS_EXT, discover_files,
    is_compose_file, is_env_file, join_url_paths, load_tsconfig_paths, normalize_field_key,
    normalize_path, parse_schema, paths_match, read_text, rel, sql_tables, sql_words,
)

JS_RESOLVE_EXT = ["", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.tsx", "/index.js", "/index.jsx"]
GENERIC_FIELDS = {"id", "name", "type", "data", "value", "status"}
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", re.M)
_COMPOSE_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)")


def func_id(path: str, qual: str) -> str:
    return f"func:{path}::{qual}"


def file_id(path: str) -> str:
    return f"file:{path}"


class Analysis:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.graph = Graph()
        self.facts: dict[str, FileFacts] = {}
        self.coverage: dict[str, int] = {
            "discovered_files": 0,
            "parsed_files": 0,
            "skipped_files": 0,
            "syntax_error_files": 0,
            "resolved_calls": 0,
            "unresolved_calls": 0,
            "suppressed_clones": 0,
        }
        self._rev: dict[str, list[M.Edge]] | None = None
        self._dependents_cache: dict[str, int] = {}

    # ---------------------------------------------------------------- query API

    @property
    def reverse(self) -> dict[str, list[M.Edge]]:
        if self._rev is None:
            rev: dict[str, list[M.Edge]] = defaultdict(list)
            for e in self.graph.edges:
                if e.kind not in M.NON_PROPAGATING:
                    rev[e.target].append(e)
            self._rev = rev
        return self._rev

    def find(self, query: str) -> list[Node]:
        """Resolve a user query (id, file path, function name, route, env key, table) to nodes."""
        g = self.graph.nodes
        if query in g:
            return [g[query]]
        q = query.strip().lower().replace("\\", "/")
        exact = [n for n in g.values() if n.label.lower() == q or (n.file and n.file.lower() == q and n.kind == M.FILE)]
        if exact:
            return exact
        return [n for n in g.values() if q in n.id.lower()][:25]

    def _seeds(self, node_id: str) -> list[str]:
        n = self.graph.nodes[node_id]
        seeds = [node_id]
        if n.kind == M.FILE:
            seeds += [e.target for e in self.graph.edges if e.source == node_id and e.kind == M.CONTAINS]
        return seeds

    def impact(self, node_id: str, max_depth: int = 50) -> dict[str, Any]:
        if node_id not in self.graph.nodes:
            raise KeyError(node_id)
        seeds = self._seeds(node_id)
        depth: dict[str, int] = {s: 0 for s in seeds}
        parent: dict[str, tuple[str, str, str]] = {}
        q = deque(seeds)
        while q:
            cur = q.popleft()
            if depth[cur] >= max_depth:
                continue
            for e in self.reverse.get(cur, []):
                if e.source not in depth:
                    depth[e.source] = depth[cur] + 1
                    parent[e.source] = (cur, e.kind, e.confidence)
                    q.append(e.source)

        affected = []
        for nid, d in depth.items():
            if nid in seeds:
                continue
            path, cur, conf = [], nid, "high"
            while cur in parent:
                p, kind, c = parent[cur]
                path.append({"from": cur, "to": p, "kind": kind})
                if c != "high":
                    conf = c if conf == "high" or c == "low" else conf
                cur = p
            n = self.graph.nodes[nid]
            affected.append({"id": nid, "label": n.label, "kind": n.kind, "layer": n.layer, "file": n.file,
                             "line": n.line, "depth": d, "confidence": conf, "path": path})
        affected.sort(key=lambda a: (a["depth"], a["layer"] or "", a["label"]))

        # forgotten twins: structural clones of what you are changing
        seed_set = set(seeds)
        twins = []
        for c in self.graph.clones:
            for mine, other in ((c.a, c.b), (c.b, c.a)):
                if mine in seed_set and other not in seed_set:
                    on = self.graph.nodes[other]
                    twins.append({
                        "of": mine, "twin": other, "label": on.label, "file": on.file, "line": on.line,
                        "layer": on.layer, "kind": c.kind, "similarity": c.similarity,
                        "twin_dependents": self.dependents_count(other),
                    })
        twins.sort(key=lambda t: -t["similarity"])

        layers: dict[str, int] = defaultdict(int)
        for a in affected:
            layers[a["layer"] or "other"] += 1
        n = self.graph.nodes[node_id]
        return {
            "target": n.to_dict(),
            "affected": affected,
            "twins": twins,
            "by_layer": dict(layers),
            "risk": _risk_label(len(affected), len(twins), len(layers)),
        }

    def dependents_count(self, node_id: str) -> int:
        if node_id in self._dependents_cache:
            return self._dependents_cache[node_id]
        seen = {node_id}
        q = deque([node_id])
        while q:
            cur = q.popleft()
            for e in self.reverse.get(cur, []):
                if e.source not in seen:
                    seen.add(e.source)
                    q.append(e.source)
        self._dependents_cache[node_id] = len(seen) - 1
        return len(seen) - 1

    def hotspots(self, limit: int = 15) -> list[dict[str, Any]]:
        rows = []
        for n in self.graph.nodes.values():
            if n.kind in (M.FILE, M.HTTP_CALL):
                continue
            c = self.dependents_count(n.id)
            if c:
                rows.append({"id": n.id, "label": n.label, "kind": n.kind, "layer": n.layer, "dependents": c})
        rows.sort(key=lambda r: -r["dependents"])
        return rows[:limit]

    def stats(self) -> dict[str, Any]:
        kinds: dict[str, int] = defaultdict(int)
        for n in self.graph.nodes.values():
            kinds[n.kind] += 1
        clones: dict[str, int] = defaultdict(int)
        for c in self.graph.clones:
            clones[c.kind] += 1
        sev: dict[str, int] = defaultdict(int)
        for w in self.graph.warnings:
            sev[w.severity] += 1
        return {"nodes": dict(kinds), "edges": len(self.graph.edges), "clones": dict(clones),
                "warnings": dict(sev), "coverage": dict(self.coverage)}

    def snippet(self, node_id: str, context: int = 0) -> dict[str, Any] | None:
        n = self.graph.nodes.get(node_id)
        if n is None or not n.file or not n.line:
            return None
        if n.kind == M.ENV or is_env_file(Path(n.file).name):
            return None
        path = (self.root / n.file).resolve()
        if self.root not in path.parents or not path.is_file():
            return None
        lines = read_text(path).splitlines()
        default_span = 25 if n.kind == M.FILE else 15
        start = max(1, n.line - context)
        end = min(len(lines), (n.end_line or n.line + default_span) + context)
        return {"file": n.file, "start": start, "end": end, "code": "\n".join(lines[start - 1:end])}

    def to_dict(self, with_snippets: bool = False) -> dict[str, Any]:
        d = self.graph.to_dict()
        d["root"] = str(self.root)
        d["stats"] = self.stats()
        d["coverage"] = dict(self.coverage)
        d["hotspots"] = self.hotspots()
        for node in d["nodes"]:
            node["dependents"] = self.dependents_count(node["id"])
        if with_snippets:
            ids = [
                n.id
                for n in self.graph.nodes.values()
                if n.kind in (M.FUNC, M.ROUTE, M.TABLE, M.COLUMN, M.FILE)
            ]
            d["snippets"] = {i: s for i in ids if (s := self.snippet(i))}
        return d


def _risk_label(n_affected: int, n_twins: int, n_layers: int) -> str:
    score = n_affected + 4 * n_twins + 3 * max(0, n_layers - 1)
    if score >= 15:
        return "high"
    if score >= 5:
        return "medium"
    return "low"


# ==================================================================== build

def analyze(
    root: str | Path,
    *,
    apply_baseline: bool = True,
    baseline_path: Path | None = None,
) -> Analysis:
    root = Path(root).resolve()
    a = Analysis(root)
    g = a.graph
    env_files: list[tuple[str, str]] = []
    compose_files: list[tuple[str, str]] = []
    schema_files: list[tuple[str, str]] = []
    prisma_files: list[tuple[str, str]] = []
    tsconfig_rules = load_tsconfig_paths(root)

    # ---------- 1. parse
    discovered = discover_files(root)
    a.coverage["discovered_files"] = len(discovered)
    for p in discovered:
        rp = rel(root, p)
        ext = p.suffix.lower()
        try:
            text = read_text(p)
        except OSError:
            a.coverage["skipped_files"] += 1
            continue
        if ext in PY_EXT:
            a.facts[rp] = parse_python(rp, text)
        elif ext in JS_EXT | TS_EXT:
            if rp.endswith(".d.ts") or ".min." in p.name:
                a.coverage["skipped_files"] += 1
                continue
            a.facts[rp] = parse_js(rp, text)
        elif ext in JAVA_EXT:
            a.facts[rp] = parse_java(rp, text)
        elif ext in GO_EXT:
            a.facts[rp] = parse_go(rp, text)
        elif ext in SQL_EXT:
            schema_files.append((rp, text))
        elif ext in PRISMA_EXT:
            prisma_files.append((rp, text))
        elif is_env_file(p.name):
            env_files.append((rp, text))
        elif is_compose_file(p.name):
            compose_files.append((rp, text))

    a.coverage["parsed_files"] = (
        len(a.facts) + len(schema_files) + len(prisma_files) + len(env_files) + len(compose_files)
    )
    a.coverage["syntax_error_files"] = sum(1 for f in a.facts.values() if f.has_syntax_error)

    # ---------- 2. file & function nodes (provisional layer; refined from AST + import graph after step 3)
    for rp, f in a.facts.items():
        prov_layer = "backend" if (f.lang in ("python", "java", "go") or f.is_server) else "frontend"
        g.add_node(Node(file_id(rp), M.FILE, rp, file=rp, line=1, lang=f.lang, layer=prov_layer))
        for fn in f.functions:
            g.add_node(Node(func_id(rp, fn.qualname), M.FUNC, fn.qualname, file=rp, line=fn.line,
                            end_line=fn.end_line, lang=f.lang, layer=prov_layer, meta={"tokens": len(fn.tokens)}))
            g.add_edge(file_id(rp), func_id(rp, fn.qualname), M.CONTAINS)

    # ---------- 3. imports -> file edges + local symbol tables
    py_modules = _python_module_index(a.facts)
    symbols: dict[str, dict[str, str]] = {rp: {} for rp in a.facts}        # local name -> func id
    module_alias: dict[str, dict[str, str]] = {rp: {} for rp in a.facts}   # alias -> file path
    imported_bindings: dict[str, dict[str, tuple[str, str]]] = {rp: {} for rp in a.facts}  # local alias -> (target_file, exported_name)
    funcs_by_file = {rp: {fn.qualname: fn for fn in f.functions} for rp, f in a.facts.items()}

    for rp, f in a.facts.items():
        for imp in f.imports:
            if f.lang == "python":
                target = _resolve_py(rp, imp.spec, imp.level, py_modules)
                if imp.module_alias and target:
                    module_alias[rp][imp.module_alias] = target
                resolved_all_as_submodules = bool(imp.names)
                for name, alias in imp.names:
                    sub = _resolve_py(rp, (imp.spec + "." if imp.spec else "") + name, imp.level, py_modules)
                    if sub:
                        module_alias[rp][alias] = sub
                        g.add_edge(file_id(rp), file_id(sub), M.IMPORTS)
                    else:
                        resolved_all_as_submodules = False
                        if target:
                            imported_bindings[rp][alias] = (target, name)
                            if name in funcs_by_file.get(target, {}):
                                fid = func_id(target, name)
                                symbols[rp][alias] = fid
                                g.add_edge(file_id(rp), fid, M.USES)
                if target and not (imp.spec == "" and resolved_all_as_submodules):
                    g.add_edge(file_id(rp), file_id(target), M.IMPORTS)
            elif f.lang == "java":
                cls_tail = imp.spec.replace(".", "/") + ".java"
                jmatch = next((k for k in a.facts if k.endswith(cls_tail)), None)
                if jmatch:
                    g.add_edge(file_id(rp), file_id(jmatch), M.IMPORTS)
                    short = imp.spec.split(".")[-1]
                    module_alias[rp][short] = jmatch
                    imported_bindings[rp][short] = (jmatch, short)
            elif f.lang == "go":
                pkg_tail = "/" + imp.spec.split("/")[-1] + "/"
                for k, kf in a.facts.items():
                    if kf.lang == "go" and k != rp and ("/" + k).find(pkg_tail) >= 0:
                        g.add_edge(file_id(rp), file_id(k), M.IMPORTS)
            else:
                target = _resolve_js(rp, imp.spec, a.facts, tsconfig_rules)
                if not target:
                    continue
                g.add_edge(file_id(rp), file_id(target), M.IMPORTS)
                if imp.module_alias:
                    module_alias[rp][imp.module_alias] = target
                    def_exp = a.facts[target].exports_default_router
                    if def_exp:
                        imported_bindings[rp][imp.module_alias] = (target, def_exp)
                tfuncs = funcs_by_file.get(target, {})
                for name, alias in imp.names:
                    if name == "default":
                        module_alias[rp][alias] = target
                        def_exp = a.facts[target].exports_default_router
                        if def_exp:
                            imported_bindings[rp][alias] = (target, def_exp)
                    else:
                        imported_bindings[rp][alias] = (target, name)
                        if name in tfuncs:
                            symbols[rp][alias] = func_id(target, name)
                            g.add_edge(file_id(rp), func_id(target, name), M.USES)

    # ---------- 3b. folder-agnostic AST & import-graph stack classification
    file_import_pairs = [
        (e.source.removeprefix("file:"), e.target.removeprefix("file:"))
        for e in g.edges
        if e.kind == M.IMPORTS and e.source.startswith("file:") and e.target.startswith("file:")
    ]
    inferred_stacks = infer_stacks(a.facts, file_import_pairs)
    for rp, f in a.facts.items():
        inf = inferred_stacks[rp]
        fnode = g.nodes[file_id(rp)]
        fnode.layer = inf.layer
        fnode.meta["role"] = inf.role
        fnode.meta["stack_reasons"] = inf.reasons
        if f.syntax_errors:
            fnode.meta["syntax_errors"] = [{"line": ln, "message": msg} for ln, msg in f.syntax_errors]
        if inf.shared_stack:
            fnode.meta["shared_stack"] = True
        for fn in f.functions:
            fn_node = g.nodes[func_id(rp, fn.qualname)]
            fn_role, fn_reasons = infer_function_role(fn, f, inf)
            # Functions inside ORM-only/mixed files that execute logic belong to backend unless UI
            fn_node.layer = "backend" if inf.layer == "database" else inf.layer
            fn_node.meta["role"] = fn_role
            fn_node.meta["stack_reasons"] = fn_reasons
            if inf.shared_stack:
                fn_node.meta["shared_stack"] = True

    # ---------- 4. call graph
    def scopes(rp: str, f: FileFacts):
        yield file_id(rp), None, f.module
        for fn in f.functions:
            yield func_id(rp, fn.qualname), fn.qualname, fn.usage

    for rp, f in a.facts.items():
        local = funcs_by_file[rp]
        for sid, qual, usage in scopes(rp, f):
            cls = qual.rsplit(".", 1)[0] if qual and "." in qual else None
            for call in usage.calls:
                tid = None
                parts = call.split(".")
                if len(parts) == 1:
                    if call in local:
                        tid = func_id(rp, call)
                    elif call in symbols[rp]:
                        tid = symbols[rp][call]
                elif len(parts) == 2:
                    head, attr = parts
                    if head in ("self", "this", "cls") and cls and f"{cls}.{attr}" in local:
                        tid = func_id(rp, f"{cls}.{attr}")
                    elif head in module_alias[rp]:
                        mod = module_alias[rp][head]
                        if attr in funcs_by_file.get(mod, {}):
                            tid = func_id(mod, attr)
                    elif call in local:  # Class.method
                        tid = func_id(rp, call)
                if tid and tid != sid:
                    g.add_edge(sid, tid, M.CALLS)
                    a.coverage["resolved_calls"] += 1
                elif tid is None:
                    a.coverage["unresolved_calls"] += 1

    # ---------- 5. routes (with cross-file APIRouter / Blueprint / Express Router prefixes)
    router_prefixes = _compute_router_prefixes(a.facts, imported_bindings, module_alias)
    routes: list[tuple[str, str, str]] = []  # (route id, method, normalized path)
    for rp, f in a.facts.items():
        for r in f.routes:
            eff_prefixes = router_prefixes.get((rp, r.router or ""), [f.routers.get(r.router or "", "")])
            for pref in eff_prefixes:
                combined_path = join_url_paths(pref, r.path) if pref else r.path
                norm = normalize_path(combined_path)
                if not norm:
                    continue
                rid = f"route:{r.method} {norm}"
                g.add_node(Node(rid, M.ROUTE, f"{r.method} {norm}", file=rp, line=r.line, lang=f.lang,
                                layer="backend", meta={"raw_path": combined_path, "method": r.method}))
                routes.append((rid, r.method, norm))
                handler = None
                if r.handler:
                    if r.handler in funcs_by_file[rp]:
                        handler = func_id(rp, r.handler)
                    elif r.handler in symbols[rp]:
                        handler = symbols[rp][r.handler]
                g.add_edge(rid, handler or file_id(rp), M.HANDLED_BY)

    # ---------- 6. http calls -> routes
    request_links: list[tuple[str, str, str]] = []  # (scope id, route id, file)
    for rp, f in a.facts.items():
        for sid, _qual, usage in scopes(rp, f):
            for method, raw, line in usage.http:
                if _is_external(raw):
                    continue
                norm = normalize_path(raw)
                if not norm:
                    continue
                exact = [r for r in routes if r[2] == norm]
                fuzzy = [r for r in routes if r not in exact and paths_match(r[2], norm)]
                same_method = [r for r in exact + fuzzy if r[1] == method]
                if same_method:
                    for rid, _m, rpath in same_method:
                        g.add_edge(sid, rid, M.REQUESTS, "high" if rpath == norm else "medium")
                        request_links.append((sid, rid, rp))
                elif exact or fuzzy:
                    rid = (exact or fuzzy)[0][0]
                    g.add_edge(sid, rid, M.REQUESTS, "low")
                    request_links.append((sid, rid, rp))
                    g.warnings.append(Warning(
                        "method_mismatch", "high",
                        f"{rp}:{line} calls {method} {norm} but backend only defines "
                        f"{', '.join(sorted({r[1] for r in exact + fuzzy}))} for this path.", sid))
                elif routes:
                    ghost = f"route:{method} {norm}"
                    g.add_node(Node(ghost, M.ROUTE, f"{method} {norm}", layer="backend",
                                    meta={"missing": True, "method": method, "raw_path": raw}))
                    g.add_edge(sid, ghost, M.REQUESTS, "low")
                    g.warnings.append(Warning(
                        "missing_endpoint", "high",
                        f"{rp}:{line} calls {method} {norm} but no backend route matches it (already broken?).",
                        sid))
    requested = {e.target for e in g.edges if e.kind == M.REQUESTS}
    has_frontend_files = any(inf.layer == "frontend" for inf in inferred_stacks.values())
    for rid, method, path in routes:
        if rid not in requested and has_frontend_files:
            g.warnings.append(Warning("unused_route", "low", f"Route {method} {path} is never called from the scanned frontend.", rid))

    # ---------- 7. env vars
    env_defined: dict[str, list[str]] = defaultdict(list)
    for rp, text in env_files:
        g.add_node(Node(file_id(rp), M.FILE, rp, file=rp, line=1, lang="env", layer="config"))
        for m in _ENV_LINE.finditer(text):
            key = m.group(1)
            line = text.count("\n", 0, m.start()) + 1
            g.add_node(Node(f"env:{key}", M.ENV, key, file=rp, line=line, layer="config"))
            g.add_edge(f"env:{key}", file_id(rp), M.DEFINES)
            env_defined[key].append(rp)
    env_used: set[str] = set()
    for rp, text in compose_files:
        g.add_node(Node(file_id(rp), M.FILE, rp, file=rp, line=1, lang="yaml", layer="config"))
        for m in _COMPOSE_VAR.finditer(text):
            key = m.group(1)
            g.add_node(Node(f"env:{key}", M.ENV, key, layer="config"))
            g.add_edge(file_id(rp), f"env:{key}", M.READS_ENV)
            env_used.add(key)
    env_read_sites: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rp, f in a.facts.items():
        for sid, _q, usage in scopes(rp, f):
            for key, line in usage.env.items():
                if not any(s["file"] == rp and s["line"] == line for s in env_read_sites[key]):
                    env_read_sites[key].append({"file": rp, "line": line})
                enode = g.nodes.get(f"env:{key}")
                if enode is None:
                    g.add_node(Node(f"env:{key}", M.ENV, key, layer="config", meta={"read_sites": env_read_sites[key]}))
                else:
                    enode.meta["read_sites"] = env_read_sites[key]
                g.add_edge(sid, f"env:{key}", M.READS_ENV)
                env_used.add(key)
    if env_files:
        for key in sorted(env_used):
            if key not in env_defined and key not in ("NODE_ENV", "PATH", "HOME", "PORT"):
                g.warnings.append(Warning("undefined_env", "medium",
                                          f"Environment variable {key} is read in code but not defined in any .env file.",
                                          f"env:{key}"))
        for key in sorted(env_defined):
            if key not in env_used:
                g.warnings.append(Warning("unused_env", "low",
                                          f"{key} is defined in {', '.join(env_defined[key])} but never read.",
                                          f"env:{key}"))

    # ---------- 8. database schema & queries (SQL + Prisma + SQLAlchemy/JPA ORM)
    columns_of: dict[str, set[str]] = defaultdict(set)

    def _register_schema(rp: str, lang_tag: str, defs: list[tuple[str, int, list[tuple[str, int]]]], add_file_node: bool = True) -> None:
        if add_file_node:
            g.add_node(Node(file_id(rp), M.FILE, rp, file=rp, line=1, lang=lang_tag, layer="database"))
        for table, tline, cols in defs:
            tid = f"table:{table}"
            g.add_node(Node(tid, M.TABLE, table, file=rp, line=tline, lang=lang_tag, layer="database"))
            g.add_edge(tid, file_id(rp), M.DEFINES)
            for col, cline in cols:
                cid = f"column:{table}.{col}"
                g.add_node(Node(cid, M.COLUMN, f"{table}.{col}", file=rp, line=cline, lang=lang_tag, layer="database"))
                g.add_edge(cid, tid, M.BELONGS_TO)
                columns_of[table].add(col)

    for rp, text in schema_files:
        _register_schema(rp, "sql", parse_schema(text), add_file_node=True)
    for rp, text in prisma_files:
        _register_schema(rp, "prisma", parse_prisma(text), add_file_node=True)
    for rp, f in a.facts.items():
        if f.orm_models:
            _register_schema(rp, f.lang, f.orm_models, add_file_node=False)
    has_schema = bool(columns_of)

    # Build per-file ORM class -> table lookup (local + explicitly imported + unambiguous global)
    global_orm_counts: dict[str, list[str]] = defaultdict(list)
    for rp, f in a.facts.items():
        for cls_name, tbl in f.orm_class_tables.items():
            global_orm_counts[cls_name].append(tbl)
    unique_global_orm = {
        cls_name: tbls[0] for cls_name, tbls in global_orm_counts.items() if len(set(tbls)) == 1
    }

    orm_in_file: dict[str, dict[str, str]] = {}
    for rp, f in a.facts.items():
        local_map = dict(f.orm_class_tables)
        for local_alias, (target_file, exported_name) in imported_bindings[rp].items():
            tf_orm = a.facts[target_file].orm_class_tables if target_file in a.facts else {}
            if exported_name in tf_orm:
                local_map[local_alias] = tf_orm[exported_name]
        orm_in_file[rp] = local_map

    scope_tables: dict[str, set[str]] = defaultdict(set)
    for rp, f in a.facts.items():
        file_orm = orm_in_file[rp]
        for sid, _q, usage in scopes(rp, f):
            for sql, line in usage.sql:
                tables = set(sql_tables(sql))
                words = sql_words(sql)
                for t in tables:
                    tid = f"table:{t}"
                    if tid not in g.nodes:
                        g.add_node(Node(tid, M.TABLE, t, layer="database", meta={"undeclared": has_schema}))
                        if has_schema:
                            g.warnings.append(Warning("unknown_table", "medium",
                                                      f"{rp}:{line} queries table '{t}' which is not in any schema file.", tid))
                    g.add_edge(sid, tid, M.QUERIES)
                    scope_tables[sid].add(t)
                    for col in columns_of.get(t, ()):
                        if col in words:
                            g.add_edge(sid, f"column:{t}.{col}", M.USES_COLUMN)
            for t in usage.orm_tables:
                tid = f"table:{t}"
                g.add_node(Node(tid, M.TABLE, t, layer="database"))
                g.add_edge(sid, tid, M.QUERIES)
                scope_tables[sid].add(t)
            for cls_ref in usage.orm_refs:
                t = file_orm.get(cls_ref) or unique_global_orm.get(cls_ref)
                if t:
                    tid = f"table:{t}"
                    g.add_node(Node(tid, M.TABLE, t, layer="database"))
                    g.add_edge(sid, tid, M.QUERIES)
                    scope_tables[sid].add(t)
            for cls_ref, col_attr in usage.orm_col_refs:
                t = file_orm.get(cls_ref) or unique_global_orm.get(cls_ref)
                if t and col_attr in columns_of.get(t, ()):
                    tid = f"table:{t}"
                    g.add_node(Node(tid, M.TABLE, t, layer="database"))
                    g.add_edge(sid, tid, M.QUERIES)
                    g.add_edge(sid, f"column:{t}.{col_attr}", M.USES_COLUMN)
                    scope_tables[sid].add(t)

    # ---------- 9. field-level cross-stack: frontend property access <-> DB columns (exact + snake_case/camelCase)
    out_edges: dict[str, list[M.Edge]] = defaultdict(list)
    for e in g.edges:
        out_edges[e.source].append(e)

    def backend_tables(route_id: str) -> set[str]:
        tables: set[str] = set()
        frontier = [e.target for e in out_edges.get(route_id, []) if e.kind == M.HANDLED_BY]
        seen = set(frontier)
        for _ in range(3):  # handler + two levels of helpers
            nxt = []
            for nid in frontier:
                tables |= scope_tables.get(nid, set())
                for e in out_edges.get(nid, []):
                    if e.kind in (M.CALLS, M.USES) and e.target not in seen:
                        seen.add(e.target)
                        nxt.append(e.target)
            frontier = nxt
        return tables

    scope_usage: dict[str, Usage] = {}
    scope_norm_props: dict[str, set[str]] = {}
    for rp, f in a.facts.items():
        for sid, _q, usage in scopes(rp, f):
            scope_usage[sid] = usage
            scope_norm_props[sid] = {normalize_field_key(p) for p in usage.props if len(p) >= 3}
    callers: dict[str, set[str]] = defaultdict(set)
    for e in g.edges:
        if e.kind in (M.CALLS, M.USES):
            callers[e.target].add(e.source)

    for sid, rid, rp in request_links:
        if inferred_stacks[rp].layer != "frontend":
            continue
        # the fetch wrapper + the UI code that calls it (up to 2 levels up)
        consumers, frontier = {sid}, {sid}
        for _ in range(2):
            frontier = {c for x in frontier for c in callers.get(x, ())} - consumers
            consumers |= frontier
        for t in backend_tables(rid):
            for col in columns_of.get(t, ()):
                norm_col = normalize_field_key(col)
                for cid in consumers:
                    u = scope_usage.get(cid)
                    if u is None:
                        continue
                    if col in u.props:
                        g.add_edge(cid, f"column:{t}.{col}", M.FIELD_USE,
                                   "low" if col in GENERIC_FIELDS else "medium")
                    elif len(norm_col) >= 4 and norm_col in scope_norm_props.get(cid, ()):
                        g.add_edge(cid, f"column:{t}.{col}", M.FIELD_USE,
                                   "low" if col in GENERIC_FIELDS else "medium")

    # ---------- 10. structural clones (`jfu:ignore` + `.jfu-baseline.json` aware)
    ignored_func_ids = {
        func_id(rp, fn.qualname)
        for rp, f in a.facts.items()
        for fn in f.functions
        if fn.ignore_clones
    }
    all_sigs = [FuncSig(func_id(rp, fn.qualname), f.lang, fn.tokens) for rp, f in a.facts.items() for fn in f.functions]
    bpath = baseline_path or (root / BASELINE_FILENAME)
    baseline_idx = load_baseline_index(bpath) if apply_baseline else {}

    for x, y, kind, sim in detect_clones(all_sigs):
        cand = Clone(x, y, kind, sim)
        if x in ignored_func_ids or y in ignored_func_ids:
            a.coverage["suppressed_clones"] += 1
            continue
        if apply_baseline and is_suppressed_by_baseline(cand, g, baseline_idx):
            a.coverage["suppressed_clones"] += 1
            continue
        g.clones.append(cand)

    # ---------- 11. circular imports
    for cycle in _cycles(g):
        files = " -> ".join(c.removeprefix("file:") for c in cycle + [cycle[0]])
        g.warnings.append(Warning("circular_import", "medium", f"Circular import: {files}", cycle[0]))

    return a


# ==================================================================== helpers

def _python_module_index(facts: dict[str, FileFacts]) -> dict[str, list[str]]:
    idx: dict[str, list[str]] = defaultdict(list)
    for rp, f in facts.items():
        if f.lang != "python":
            continue
        parts = rp[:-3].split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        for i in range(len(parts)):
            idx[".".join(parts[i:])].append(rp)
    return idx


def _resolve_py(importer: str, spec: str, level: int, idx: dict[str, list[str]]) -> str | None:
    if level:
        base = importer.split("/")[:-1]
        if level > 1:
            base = base[: len(base) - (level - 1)]
        full = ".".join(base + ([spec] if spec else []))
        cands = idx.get(full, [])
        exact = [c for c in cands if c[:-3].replace("/__init__", "").replace("/", ".") == full]
        return (exact or cands or [None])[0]
    if not spec:
        return None
    cands = idx.get(spec, [])
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    top = importer.split("/")[0]
    same = [c for c in cands if c.split("/")[0] == top]
    return sorted(same or cands, key=len)[0]


def _compute_router_prefixes(
    facts: dict[str, FileFacts],
    imported_bindings: dict[str, dict[str, tuple[str, str]]],
    module_alias: dict[str, dict[str, str]],
) -> dict[tuple[str, str], list[str]]:
    """Resolve effective prefixes for `(file, router_var)` across multi-file mounts & cycles."""
    RouterKey = tuple[str, str]
    declared: dict[RouterKey, str] = {}
    for rp, f in facts.items():
        for rvar, pref in f.routers.items():
            declared[(rp, rvar)] = pref
        for r in f.routes:
            if r.router and (rp, r.router) not in declared:
                declared[(rp, r.router)] = ""

    def resolve_child_router(rp: str, child_expr: str) -> RouterKey | None:
        if "." not in child_expr:
            if (rp, child_expr) in declared:
                return (rp, child_expr)
            if child_expr in imported_bindings.get(rp, {}):
                tf, exp_name = imported_bindings[rp][child_expr]
                return (tf, exp_name)
            if child_expr in module_alias.get(rp, {}):
                tf = module_alias[rp][child_expr]
                def_r = facts[tf].exports_default_router if tf in facts else None
                if def_r:
                    return (tf, def_r)
                if tf in facts and len(facts[tf].routers) == 1:
                    return (tf, next(iter(facts[tf].routers)))
        else:
            head, attr = child_expr.split(".", 1)
            if head in module_alias.get(rp, {}):
                tf = module_alias[rp][head]
                return (tf, attr)
        return None

    mount_edges: dict[RouterKey, list[tuple[RouterKey, str, bool]]] = defaultdict(list)
    has_incoming: set[RouterKey] = set()
    for rp, f in facts.items():
        for m in f.router_mounts:
            pkey = (rp, m.parent)
            declared.setdefault(pkey, "")
            ckey = resolve_child_router(rp, m.child)
            if ckey is not None:
                declared.setdefault(ckey, "")
                mount_edges[pkey].append((ckey, m.prefix, m.override))
                has_incoming.add(ckey)

    effective: dict[RouterKey, list[str]] = defaultdict(list)
    roots = [rk for rk in declared if rk not in has_incoming]
    if not roots and declared:
        roots = list(declared.keys())

    def walk(cur: RouterKey, acc_mount_prefix: str, incoming_override: bool, path_seen: frozenset[RouterKey]) -> None:
        own = "" if incoming_override else declared.get(cur, "")
        here = join_url_paths(acc_mount_prefix, own) if (acc_mount_prefix or own) else ""
        if here not in effective[cur]:
            effective[cur].append(here)
        for child_key, m_pref, is_override in mount_edges.get(cur, ()):
            if child_key in path_seen:
                continue
            next_acc = join_url_paths(here, m_pref) if (here or m_pref) else ""
            walk(child_key, next_acc, is_override, path_seen | {child_key})

    for rk in roots:
        walk(rk, "", False, frozenset({rk}))

    for rk, own in declared.items():
        if rk not in effective:
            effective[rk] = [own]
    return dict(effective)


def _resolve_js(
    importer: str,
    spec: str,
    facts: dict[str, FileFacts],
    tsconfig_rules: list[tuple[str, str, dict[str, list[str]]]] | None = None,
) -> str | None:
    bases: list[str] = []
    if spec.startswith("."):
        bases.append(posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec)))
    else:
        for scope_dir, base_dir, paths_map in tsconfig_rules or ():
            if scope_dir and not (importer == scope_dir or importer.startswith(scope_dir + "/")):
                continue
            matched_alias = False
            for pat, replacements in paths_map.items():
                if "*" in pat:
                    pre, post = pat.split("*", 1)
                    if spec.startswith(pre) and spec.endswith(post) and len(spec) >= len(pre) + len(post):
                        wildcard = spec[len(pre) : len(spec) - len(post) if post else len(spec)]
                        for rep in replacements:
                            mapped = rep.replace("*", wildcard)
                            joined = posixpath.normpath(posixpath.join(base_dir, mapped)) if base_dir else posixpath.normpath(mapped)
                            bases.append(joined.lstrip("./"))
                        matched_alias = True
                elif spec == pat:
                    for rep in replacements:
                        joined = posixpath.normpath(posixpath.join(base_dir, rep)) if base_dir else posixpath.normpath(rep)
                        bases.append(joined.lstrip("./"))
                    matched_alias = True
            if not matched_alias and base_dir:
                cand_base = posixpath.normpath(posixpath.join(base_dir, spec)).lstrip("./")
                bases.append(cand_base)
            if bases:
                break

        if not bases and spec.startswith(("@/", "~/")):
            rest = spec[2:]
            top = importer.split("/")[0]
            bases = [f"{top}/src/{rest}", f"src/{rest}", rest]

    if not bases:
        return None
    for b in bases:
        for ext in JS_RESOLVE_EXT:
            cand = b + ext
            if cand in facts:
                return cand
    return None


def _is_external(raw: str) -> bool:
    m = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://([^/:]+)", raw.strip())
    if not m:
        return False
    return m.group(1) not in ("localhost", "127.0.0.1", "0.0.0.0", "{}")


def _cycles(g: Graph) -> list[list[str]]:
    """Tarjan SCC over file->file import edges; returns cycles (SCCs of size > 1)."""
    adj: dict[str, list[str]] = defaultdict(list)
    for e in g.edges:
        if e.kind == M.IMPORTS:
            adj[e.source].append(e.target)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    out: list[list[str]] = []
    counter = [0]

    def strong(v: str) -> None:
        # iterative Tarjan to avoid recursion limits on big repos
        work = [(v, iter(adj.get(v, [])))]
        index[v] = low[v] = counter[0]; counter[0] += 1
        stack.append(v); on.add(v)
        while work:
            node, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]; counter[0] += 1
                    stack.append(w); on.add(w)
                    work.append((w, iter(adj.get(w, []))))
                    advanced = True
                    break
                elif w in on:
                    low[node] = min(low[node], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                comp = []
                while True:
                    w = stack.pop(); on.discard(w); comp.append(w)
                    if w == node:
                        break
                if len(comp) > 1:
                    out.append(sorted(comp))

    for v in list(adj):
        if v not in index:
            strong(v)
    return out
