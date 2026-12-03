"""JavaScript / TypeScript parser built on tree-sitter."""
from __future__ import annotations

from functools import lru_cache

from tree_sitter import Language, Node, Parser

from ..util import looks_like_sql
from .base import FileFacts, FuncFacts, ImportFacts, RouteFacts, Usage

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
SERVER_MODULES = {"express", "koa", "fastify", "@nestjs/core", "@nestjs/common", "hono", "@hapi/hapi", "restify"}
FUNC_VALUE_TYPES = {"arrow_function", "function_expression", "function", "generator_function"}
CMP_OPS = {"==": "==", "===": "==", "!=": "!=", "!==": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">=",
           "in": "in", "instanceof": "=="}
BOOL_OPS = {"&&": "and", "||": "or", "??": "or"}


@lru_cache(maxsize=None)
def _parser(kind: str) -> Parser:
    if kind == "js":
        import tree_sitter_javascript as m
        lang = Language(m.language())
    else:
        import tree_sitter_typescript as m
        lang = Language(m.language_tsx() if kind == "tsx" else m.language_typescript())
    return Parser(lang)


def _text(n: Node | None) -> str:
    return n.text.decode("utf-8", "replace") if n is not None and n.text is not None else ""


def _line(n: Node) -> int:
    return n.start_point[0] + 1


def _key(n: Node) -> tuple[int, int]:
    return (n.start_byte, n.end_byte)


# ------------------------------------------------------------ fingerprint

def structural_tokens(node: Node | None) -> list[str]:
    out: list[str] = []
    if node is None:
        return out

    def visit(n: Node) -> None:
        if not n.is_named:
            return
        t = n.type
        recurse = True
        if t in ("if_statement", "ternary_expression"):
            out.append("IF")
        elif t in ("for_statement", "for_in_statement", "while_statement", "do_statement"):
            out.append("LOOP")
        elif t == "return_statement":
            out.append("RET")
        elif t in ("variable_declarator", "assignment_expression"):
            if t == "variable_declarator" and n.child_by_field_name("value") is None:
                return
            out.append("ASSIGN")
        elif t == "augmented_assignment_expression":
            op = _text(n.child_by_field_name("operator")).rstrip("=") or "?"
            out.extend(["ASSIGN", "OP:" + op])
        elif t in ("call_expression", "new_expression"):
            out.append("CALL")
        elif t == "binary_expression":
            op = _text(n.child_by_field_name("operator"))
            if op in CMP_OPS:
                out.append("CMP:" + CMP_OPS[op])
            elif op in BOOL_OPS:
                out.append("BOOL:" + BOOL_OPS[op])
            else:
                out.append("OP:" + op)
        elif t == "unary_expression":
            op = _text(n.child_by_field_name("operator"))
            if op == "!":
                out.append("NOT")
            elif op == "-":
                out.append("NEG")
        elif t == "member_expression":
            out.append("ATTR")
        elif t == "subscript_expression":
            idx = n.child_by_field_name("index")
            if idx is not None and idx.type == "string":
                out.append("ATTR")
                visit(n.child_by_field_name("object"))
                return
            out.append("INDEX")
        elif t == "number":
            out.append("NUM"); recurse = False
        elif t in ("string", "template_string", "regex"):
            out.append("STR"); recurse = False
        elif t in ("true", "false"):
            out.append("BOOL"); recurse = False
        elif t in ("null", "undefined"):
            out.append("NULL"); recurse = False
        elif t in ("identifier", "shorthand_property_identifier", "this"):
            out.append("VAR"); recurse = False
        elif t in ("property_identifier", "type_annotation", "type_identifier", "comment",
                   "type_arguments", "predefined_type", "statement_identifier"):
            return
        elif t == "throw_statement":
            out.append("THROW")
        elif t == "try_statement":
            out.append("TRY")
        elif t == "array":
            out.append("ARR")
        elif t == "object":
            out.append("OBJ")
        elif t in FUNC_VALUE_TYPES:
            out.append("FUNC")
        elif t == "break_statement":
            out.append("BREAK"); recurse = False
        elif t == "continue_statement":
            out.append("CONT"); recurse = False
        elif t == "await_expression":
            out.append("AWAIT")
        if recurse:
            for c in n.children:
                visit(c)

    if node.type == "statement_block":
        for c in node.children:
            visit(c)
    else:  # concise arrow body: `x => x * 2` == `return x * 2`
        out.append("RET")
        visit(node)
    return out


# ------------------------------------------------------------ helpers

def _dotted(n: Node | None) -> str | None:
    if n is None:
        return None
    if n.type in ("identifier", "this", "property_identifier"):
        return _text(n)
    if n.type == "meta_property":  # import.meta
        return _text(n)
    if n.type == "member_expression":
        obj = _dotted(n.child_by_field_name("object"))
        prop = n.child_by_field_name("property")
        if obj and prop is not None:
            return f"{obj}.{_text(prop)}"
    return None


def _str_value(n: Node | None) -> str | None:
    if n is None:
        return None
    if n.type == "string":
        return "".join(_text(c) for c in n.children if c.type in ("string_fragment", "escape_sequence"))
    if n.type == "template_string":
        parts = []
        for c in n.children:
            if c.type in ("string_fragment", "escape_sequence"):
                parts.append(_text(c))
            elif c.type == "template_substitution":
                parts.append("{}")
        return "".join(parts)
    if n.type == "binary_expression" and _text(n.child_by_field_name("operator")) == "+":
        a, b = _str_value(n.child_by_field_name("left")), _str_value(n.child_by_field_name("right"))
        if a is not None or b is not None:
            return (a if a is not None else "{}") + (b if b is not None else "{}")
    if n.type == "parenthesized_expression" and n.named_child_count:
        return _str_value(n.named_children[0])
    return None


def _args(call: Node) -> list[Node]:
    a = call.child_by_field_name("arguments")
    return [c for c in a.named_children if c.type != "comment"] if a is not None else []


def _object_prop(obj: Node, key: str) -> Node | None:
    if obj.type != "object":
        return None
    for pair in obj.named_children:
        if pair.type == "pair" and _text(pair.child_by_field_name("key")).strip("'\"") == key:
            return pair.child_by_field_name("value")
    return None


# ------------------------------------------------------------ entry

def parse_js(path: str, source: str) -> FileFacts:
    ext = path.rsplit(".", 1)[-1].lower()
    kind = "tsx" if ext == "tsx" else "ts" if ext in ("ts", "mts", "cts") else "js"
    lang = "typescript" if kind in ("ts", "tsx") else "javascript"
    facts = FileFacts(path=path, lang=lang)
    tree = _parser(kind).parse(source.encode("utf-8"))

    inline_handlers: dict[tuple[int, int], str] = {}

    def func_name(n: Node) -> tuple[str | None, Node | None]:
        t = n.type
        if t in FUNC_VALUE_TYPES and _key(n) in inline_handlers:
            return inline_handlers[_key(n)], n.child_by_field_name("body")
        if t in ("function_declaration", "generator_function_declaration"):
            return _text(n.child_by_field_name("name")) or None, n.child_by_field_name("body")
        if t == "variable_declarator":
            val = n.child_by_field_name("value")
            name = n.child_by_field_name("name")
            if val is not None and val.type in FUNC_VALUE_TYPES and name is not None and name.type == "identifier":
                return _text(name), val.child_by_field_name("body")
        if t == "method_definition":
            cls = n.parent.parent if n.parent is not None else None
            cname = _text(cls.child_by_field_name("name")) if cls is not None else ""
            mname = _text(n.child_by_field_name("name"))
            return (f"{cname}.{mname}" if cname else mname), n.child_by_field_name("body")
        return None, None

    def scan(n: Node, usage: Usage, current: FuncFacts | None) -> None:
        t = n.type
        if t == "call_expression":
            handle_call(n, usage)
        elif t == "member_expression":
            prop = n.child_by_field_name("property")
            if prop is not None:
                usage.props.add(_text(prop))
            d = _dotted(n)
            if d and (d.startswith("process.env.") or d.startswith("import.meta.env.")) and d.count(".") >= 2:
                key = d.rsplit(".", 1)[-1]
                if key not in ("env",):
                    usage.env.setdefault(key, _line(n))
        elif t == "subscript_expression":
            if _dotted(n.child_by_field_name("object")) in ("process.env", "import.meta.env"):
                key = _str_value(n.child_by_field_name("index"))
                if key:
                    usage.env.setdefault(key, _line(n))
        elif t in ("string", "template_string"):
            s = _str_value(n)
            if s and len(s) > 10 and looks_like_sql(s):
                usage.sql.append((s, _line(n)))
        elif t == "import_statement":
            handle_import(n)
        elif t == "shorthand_property_identifier_pattern" or t == "shorthand_property_identifier":
            usage.props.add(_text(n))

        for c in n.named_children:
            name, body = (func_name(c) if current is None else (None, None))
            if name and body is not None:
                ff = FuncFacts(qualname=name, name=name.split(".")[-1], line=_line(c),
                               end_line=c.end_point[0] + 1, tokens=structural_tokens(body))
                facts.functions.append(ff)
                scan(c, ff.usage, ff)
            else:
                scan(c, usage, current)

    def handle_call(n: Node, usage: Usage) -> None:
        fn = n.child_by_field_name("function")
        name = _dotted(fn)
        args = _args(n)
        if not name:
            return
        usage.calls.add(name)
        parts = name.split(".")
        if name == "require" and args:
            spec = _str_value(args[0])
            if spec:
                decl = n.parent
                alias, names = None, []
                if decl is not None and decl.type == "variable_declarator":
                    target = decl.child_by_field_name("name")
                    if target is not None and target.type == "identifier":
                        alias = _text(target)
                    elif target is not None and target.type == "object_pattern":
                        for p in target.named_children:
                            if p.type == "shorthand_property_identifier_pattern":
                                names.append((_text(p), _text(p)))
                            elif p.type == "pair_pattern":
                                names.append((_text(p.child_by_field_name("key")), _text(p.child_by_field_name("value"))))
                facts.imports.append(ImportFacts(spec=spec, names=names, module_alias=alias, line=_line(n)))
            return
        if parts[-1] == "fetch" and args:
            url = _str_value(args[0])
            if url is not None:
                method = "GET"
                if len(args) > 1:
                    m = _str_value(_object_prop(args[1], "method"))
                    if m:
                        method = m.upper()
                usage.http.append((method, url, _line(n)))
            return
        if len(parts) >= 2 and parts[-1] in HTTP_METHODS and args:
            url = _str_value(args[0])
            if url is None:
                return
            has_handler = any(a.type in FUNC_VALUE_TYPES or a.type == "identifier" for a in args[1:])
            base = parts[-2].lower()
            if has_handler and base in ("app", "router", "server", "api", "route", "routes", "r") and url.startswith("/"):
                handler = None
                last = args[-1]
                if last.type == "identifier":
                    handler = _text(last)
                elif last.type in FUNC_VALUE_TYPES:
                    handler = f"{parts[-1].upper()} {url}"
                    inline_handlers[_key(last)] = handler
                facts.routes.append(RouteFacts(parts[-1].upper(), url, handler, _line(n)))
                facts.is_server = True
            else:
                usage.http.append((parts[-1].upper(), url, _line(n)))

    def handle_import(n: Node) -> None:
        src = _str_value(n.child_by_field_name("source"))
        if src is None:
            return
        imp = ImportFacts(spec=src, names=[], line=_line(n))
        for clause in n.named_children:
            if clause.type != "import_clause":
                continue
            for c in clause.named_children:
                if c.type == "identifier":
                    imp.names.append(("default", _text(c)))
                elif c.type == "namespace_import":
                    ids = [x for x in c.named_children if x.type == "identifier"]
                    if ids:
                        imp.module_alias = _text(ids[0])
                elif c.type == "named_imports":
                    for spec in c.named_children:
                        if spec.type == "import_specifier":
                            nm = _text(spec.child_by_field_name("name"))
                            al = spec.child_by_field_name("alias")
                            imp.names.append((nm, _text(al) if al is not None else nm))
        facts.imports.append(imp)

    scan(tree.root_node, facts.module, None)
    if any(imp.spec in SERVER_MODULES for imp in facts.imports):
        facts.is_server = True
    return facts
