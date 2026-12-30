"""Canonical formatter for Chisa source code."""

from __future__ import annotations

import json

from . import ast_nodes as A
from .parser import parse_source


def _extract_comments(source: str) -> dict[int, str]:
    """Extract `# ...` comments outside string literals, keyed by 1-based line number."""
    comments: dict[int, str] = {}
    for ln_no, line in enumerate(source.splitlines(), start=1):
        in_q: str | None = None
        i = 0
        while i < len(line):
            ch = line[i]
            if in_q:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_q:
                    in_q = None
            else:
                if ch in ('"', "'"):
                    in_q = ch
                elif ch == "#":
                    comments[ln_no] = line[i:].rstrip()
                    break
            i += 1
    return comments


def format_source(source: str, file: str = "<stdin>") -> str:
    prog = parse_source(source, file)
    comments = _extract_comments(source)
    out_lines: list[str] = []
    emitted_comment_lines: set[int] = set()
    prev_stmt_line = 0
    for s in prog.body:
        s_line = getattr(s, "line", 0)
        # Emit any standalone comment lines appearing strictly before this statement.
        for c_ln in sorted(comments):
            if c_ln > prev_stmt_line and c_ln < s_line and c_ln not in emitted_comment_lines:
                out_lines.append(comments[c_ln])
                emitted_comment_lines.add(c_ln)
        formatted = _fmt_stmt(s, 0)
        # Re-attach single-line trailing comment if present on the same source line.
        if s_line in comments and "\n" not in formatted and comments[s_line] not in formatted and s_line not in emitted_comment_lines:
            formatted = f"{formatted}  {comments[s_line]}"
            emitted_comment_lines.add(s_line)
        out_lines.append(formatted)
        prev_stmt_line = max(prev_stmt_line, s_line)
    for c_ln in sorted(comments):
        if c_ln not in emitted_comment_lines:
            out_lines.append(comments[c_ln])
    return "\n".join(out_lines) + ("\n" if out_lines else "")


def _ind(depth: int) -> str:
    return "  " * depth


def _fmt_params(params: list[A.Param]) -> str:
    out: list[str] = []
    for p in params:
        s = p.name
        if p.type_ann:
            s += f": {p.type_ann}"
        if p.default is not None:
            s += f" = {_fmt_expr(p.default)}"
        out.append(s)
    return ", ".join(out)


def _fmt_stmt(node: A.Node, depth: int) -> str:
    pad = _ind(depth)
    if isinstance(node, A.LetStmt):
        kw = "const" if node.is_const else "let"
        ann = f": {node.type_ann}" if node.type_ann else ""
        return f"{pad}{kw} {node.name}{ann} = {_fmt_expr(node.value, depth)}"
    if isinstance(node, A.AssignStmt):
        return f"{pad}{_fmt_expr(node.target, depth)} {node.op} {_fmt_expr(node.value, depth)}"
    if isinstance(node, A.ExprStmt):
        return f"{pad}{_fmt_expr(node.expr, depth)}"
    if isinstance(node, A.FnDecl):
        ret = f" -> {node.return_type}" if node.return_type else ""
        head = f"{pad}fn {node.name}({_fmt_params(node.params)}){ret}"
        if len(node.body) == 1 and isinstance(node.body[0], A.ReturnStmt) and node.body[0].value is not None:
            body_s = _fmt_expr(node.body[0].value, depth)
            if len(head) + len(body_s) < 88 and "\n" not in body_s:
                return f"{head} => {body_s}"
        body = [_fmt_stmt(s, depth + 1) for s in node.body]
        return "\n".join([head, *body, f"{pad}end"])
    if isinstance(node, A.ReturnStmt):
        return f"{pad}return" if node.value is None else f"{pad}return {_fmt_expr(node.value, depth)}"
    if isinstance(node, A.IfStmt):
        out: list[str] = []
        for idx, br in enumerate(node.branches):
            kw = "if" if idx == 0 else "else if"
            out.append(f"{pad}{kw} {_fmt_expr(br.cond)}")
            out.extend(_fmt_stmt(s, depth + 1) for s in br.body)
        if node.else_body:
            out.append(f"{pad}else")
            out.extend(_fmt_stmt(s, depth + 1) for s in node.else_body)
        out.append(f"{pad}end")
        return "\n".join(out)
    if isinstance(node, A.ForStmt):
        out = [f"{pad}for {node.var} in {_fmt_expr(node.iterable)}"]
        out.extend(_fmt_stmt(s, depth + 1) for s in node.body)
        out.append(f"{pad}end")
        return "\n".join(out)
    if isinstance(node, A.WhileStmt):
        out = [f"{pad}while {_fmt_expr(node.cond)}"]
        out.extend(_fmt_stmt(s, depth + 1) for s in node.body)
        out.append(f"{pad}end")
        return "\n".join(out)
    if isinstance(node, A.BreakStmt):
        return f"{pad}break"
    if isinstance(node, A.ContinueStmt):
        return f"{pad}continue"
    if isinstance(node, A.TryStmt):
        out = [f"{pad}try"]
        out.extend(_fmt_stmt(s, depth + 1) for s in node.body)
        out.append(f"{pad}catch {node.catch_name}" if node.catch_name else f"{pad}catch")
        out.extend(_fmt_stmt(s, depth + 1) for s in node.catch_body)
        out.append(f"{pad}end")
        return "\n".join(out)
    if isinstance(node, A.ThrowStmt):
        return f"{pad}throw {_fmt_expr(node.value)}"
    if isinstance(node, A.UseStmt):
        alias = f" as {node.alias}" if node.alias else ""
        return f"{pad}use {json.dumps(node.path, ensure_ascii=False)}{alias}"
    if isinstance(node, A.StructDecl):
        out = [f"{pad}struct {node.name}"]
        for f in node.fields:
            ann = f": {f.type_ann}" if f.type_ann else ""
            dflt = f" = {_fmt_expr(f.default, depth + 1)}" if f.default is not None else ""
            out.append(f"{pad}  {f.name}{ann}{dflt}")
        for m in node.methods:
            out.append(_fmt_stmt(m, depth + 1))
        out.append(f"{pad}end")
        return "\n".join(out)
    return f"{pad}{_fmt_expr(node)}"


def _fmt_expr(node: A.Node | None, depth: int = 0) -> str:
    if node is None:
        return "null"
    if isinstance(node, A.Literal):
        if node.kind == "null":
            return "null"
        if node.kind == "bool":
            return "true" if node.value else "false"
        if node.kind == "str":
            return json.dumps(node.value, ensure_ascii=False)
        return str(node.value)
    if isinstance(node, A.InterpString):
        chunks: list[str] = []
        for is_expr, payload in node.parts:
            if not is_expr:
                escaped = json.dumps(str(payload), ensure_ascii=False)[1:-1]
                escaped = escaped.replace("{", "\\{").replace("}", "\\}")
                chunks.append(escaped)
            else:
                chunks.append("{" + _fmt_expr(payload, depth) + "}")
        return '"' + "".join(chunks) + '"'
    if isinstance(node, A.Ident):
        return node.name
    if isinstance(node, A.ListExpr):
        return "[" + ", ".join(_fmt_expr(x, depth) for x in node.items) + "]"
    if isinstance(node, A.MapExpr):
        pairs = []
        for e in node.entries:
            k = e.key if e.key.isidentifier() else json.dumps(e.key, ensure_ascii=False)
            pairs.append(f"{k}: {_fmt_expr(e.value, depth)}")
        return "{" + ", ".join(pairs) + "}"
    if isinstance(node, A.RangeExpr):
        op = "..=" if node.inclusive else ".."
        return f"{_fmt_expr(node.start)}{op}{_fmt_expr(node.end)}"
    if isinstance(node, A.UnaryExpr):
        op_s = f"not {_fmt_expr(node.operand)}" if node.op == "not" else f"{node.op}{_fmt_expr(node.operand)}"
        if isinstance(node.operand, A.BinaryExpr):
            inner = f"({_fmt_expr(node.operand)})"
            return f"not {inner}" if node.op == "not" else f"{node.op}{inner}"
        return op_s
    if isinstance(node, A.BinaryExpr):
        prec = {"or": 1, "and": 2, "==": 3, "!=": 3, "<": 4, "<=": 4, ">": 4, ">=": 4, "in": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6, "**": 7}
        p = prec.get(node.op, 0)
        ls = _fmt_expr(node.left, depth)
        rs = _fmt_expr(node.right, depth)
        if isinstance(node.left, A.BinaryExpr) and prec.get(node.left.op, 0) < p:
            ls = f"({ls})"
        if isinstance(node.right, A.BinaryExpr) and prec.get(node.right.op, 0) <= p:
            rs = f"({rs})"
        return f"{ls} {node.op} {rs}"
    if isinstance(node, A.CallExpr):
        return f"{_fmt_expr(node.callee)}({', '.join(_fmt_expr(a) for a in node.args)})"
    if isinstance(node, A.IndexExpr):
        return f"{_fmt_expr(node.obj)}[{_fmt_expr(node.index)}]"
    if isinstance(node, A.MemberExpr):
        return f"{_fmt_expr(node.obj)}.{node.name}"
    if isinstance(node, A.FnExpr):
        ret = f" -> {node.return_type}" if node.return_type else ""
        head = f"fn({_fmt_params(node.params)}){ret}"
        if node.is_arrow and len(node.body) == 1 and isinstance(node.body[0], A.ReturnStmt):
            return f"{head} => {_fmt_expr(node.body[0].value)}"
        pad = _ind(depth)
        body = [_fmt_stmt(s, depth + 1) for s in node.body]
        return "\n".join([head, *body, f"{pad}end"])
    if isinstance(node, A.MatchExpr):
        pad = _ind(depth)
        out = [f"match {_fmt_expr(node.subject)}"]
        for c in node.cases:
            pat = "_" if c.pattern is None else _fmt_expr(c.pattern)
            if c.is_expr:
                out.append(f"{pad}  case {pat} => {_fmt_expr(c.body[0], depth + 1)}")
            else:
                out.append(f"{pad}  case {pat}")
                out.extend(_fmt_stmt(s, depth + 2) for s in c.body)
        out.append(f"{pad}end")
        return "\n".join(out)
    return ""
