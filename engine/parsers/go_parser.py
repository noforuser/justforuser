"""Go (`net/http`, Gin, Echo, Fiber, Chi) parser built on tree-sitter-go."""
from __future__ import annotations

from functools import lru_cache

from tree_sitter import Language, Node, Parser

from ..util import looks_like_sql
from .base import FileFacts, FuncFacts, ImportFacts, RouteFacts, Usage

GO_ROUTE_METHODS = {"get", "post", "put", "patch", "delete"}
CMP_OPS = {"==": "==", "!=": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">="}
BOOL_OPS = {"&&": "and", "||": "or"}


@lru_cache(maxsize=1)
def _parser() -> Parser:
    import tree_sitter_go as m
    return Parser(Language(m.language()))


def _text(n: Node | None) -> str:
    return n.text.decode("utf-8", "replace") if n is not None and n.text is not None else ""


def _line(n: Node) -> int:
    return n.start_point[0] + 1


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] in ('"', "`") and s[-1] == s[0]:
        return s[1:-1]
    return s


def structural_tokens(node: Node | None) -> list[str]:
    out: list[str] = []
    if node is None:
        return out

    def visit(n: Node) -> None:
        if not n.is_named:
            return
        t = n.type
        recurse = True
        if t == "if_statement":
            out.append("IF")
        elif t == "for_statement":
            out.append("LOOP")
        elif t == "return_statement":
            out.append("RET")
        elif t in ("short_var_declaration", "assignment_statement"):
            txt = _text(n)
            out.append("ASSIGN")
            for op in ("+=", "-=", "*=", "/="):
                if op in txt:
                    out.append("OP:" + op[0])
                    break
        elif t == "call_expression":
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
        elif t == "selector_expression":
            out.append("ATTR")
        elif t == "index_expression":
            out.append("INDEX")
        elif t in ("int_literal", "float_literal"):
            out.append("NUM"); recurse = False
        elif t in ("interpreted_string_literal", "raw_string_literal", "rune_literal"):
            out.append("STR"); recurse = False
        elif t in ("true", "false"):
            out.append("BOOL"); recurse = False
        elif t == "nil":
            out.append("NULL"); recurse = False
        elif t in ("identifier", "field_identifier"):
            out.append("VAR"); recurse = False
        elif t in ("type_identifier", "comment"):
            return
        elif t == "break_statement":
            out.append("BREAK"); recurse = False
        elif t == "continue_statement":
            out.append("CONT"); recurse = False
        if recurse:
            for c in n.children:
                visit(c)

    for c in node.children:
        visit(c)
    return out


def parse_go(path: str, source: str) -> FileFacts:
    facts = FileFacts(path=path, lang="go", is_server=True)
    tree = _parser().parse(source.encode("utf-8"))
    facts.has_syntax_error = tree.root_node.has_error

    ignore_lines: set[int] = set()
    blank_or_comment: set[int] = {idx for idx, ln in enumerate(source.splitlines(), start=1) if not ln.strip()}
    stack = [tree.root_node]
    while stack:
        cn = stack.pop()
        if cn.type == "comment":
            txt = _text(cn)
            for lno in range(cn.start_point[0] + 1, cn.end_point[0] + 2):
                blank_or_comment.add(lno)
                if "jfu:ignore" in txt.lower():
                    ignore_lines.add(lno)
        else:
            stack.extend(cn.children)

    def has_ignore(n: Node) -> bool:
        if not ignore_lines:
            return False
        ln = _line(n)
        if ln in ignore_lines:
            return True
        cur = ln - 1
        while cur >= 1 and cur in blank_or_comment:
            if cur in ignore_lines:
                return True
            cur -= 1
        return False

    def scan_usage(n: Node, usage: Usage, owner_func: str | None) -> None:
        t = n.type
        if t == "call_expression":
            fn = n.child_by_field_name("function")
            args_n = n.child_by_field_name("arguments")
            args = [a for a in (args_n.named_children if args_n else []) if a.type != "comment"]
            fname = _text(fn)
            if fname:
                usage.calls.add(fname)
            if fname in ("os.Getenv", "viper.GetString") and args:
                key = _unquote(_text(args[0]))
                if key:
                    usage.env.setdefault(key, _line(n))
            parts = fname.split(".")
            if len(parts) >= 2 and args:
                tail = parts[-1]
                first_str = _unquote(_text(args[0])) if args[0].type in ("interpreted_string_literal", "raw_string_literal") else ""
                if tail.lower() in GO_ROUTE_METHODS and first_str.startswith("/"):
                    handler = _text(args[-1]).split(".")[-1] if len(args) > 1 and args[-1].type in ("identifier", "selector_expression") else owner_func
                    facts.routes.append(RouteFacts(tail.upper(), first_str, handler, _line(n)))
                elif tail in ("HandleFunc", "Handle") and first_str.startswith("/"):
                    handler = _text(args[1]).split(".")[-1] if len(args) > 1 and args[1].type in ("identifier", "selector_expression") else owner_func
                    facts.routes.append(RouteFacts("GET", first_str, handler, _line(n)))
        elif t == "selector_expression":
            fld = n.child_by_field_name("field")
            if fld is not None:
                usage.props.add(_text(fld).lower())
        elif t in ("interpreted_string_literal", "raw_string_literal"):
            s = _unquote(_text(n))
            if len(s) > 10 and looks_like_sql(s):
                usage.sql.append((s, _line(n)))

        for c in n.named_children:
            if c.type not in ("function_declaration", "method_declaration"):
                scan_usage(c, usage, owner_func)

    for child in tree.root_node.named_children:
        if child.type == "import_declaration":
            for sub in child.named_children:
                specs = sub.named_children if sub.type == "import_spec_list" else ([sub] if sub.type == "import_spec" else [])
                for sp in specs:
                    pnode = sp.child_by_field_name("path")
                    if pnode is not None:
                        spec_str = _unquote(_text(pnode))
                        alias = spec_str.split("/")[-1]
                        facts.imports.append(ImportFacts(spec=spec_str, names=[], module_alias=alias, line=_line(sp)))
        elif child.type in ("function_declaration", "method_declaration"):
            mname = _text(child.child_by_field_name("name"))
            body = child.child_by_field_name("body")
            ff = FuncFacts(
                qualname=mname,
                name=mname,
                line=_line(child),
                end_line=child.end_point[0] + 1,
                tokens=structural_tokens(body),
                ignore_clones=has_ignore(child),
            )
            if body is not None:
                scan_usage(body, ff.usage, mname)
            facts.functions.append(ff)
        else:
            scan_usage(child, facts.module, None)

    return facts
