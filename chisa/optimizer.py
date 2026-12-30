"""Pure AST optimization pass for Chisa (constant folding & algebraic simplifications).

Preserves exact Chisa runtime semantics including string concatenation, division
returning int when exact, short-circuit logic, and side effects.
"""

from __future__ import annotations

from typing import Any

from . import ast_nodes as A


def _is_num_lit(node: A.Node | None) -> bool:
    return isinstance(node, A.Literal) and node.kind in ("int", "float") and not isinstance(node.value, bool)


def _fold_expr(node: A.Node | None) -> A.Node | None:
    if node is None:
        return None
    if isinstance(node, A.UnaryExpr):
        op = _fold_expr(node.operand)
        node.operand = op
        if isinstance(op, A.Literal):
            if node.op == "-" and op.kind in ("int", "float"):
                return A.Literal(line=node.line, col=node.col, value=-op.value, kind=op.kind)
            if node.op == "+" and op.kind in ("int", "float"):
                return op
            if node.op == "not":
                truthy = not (op.value is None or op.value is False or op.value == 0 or op.value == "")
                return A.Literal(line=node.line, col=node.col, value=not truthy, kind="bool")
        return node

    if isinstance(node, A.BinaryExpr):
        node.left = _fold_expr(node.left)
        node.right = _fold_expr(node.right)
        l, r = node.left, node.right
        if _is_num_lit(l) and _is_num_lit(r):
            lv, rv = l.value, r.value  # type: ignore[union-attr]
            if node.op == "+":
                v = lv + rv
                return A.Literal(line=node.line, col=node.col, value=v, kind=("int" if isinstance(v, int) else "float"))
            if node.op == "-":
                v = lv - rv
                return A.Literal(line=node.line, col=node.col, value=v, kind=("int" if isinstance(v, int) else "float"))
            if node.op == "*":
                v = lv * rv
                return A.Literal(line=node.line, col=node.col, value=v, kind=("int" if isinstance(v, int) else "float"))
            if node.op == "/" and rv != 0:
                v = lv / rv
                if isinstance(v, float) and v.is_integer():
                    return A.Literal(line=node.line, col=node.col, value=int(v), kind="int")
                return A.Literal(line=node.line, col=node.col, value=v, kind="float")
            if node.op == "%" and rv != 0:
                v = lv % rv
                return A.Literal(line=node.line, col=node.col, value=v, kind=("int" if isinstance(v, int) else "float"))
            if node.op == "**" and abs(rv) <= 64 and abs(lv) <= 1024:
                v = lv ** rv
                if isinstance(v, (int, float)):
                    return A.Literal(line=node.line, col=node.col, value=v, kind=("int" if isinstance(v, int) else "float"))
            if node.op == "==":
                return A.Literal(line=node.line, col=node.col, value=(lv == rv), kind="bool")
            if node.op == "!=":
                return A.Literal(line=node.line, col=node.col, value=(lv != rv), kind="bool")
            if node.op == "<":
                return A.Literal(line=node.line, col=node.col, value=(lv < rv), kind="bool")
            if node.op == "<=":
                return A.Literal(line=node.line, col=node.col, value=(lv <= rv), kind="bool")
            if node.op == ">":
                return A.Literal(line=node.line, col=node.col, value=(lv > rv), kind="bool")
            if node.op == ">=":
                return A.Literal(line=node.line, col=node.col, value=(lv >= rv), kind="bool")

        if isinstance(l, A.Literal) and isinstance(r, A.Literal) and l.kind == "str" and r.kind == "str" and node.op == "+":
            return A.Literal(line=node.line, col=node.col, value=l.value + r.value, kind="str")

        # Safe algebraic identity folding (only when other side is guaranteed numeric isn't needed for -0/+0? Keep strict: only when neutral!)
        if node.op == "*" and _is_num_lit(r) and r.value == 1 and isinstance(l, A.Literal) and l.kind in ("int", "float"):  # type: ignore[union-attr]
            return l
        return node

    if isinstance(node, A.ListExpr):
        node.items = [_fold_expr(x) for x in node.items]  # type: ignore[misc]
    elif isinstance(node, A.MapExpr):
        for e in node.entries:
            e.value = _fold_expr(e.value)
    elif isinstance(node, A.RangeExpr):
        node.start = _fold_expr(node.start)
        node.end = _fold_expr(node.end)
    elif isinstance(node, A.CallExpr):
        node.callee = _fold_expr(node.callee)
        node.args = [_fold_expr(a) for a in node.args]  # type: ignore[misc]
    elif isinstance(node, A.IndexExpr):
        node.obj = _fold_expr(node.obj)
        node.index = _fold_expr(node.index)
    elif isinstance(node, A.MemberExpr):
        node.obj = _fold_expr(node.obj)
    elif isinstance(node, A.InterpString):
        node.parts = [(is_e, _fold_expr(p) if is_e else p) for is_e, p in node.parts]
    elif isinstance(node, A.FnExpr):
        node.body = _fold_block(node.body)
    elif isinstance(node, A.MatchExpr):
        node.subject = _fold_expr(node.subject)
        for c in node.cases:
            c.pattern = _fold_expr(c.pattern)
            if c.is_expr:
                c.body = [_fold_expr(b) for b in c.body]  # type: ignore[misc]
            else:
                c.body = _fold_block(c.body)
    return node


def _fold_stmt(node: A.Node) -> A.Node:
    if isinstance(node, A.LetStmt):
        node.value = _fold_expr(node.value)
    elif isinstance(node, A.AssignStmt):
        node.value = _fold_expr(node.value)
    elif isinstance(node, A.ExprStmt):
        node.expr = _fold_expr(node.expr)
    elif isinstance(node, A.ReturnStmt):
        node.value = _fold_expr(node.value)
    elif isinstance(node, A.ThrowStmt):
        node.value = _fold_expr(node.value)
    elif isinstance(node, A.FnDecl):
        node.body = _fold_block(node.body)
    elif isinstance(node, A.StructDecl):
        for f in node.fields:
            f.default = _fold_expr(f.default)
        node.methods = [_fold_stmt(m) for m in node.methods]  # type: ignore[misc]
    elif isinstance(node, A.IfStmt):
        for br in node.branches:
            br.cond = _fold_expr(br.cond)
            br.body = _fold_block(br.body)
        node.else_body = _fold_block(node.else_body)
    elif isinstance(node, A.ForStmt):
        node.iterable = _fold_expr(node.iterable)
        node.body = _fold_block(node.body)
    elif isinstance(node, A.WhileStmt):
        node.cond = _fold_expr(node.cond)
        node.body = _fold_block(node.body)
    elif isinstance(node, A.TryStmt):
        node.body = _fold_block(node.body)
        node.catch_body = _fold_block(node.catch_body)
    return node


def _fold_block(stmts: list[A.Node]) -> list[A.Node]:
    return [_fold_stmt(s) for s in stmts]


def optimize_program(prog: A.Program) -> A.Program:
    """Apply safe semantic-preserving AST optimizations in place and return prog."""
    prog.body = _fold_block(prog.body)
    return prog
