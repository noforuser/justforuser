"""Folder-agnostic, AST-content and dependency-graph stack & role inference.

Determines whether each source file and function belongs to `frontend`, `backend`,
or `database` purely from what the code DOES (AST syntax, imports, DOM/server APIs,
SQL/ORM queries, HTTP routes/fetch calls) and how files import/call one another —
never from directory names like `backend/` or `frontend/`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .parsers.base import FileFacts, FuncFacts, Usage

UI_MODULES = {
    # JS / TS UI ecosystems
    "react", "react-dom", "react/jsx-runtime", "vue", "svelte", "preact", "solid-js",
    "@tanstack/react-query", "swr", "zustand", "redux", "@reduxjs/toolkit", "jotai",
    "recoil", "mobx", "cytoscape", "cytoscape-fcose", "three", "d3", "chart.js",
    "recharts", "framer-motion", "lucide-react", "react-router", "react-router-dom",
    "next/navigation", "next/link", "next/image",
    # Python UI / desktop / web-client ecosystems
    "streamlit", "gradio", "tkinter", "customtkinter", "PyQt5", "PyQt6", "PySide2",
    "PySide6", "wx", "kivy", "flet", "nicegui", "dash", "shiny",
}

UI_MODULE_PREFIXES = ("@angular/", "@radix-ui/", "@mui/", "@chakra-ui/", "@headlessui/")

UI_HOOK_CALLS = {
    "useState", "useEffect", "useLayoutEffect", "useMemo", "useCallback", "useRef",
    "useContext", "useReducer", "useTransition", "useDeferredValue", "useNavigate",
    "useRouter", "useParams", "useSearchParams",
}

CLIENT_ENV_PREFIXES = ("VITE_", "NEXT_PUBLIC_", "REACT_APP_", "EXPO_PUBLIC_", "NUXT_PUBLIC_")

SERVER_FRAMEWORK_MODULES = {
    "fastapi", "flask", "django", "starlette", "sanic", "aiohttp", "tornado", "bottle",
    "uvicorn", "gunicorn", "express", "fastify", "koa", "hono", "restify", "next/server",
    "@trpc/server", "apollo-server", "graphql-yoga",
}

SERVER_FRAMEWORK_PREFIXES = ("@nestjs/", "@hapi/", "django.", "fastapi.", "starlette.")

SERVER_RUNTIME_MODULES = {
    "fs", "fs/promises", "child_process", "net", "dgram", "cluster", "worker_threads",
    "tls", "dns", "readline", "bcrypt", "bcryptjs", "argon2", "jsonwebtoken", "jose",
    "nodemailer", "bull", "bullmq", "dotenv", "celery", "dramatiq", "passlib",
    "subprocess", "socket", "multiprocessing",
}

DB_ORM_MODULES = {
    "sqlalchemy", "sqlmodel", "tortoise", "peewee", "psycopg", "psycopg2", "asyncpg",
    "sqlite3", "pymongo", "motor", "redis", "aioredis", "pg", "mysql", "mysql2",
    "better-sqlite3", "@prisma/client", "prisma", "typeorm", "drizzle-orm", "mongoose",
    "sequelize", "knex", "kysely", "ioredis", "mongodb",
}

DB_ORM_PREFIXES = ("sqlalchemy.", "prisma.", "drizzle-orm/", "typeorm/")


@dataclass
class FileStackInference:
    layer: str  # "frontend" | "backend" | "database"
    role: str   # "ui_component" | "api_client" | "api_handler" | "data_access" | "orm_schema" | "business_logic" | "shared_contract"
    reasons: list[str] = field(default_factory=list)
    shared_stack: bool = False
    fe_score: float = 0.0
    be_score: float = 0.0


def _collect_all_usages(f: FileFacts) -> list[Usage]:
    return [f.module, *(fn.usage for fn in f.functions)]


def _matches_mod(spec: str, exact: set[str], prefixes: tuple[str, ...] = ()) -> bool:
    if spec in exact:
        return True
    root = spec.split("/", 1)[0] if not spec.startswith("@") else "/".join(spec.split("/", 2)[:2])
    if root in exact or spec.split(".", 1)[0] in exact:
        return True
    return any(spec.startswith(p) for p in prefixes)


def infer_stacks(
    facts_by_file: dict[str, FileFacts],
    import_edges: list[tuple[str, str]],
) -> dict[str, FileStackInference]:
    """Classify all parsed source files using AST code signals + import-graph propagation."""
    fe_intrinsic: dict[str, float] = {}
    be_intrinsic: dict[str, float] = {}
    db_schema_only: dict[str, bool] = {}
    reasons: dict[str, list[str]] = {rp: [] for rp in facts_by_file}

    def add_reason(rp: str, tag: str) -> None:
        if tag not in reasons[rp]:
            reasons[rp].append(tag)

    # ---------- Pass 1: Direct AST & code semantics (zero folder-name rules)
    for rp, f in facts_by_file.items():
        fe = 0.0
        be = 0.0
        usages = _collect_all_usages(f)

        # Pure ORM / entity schema files (define tables, no HTTP routes, no substantive logic functions)
        non_trivial_funcs = [fn for fn in f.functions if len(fn.tokens) >= 4]
        if (f.orm_models or f.orm_class_tables) and not f.routes and not non_trivial_funcs:
            db_schema_only[rp] = True
            add_reason(rp, "orm_schema_ast")
        else:
            db_schema_only[rp] = False

        # Frontend AST signals
        if f.has_jsx:
            fe += 7.0
            add_reason(rp, "jsx_ast")
        if "use client" in f.directives:
            fe += 7.0
            add_reason(rp, "use_client")
        if f.dom_globals:
            fe += 5.0
            add_reason(rp, "dom_api")

        # Backend AST signals
        if f.routes or f.routers or f.router_mounts:
            be += 9.0
            add_reason(rp, "http_route_def")
        if "use server" in f.directives:
            be += 8.0
            add_reason(rp, "use_server")
        if f.orm_models or f.orm_class_tables:
            be += 5.0
            add_reason(rp, "orm_model_def")

        # Imports analysis
        for imp in f.imports:
            sp = imp.spec
            if not sp or sp.startswith("."):
                continue
            if sp.startswith("node:"):
                be += 6.0
                add_reason(rp, "node_runtime")
            elif _matches_mod(sp, UI_MODULES, UI_MODULE_PREFIXES):
                fe += 7.0
                add_reason(rp, "ui_framework")
            elif _matches_mod(sp, SERVER_FRAMEWORK_MODULES, SERVER_FRAMEWORK_PREFIXES):
                be += 8.0
                add_reason(rp, "server_framework")
            elif _matches_mod(sp, DB_ORM_MODULES, DB_ORM_PREFIXES):
                be += 7.0
                add_reason(rp, "db_driver")
            elif _matches_mod(sp, SERVER_RUNTIME_MODULES):
                be += 5.5
                add_reason(rp, "server_runtime")

        # Calls, SQL/ORM queries, HTTP client calls, and environment keys inside function/module bodies
        has_sql_or_orm = False
        has_http_client = False
        has_ui_hook = False
        has_client_env = False
        has_server_env = False

        for u in usages:
            if u.sql or u.orm_tables or u.orm_refs or u.orm_col_refs:
                has_sql_or_orm = True
            if u.http:
                for _m, raw_url, _ln in u.http:
                    if raw_url.startswith("/") or "api" in raw_url.lower():
                        has_http_client = True
            for c in u.calls:
                tail = c.rsplit(".", 1)[-1]
                if tail in UI_HOOK_CALLS:
                    has_ui_hook = True
            for env_k in u.env:
                if env_k.startswith(CLIENT_ENV_PREFIXES):
                    has_client_env = True
                else:
                    has_server_env = True

        if has_sql_or_orm:
            be += 6.5
            add_reason(rp, "sql_orm_query")
        if has_ui_hook:
            fe += 5.0
            add_reason(rp, "ui_hooks")
        if has_client_env:
            fe += 4.0
            add_reason(rp, "client_env")
        if has_server_env and not has_client_env:
            be += 2.5
            add_reason(rp, "server_env")
        if has_http_client and not f.routes:
            fe += 3.5
            add_reason(rp, "http_client")

        fe_intrinsic[rp] = fe
        be_intrinsic[rp] = be

    # ---------- Pass 2: Iterative import-graph propagation for pure/framework-free modules
    importers_of: dict[str, set[str]] = {rp: set() for rp in facts_by_file}
    imports_of: dict[str, set[str]] = {rp: set() for rp in facts_by_file}
    for src, dst in import_edges:
        if src in facts_by_file and dst in facts_by_file and src != dst:
            imports_of[src].add(dst)
            importers_of[dst].add(src)

    fe_cur = dict(fe_intrinsic)
    be_cur = dict(be_intrinsic)

    for _round in range(4):
        fe_next = dict(fe_intrinsic)
        be_next = dict(be_intrinsic)
        for rp in facts_by_file:
            if db_schema_only[rp]:
                continue
            # Evidence from callers/importers (who uses this module?)
            imp_fe = sum(1 for u in importers_of[rp] if fe_cur[u] > be_cur[u] + 1.0)
            imp_be = sum(1 for u in importers_of[rp] if be_cur[u] > fe_cur[u] + 1.0 or db_schema_only[u])
            # Evidence from callees/dependencies (what does this module depend on?)
            dep_fe = sum(1 for d in imports_of[rp] if fe_cur[d] > be_cur[d] + 1.0)
            dep_be = sum(1 for d in imports_of[rp] if be_cur[d] > fe_cur[d] + 1.0 or db_schema_only[d])

            fe_next[rp] += imp_fe * 3.5 + dep_fe * 2.5
            be_next[rp] += imp_be * 3.5 + dep_be * 2.5
        fe_cur, be_cur = fe_next, be_next

    # ---------- Pass 3: Final layer & role assignment
    results: dict[str, FileStackInference] = {}
    for rp, f in facts_by_file.items():
        if db_schema_only[rp]:
            results[rp] = FileStackInference(
                layer="database",
                role="orm_schema",
                reasons=reasons[rp] or ["orm_schema_ast"],
                fe_score=0.0,
                be_score=be_cur[rp],
            )
            continue

        fe = fe_cur[rp]
        be = be_cur[rp]

        # Record graph-propagation reason when intrinsic score was ambiguous
        used_by_fe = any(fe_cur[u] > be_cur[u] + 1.0 for u in importers_of[rp])
        used_by_be = any(be_cur[u] > fe_cur[u] + 1.0 for u in importers_of[rp])
        shared = used_by_fe and used_by_be and fe_intrinsic[rp] == 0 and be_intrinsic[rp] == 0

        if fe_intrinsic[rp] == 0 and be_intrinsic[rp] == 0:
            if shared:
                add_reason(rp, "shared_graph")
            elif fe > be:
                add_reason(rp, "imported_by_frontend")
            elif be > fe:
                add_reason(rp, "imported_by_backend")

        # Weak language fallback ONLY if completely isolated with zero AST & zero graph signals
        if fe == 0.0 and be == 0.0:
            if f.lang in ("python", "java", "go"):
                be = 1.0
                add_reason(rp, "lang_runtime_default")
            else:
                fe = 1.0
                add_reason(rp, "lang_browser_default")

        layer = "backend" if be >= fe else "frontend"

        if shared:
            role = "shared_contract"
        elif layer == "frontend":
            if f.has_jsx or "ui_framework" in reasons[rp] or "ui_hooks" in reasons[rp]:
                role = "ui_component"
            elif "http_client" in reasons[rp]:
                role = "api_client"
            else:
                role = "business_logic"
        else:
            if f.routes or f.routers or f.router_mounts:
                role = "api_handler"
            elif "sql_orm_query" in reasons[rp] or "db_driver" in reasons[rp]:
                role = "data_access"
            elif f.orm_models or f.orm_class_tables:
                role = "orm_schema"
            else:
                role = "business_logic"

        results[rp] = FileStackInference(
            layer=layer,
            role=role,
            reasons=reasons[rp],
            shared_stack=shared,
            fe_score=round(fe, 2),
            be_score=round(be, 2),
        )

    return results


def infer_function_role(
    fn: FuncFacts,
    file_facts: FileFacts,
    file_inf: FileStackInference,
) -> tuple[str, list[str]]:
    """Refine semantic role and AST proof tags for an individual function."""
    handler_names = {r.handler for r in file_facts.routes if r.handler}
    u = fn.usage
    fn_reasons: list[str] = []

    if fn.qualname in handler_names or fn.name in handler_names:
        fn_reasons.append("http_route_def")
    if u.sql or u.orm_tables or u.orm_refs or u.orm_col_refs:
        fn_reasons.append("sql_orm_query")
    if any(c.rsplit(".", 1)[-1] in UI_HOOK_CALLS for c in u.calls):
        fn_reasons.append("ui_hooks")
    if u.http and file_inf.layer == "frontend":
        fn_reasons.append("http_client")

    merged_reasons = fn_reasons + [r for r in file_inf.reasons if r not in fn_reasons]

    if file_inf.shared_stack:
        return "shared_contract", merged_reasons[:4]
    if file_inf.layer == "frontend":
        if "ui_hooks" in fn_reasons or (file_facts.has_jsx and fn.name[:1].isupper()):
            return "ui_component", merged_reasons[:4]
        if "http_client" in fn_reasons:
            return "api_client", merged_reasons[:4]
        return file_inf.role, merged_reasons[:4]

    if "http_route_def" in fn_reasons:
        return "api_handler", merged_reasons[:4]
    if "sql_orm_query" in fn_reasons:
        return "data_access", merged_reasons[:4]
    return ("business_logic" if file_inf.role in ("api_handler", "orm_schema") else file_inf.role), merged_reasons[:4]
