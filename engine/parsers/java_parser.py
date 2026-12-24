"""Java / Spring Boot / JPA parser built on tree-sitter-java."""
from __future__ import annotations

from functools import lru_cache
import re

from tree_sitter import Language, Node, Parser

from ..util import looks_like_sql
from .base import FileFacts, FuncFacts, ImportFacts, RouteFacts, Usage

SPRING_MAPPING = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "PatchMapping": "PATCH",
    "DeleteMapping": "DELETE",
    "RequestMapping": "GET",
}
CMP_OPS = {"==": "==", "!=": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">=", "instanceof": "=="}
BOOL_OPS = {"&&": "and", "||": "or"}


@lru_cache(maxsize=1)
def _parser() -> Parser:
    import tree_sitter_java as m
    return Parser(Language(m.language()))


def _text(n: Node | None) -> str:
    return n.text.decode("utf-8", "replace") if n is not None and n.text is not None else ""


def _line(n: Node) -> int:
    return n.start_point[0] + 1


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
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
        if t in ("if_statement", "ternary_expression"):
            out.append("IF")
        elif t in ("for_statement", "enhanced_for_statement", "while_statement", "do_statement"):
            out.append("LOOP")
        elif t == "return_statement":
            out.append("RET")
        elif t == "local_variable_declaration":
            for c in n.named_children:
                if c.type == "variable_declarator" and c.child_by_field_name("value") is not None:
                    out.append("ASSIGN")
                    visit(c.child_by_field_name("name") or c)
                    visit(c.child_by_field_name("value") or c)
            return
        elif t == "assignment_expression":
            op = _text(n.child_by_field_name("operator"))
            if op == "=":
                out.append("ASSIGN")
            else:
                out.extend(["ASSIGN", "OP:" + op.rstrip("=")])
        elif t in ("method_invocation", "object_creation_expression"):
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
        elif t == "field_access":
            out.append("ATTR")
        elif t == "array_access":
            out.append("INDEX")
        elif t in ("decimal_integer_literal", "decimal_floating_point_literal", "hex_integer_literal"):
            out.append("NUM"); recurse = False
        elif t in ("string_literal", "character_literal"):
            out.append("STR"); recurse = False
        elif t in ("true", "false"):
            out.append("BOOL"); recurse = False
        elif t == "null_literal":
            out.append("NULL"); recurse = False
        elif t in ("identifier", "this"):
            out.append("VAR"); recurse = False
        elif t in ("type_identifier", "integral_type", "floating_point_type", "boolean_type",
                   "void_type", "modifiers", "line_comment", "block_comment", "generic_type"):
            return
        elif t == "throw_statement":
            out.append("THROW")
        elif t == "try_statement":
            out.append("TRY")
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


_STR_IN_ANN = re.compile(r'"([^"]*)"')
_METHOD_IN_ANN = re.compile(r"RequestMethod\.(GET|POST|PUT|PATCH|DELETE)", re.I)


def _extract_annotations(decl: Node) -> list[tuple[str, str]]:
    """Return [(annotation_short_name, raw_text)] on a class or method."""
    res: list[tuple[str, str]] = []
    for c in decl.named_children:
        if c.type == "modifiers":
            for m in c.named_children:
                if m.type in ("annotation", "marker_annotation"):
                    name_n = m.child_by_field_name("name")
                    nm = _text(name_n).split(".")[-1]
                    res.append((nm, _text(m)))
    return res


def _collect_ignore_lines(root: Node, source: str) -> tuple[set[int], set[int]]:
    ignore_lines: set[int] = set()
    blank_or_comment: set[int] = set()
    for idx, line in enumerate(source.splitlines(), start=1):
        if not line.strip():
            blank_or_comment.add(idx)
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type in ("line_comment", "block_comment"):
            txt = _text(n)
            for lno in range(n.start_point[0] + 1, n.end_point[0] + 2):
                blank_or_comment.add(lno)
                if "jfu:ignore" in txt.lower():
                    ignore_lines.add(lno)
        else:
            stack.extend(n.children)
    return ignore_lines, blank_or_comment


def _has_ignore(n: Node, ignore_lines: set[int], blank_or_comment: set[int]) -> bool:
    if not ignore_lines:
        return False
    start_ln = _line(n)
    if start_ln in ignore_lines:
        return True
    cur = start_ln - 1
    while cur >= 1 and cur in blank_or_comment:
        if cur in ignore_lines:
            return True
        cur -= 1
    return False


def parse_java(path: str, source: str) -> FileFacts:
    facts = FileFacts(path=path, lang="java", is_server=True)
    tree = _parser().parse(source.encode("utf-8"))
    facts.has_syntax_error = tree.root_node.has_error
    ignore_lines, blank_or_comment = _collect_ignore_lines(tree.root_node, source)

    def scan_usage(n: Node, usage: Usage) -> None:
        t = n.type
        if t == "method_invocation":
            obj = _text(n.child_by_field_name("object"))
            mname = _text(n.child_by_field_name("name"))
            full = f"{obj}.{mname}" if obj else mname
            if full:
                usage.calls.add(full)
            args_n = n.child_by_field_name("arguments")
            args = [a for a in (args_n.named_children if args_n else []) if a.type not in ("line_comment", "block_comment")]
            if full in ("System.getenv", "dotenv.get", "env.getProperty") and args and args[0].type == "string_literal":
                key = _unquote(_text(args[0])).replace(".", "_")
                if key:
                    usage.env.setdefault(key, _line(n))
            # getter convention getEmail() -> email field access
            if mname.startswith("get") and len(mname) > 3 and not args:
                usage.props.add(mname[3].lower() + mname[4:])
        elif t == "field_access":
            f = n.child_by_field_name("field")
            if f is not None:
                usage.props.add(_text(f))
        elif t == "string_literal":
            s = _unquote(_text(n))
            if len(s) > 10 and looks_like_sql(s):
                usage.sql.append((s, _line(n)))
        for c in n.named_children:
            if c.type not in ("class_declaration", "method_declaration"):
                scan_usage(c, usage)

    def handle_class(cls: Node) -> None:
        cname = _text(cls.child_by_field_name("name"))
        anns = _extract_annotations(cls)
        prefix = ""
        is_entity = False
        table_name = cname.lower()

        for aname, raw in anns:
            if aname == "RequestMapping":
                m = _STR_IN_ANN.search(raw)
                if m:
                    prefix = "/" + m.group(1).strip("/")
            elif aname == "Entity":
                is_entity = True
            elif aname == "Table":
                is_entity = True
                m = re.search(r'name\s*=\s*"([^"]+)"', raw) or _STR_IN_ANN.search(raw)
                if m:
                    table_name = m.group(1).lower()

        body = cls.child_by_field_name("body")
        if body is None:
            return

        entity_cols: list[tuple[str, int]] = []
        for member in body.named_children:
            if member.type == "field_declaration" and is_entity:
                for sub in member.named_children:
                    if sub.type == "variable_declarator":
                        fnm = _text(sub.child_by_field_name("name"))
                        if fnm:
                            entity_cols.append((fnm.lower(), _line(member)))
            elif member.type == "method_declaration":
                mname = _text(member.child_by_field_name("name"))
                qual = f"{cname}.{mname}" if cname else mname
                mbody = member.child_by_field_name("body")
                ff = FuncFacts(
                    qualname=qual,
                    name=mname,
                    line=_line(member),
                    end_line=member.end_point[0] + 1,
                    tokens=structural_tokens(mbody),
                    ignore_clones=_has_ignore(member, ignore_lines, blank_or_comment),
                )
                if mbody is not None:
                    scan_usage(mbody, ff.usage)
                facts.functions.append(ff)

                for aname, raw in _extract_annotations(member):
                    if aname in SPRING_MAPPING:
                        method = SPRING_MAPPING[aname]
                        rm = _METHOD_IN_ANN.search(raw)
                        if rm:
                            method = rm.group(1).upper()
                        sm = _STR_IN_ANN.search(raw)
                        sub_path = "/" + sm.group(1).strip("/") if (sm and sm.group(1).strip("/")) else ""
                        full_path = (prefix.rstrip("/") + sub_path) or "/"
                        facts.routes.append(RouteFacts(method, full_path, qual, _line(member)))

        if is_entity and table_name:
            facts.orm_models.append((table_name, _line(cls), entity_cols))
            if cname:
                facts.orm_class_tables[cname] = table_name

    for child in tree.root_node.named_children:
        if child.type == "import_declaration":
            raw_imp = _text(child).removeprefix("import").rstrip(";").strip()
            is_static = raw_imp.startswith("static ")
            if is_static:
                raw_imp = raw_imp[7:].strip()
            short = raw_imp.split(".")[-1]
            facts.imports.append(ImportFacts(spec=raw_imp, names=[(short, short)], line=_line(child)))
        elif child.type == "class_declaration":
            handle_class(child)

    return facts
