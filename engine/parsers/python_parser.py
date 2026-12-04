"""Python parser built on the stdlib ``ast`` module."""
from __future__ import annotations

import ast

from ..util import looks_like_sql
from .base import FileFacts, FuncFacts, ImportFacts, RouteFacts, Usage

HTTP_CLIENTS = {"requests", "httpx", "session", "client", "http", "aiohttp"}
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
ROUTE_ATTRS = HTTP_METHODS | {"route", "api_route"}
SERVER_MODULES = {"fastapi", "flask", "django", "starlette", "aiohttp", "sanic", "bottle", "tornado"}

_BINOP = {
    ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "/", ast.Mod: "%",
    ast.Pow: "**", ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^", ast.LShift: "<<",
    ast.RShift: ">>", ast.MatMult: "@",
}
_CMP = {
    ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=",
    ast.Is: "==", ast.IsNot: "!=", ast.In: "in", ast.NotIn: "in",
}


# ------------------------------------------------------------ fingerprint

def structural_tokens(nodes: list[ast.AST]) -> list[str]:
    """Language-neutral preorder token stream (identifiers & literal values erased)."""
    out: list[str] = []

    def visit(n: ast.AST) -> None:
        tok, recurse = _token(n)
        if tok:
            out.extend(tok)
        if recurse:
            for child in ast.iter_child_nodes(n):
                visit(child)

    for n in nodes:
        visit(n)
    return out


def _token(n: ast.AST) -> tuple[list[str], bool]:
    if isinstance(n, (ast.If, ast.IfExp)):
        return ["IF"], True
    if isinstance(n, (ast.For, ast.AsyncFor, ast.While, ast.comprehension)):
        return ["LOOP"], True
    if isinstance(n, ast.Return):
        return ["RET"], True
    if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
        return ["ASSIGN"], True
    if isinstance(n, ast.AugAssign):
        return ["ASSIGN", "OP:" + _BINOP.get(type(n.op), "?")], True
    if isinstance(n, ast.Call):
        return ["CALL"], True
    if isinstance(n, ast.BinOp):
        return ["OP:" + _BINOP.get(type(n.op), "?")], True
    if isinstance(n, ast.Compare):
        return ["CMP:" + _CMP.get(type(op), "?") for op in n.ops], True
    if isinstance(n, ast.BoolOp):
        return ["BOOL:" + ("and" if isinstance(n.op, ast.And) else "or")], True
    if isinstance(n, ast.UnaryOp):
        if isinstance(n.op, ast.Not):
            return ["NOT"], True
        if isinstance(n.op, ast.USub):
            return ["NEG"], True
        return [], True
    if isinstance(n, ast.Attribute):
        return ["ATTR"], True
    if isinstance(n, ast.Subscript):
        # item["price"] is structurally the same as item.price (JS) -> ATTR
        if isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            return ["ATTR"] + structural_tokens([n.value]), False
        return ["INDEX"], True
    if isinstance(n, ast.Constant):
        v = n.value
        if isinstance(v, bool):
            return ["BOOL"], False
        if v is None:
            return ["NULL"], False
        if isinstance(v, (int, float, complex)):
            return ["NUM"], False
        return ["STR"], False
    if isinstance(n, ast.JoinedStr):
        return ["STR"], False
    if isinstance(n, ast.Name):
        return ["VAR"], False
    if isinstance(n, ast.Raise):
        return ["THROW"], True
    if isinstance(n, (ast.Try,)):
        return ["TRY"], True
    if isinstance(n, (ast.List, ast.Tuple, ast.Set)):
        return ["ARR"], True
    if isinstance(n, ast.Dict):
        return ["OBJ"], True
    if isinstance(n, (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef)):
        return ["FUNC"], True
    if isinstance(n, ast.Break):
        return ["BREAK"], False
    if isinstance(n, ast.Continue):
        return ["CONT"], False
    if isinstance(n, ast.Await):
        return ["AWAIT"], True
    if isinstance(n, (ast.Load, ast.Store, ast.Del, ast.operator, ast.cmpop, ast.boolop, ast.unaryop)):
        return [], False
    return [], True


# ------------------------------------------------------------ usage

def _dotted(n: ast.AST) -> str | None:
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
        return f"{n.value.id}.{n.attr}"
    if isinstance(n, ast.Attribute):
        inner = _dotted(n.value)
        return f"{inner}.{n.attr}" if inner else None
    return None


def _str_value(n: ast.AST | None) -> str | None:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        parts = []
        for v in n.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
            else:
                parts.append("{}")
        return "".join(parts)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        left, right = _str_value(n.left), _str_value(n.right)
        if left is not None or right is not None:
            return (left if left is not None else "{}") + (right if right is not None else "{}")
    return None


def collect_usage(root: ast.AST, usage: Usage, skip_defs: bool = False) -> None:
    stack = [root]
    seen_strings: set[int] = set()
    while stack:
        n = stack.pop()
        children = list(ast.iter_child_nodes(n))
        if skip_defs and n is not root:
            children = [c for c in children if not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        stack.extend(children)

        if isinstance(n, ast.Call):
            name = _dotted(n.func)
            if name:
                usage.calls.add(name)
                parts = name.split(".")
                first_arg = n.args[0] if n.args else None
                # env access
                if name in {"os.getenv", "getenv", "os.environ.get", "environ.get"}:
                    key = _str_value(first_arg)
                    if key:
                        usage.env.setdefault(key, n.lineno)
                # outgoing http
                if len(parts) >= 2 and parts[-1] in HTTP_METHODS and parts[-2] in HTTP_CLIENTS:
                    url = _str_value(first_arg)
                    if url is not None:
                        usage.http.append((parts[-1].upper(), url, n.lineno))
                        if first_arg is not None:
                            seen_strings.add(id(first_arg))
        elif isinstance(n, ast.Subscript):
            base = _dotted(n.value)
            if base in {"os.environ", "environ"}:
                key = _str_value(n.slice)
                if key:
                    usage.env.setdefault(key, n.lineno)
        elif isinstance(n, ast.Attribute):
            usage.props.add(n.attr)
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id == "__tablename__":
                    v = _str_value(n.value)
                    if v:
                        usage.orm_tables.add(v.lower())
        elif isinstance(n, (ast.Constant, ast.JoinedStr)) and id(n) not in seen_strings:
            s = _str_value(n)
            if s and len(s) > 10 and looks_like_sql(s):
                usage.sql.append((s, getattr(n, "lineno", 0)))
            if isinstance(n, ast.JoinedStr):
                # don't re-scan the constant pieces of an f-string
                for v in n.values:
                    seen_strings.add(id(v))


# ------------------------------------------------------------ routes

def _routes_from_decorators(fn: ast.FunctionDef | ast.AsyncFunctionDef, qualname: str) -> list[RouteFacts]:
    out = []
    for dec in fn.decorator_list:
        if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
            continue
        attr = dec.func.attr
        if attr not in ROUTE_ATTRS:
            continue
        path = _str_value(dec.args[0]) if dec.args else None
        if path is None:
            for kw in dec.keywords:
                if kw.arg in {"path", "rule"}:
                    path = _str_value(kw.value)
        if path is None:
            continue
        methods = [attr.upper()] if attr in HTTP_METHODS else []
        for kw in dec.keywords:
            if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                methods = [m.upper() for m in (_str_value(e) for e in kw.value.elts) if m]
        for m in methods or ["GET"]:
            out.append(RouteFacts(m, path, qualname, dec.lineno))
    return out


# ------------------------------------------------------------ entry

def parse_python(path: str, source: str) -> FileFacts:
    facts = FileFacts(path=path, lang="python")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return facts

    def handle_func(fn: ast.FunctionDef | ast.AsyncFunctionDef, prefix: str = "") -> None:
        qual = prefix + fn.name
        body = list(fn.body)
        if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            body = body[1:]  # drop docstring
        ff = FuncFacts(
            qualname=qual, name=fn.name, line=fn.lineno,
            end_line=getattr(fn, "end_lineno", fn.lineno) or fn.lineno,
            tokens=structural_tokens(body),
        )
        collect_usage(fn, ff.usage, skip_defs=True)
        facts.functions.append(ff)
        facts.routes.extend(_routes_from_decorators(fn, qual))
        for inner in body:
            if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef)):
                handle_func(inner, prefix=qual + ".")

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            handle_func(stmt)
        elif isinstance(stmt, ast.ClassDef):
            tname: str | None = None
            tline = stmt.lineno
            tcols: list[tuple[str, int]] = []
            for sub in stmt.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    handle_func(sub, prefix=stmt.name + ".")
                elif isinstance(sub, ast.Assign):
                    for tg in sub.targets:
                        if isinstance(tg, ast.Name):
                            if tg.id == "__tablename__":
                                tname = (_str_value(sub.value) or "").lower() or None
                            elif isinstance(sub.value, ast.Call):
                                cname = (_dotted(sub.value.func) or "").split(".")[-1]
                                if cname in {"Column", "mapped_column", "Field"}:
                                    tcols.append((tg.id.lower(), sub.lineno))
                elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                    if isinstance(sub.value, ast.Call):
                        cname = (_dotted(sub.value.func) or "").split(".")[-1]
                        if cname in {"Column", "mapped_column", "Field"}:
                            tcols.append((sub.target.id.lower(), sub.lineno))
            if tname:
                facts.orm_models.append((tname, tline, tcols))
            collect_usage(stmt, facts.module, skip_defs=True)
        else:
            collect_usage(stmt, facts.module)

        if isinstance(stmt, ast.Import):
            for a in stmt.names:
                facts.imports.append(ImportFacts(spec=a.name, names=[], module_alias=a.asname or a.name.split(".")[0],
                                                 line=stmt.lineno))
        elif isinstance(stmt, ast.ImportFrom):
            facts.imports.append(ImportFacts(
                spec=stmt.module or "", names=[(a.name, a.asname or a.name) for a in stmt.names],
                level=stmt.level, line=stmt.lineno,
            ))

    # nested imports inside functions also count
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n not in tree.body:
            facts.imports.append(ImportFacts(spec=n.module or "", names=[(a.name, a.asname or a.name) for a in n.names],
                                             level=n.level, line=n.lineno))

    roots = {imp.spec.split(".")[0] for imp in facts.imports}
    facts.is_server = bool(facts.routes) or bool(roots & SERVER_MODULES)
    return facts
