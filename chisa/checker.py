"""Static checker producing structured diagnostics for humans and AI tools."""

from __future__ import annotations

from . import ast_nodes as A
from .errors import ChisaError, Diagnostic
from .parser import parse_source
from .stdlib import BUILTIN_SIGNATURES
from .tokens import TYPE_NAMES


class _Scope:
    def __init__(self, parent: _Scope | None = None) -> None:
        self.parent = parent
        self.vars: dict[str, bool] = {}  # name -> is_const

    def define(self, name: str, is_const: bool = False) -> None:
        self.vars[name] = is_const

    def lookup(self, name: str) -> tuple[bool, bool]:
        if name in self.vars:
            return True, self.vars[name]
        if self.parent is not None:
            return self.parent.lookup(name)
        return False, False


def check_source(source: str, file: str = "<stdin>") -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    try:
        prog = parse_source(source, file)
    except ChisaError as exc:
        return [exc.diag]

    root = _Scope()
    for name in BUILTIN_SIGNATURES:
        root.define(name, is_const=True)

    loop_depth = 0
    fn_depth = 0

    def warn(node: A.Node, code: str, msg: str, hint: str = "") -> None:
        diags.append(Diagnostic("warning", code, msg, file, node.line, node.col, hint))

    def err(node: A.Node, code: str, msg: str, hint: str = "") -> None:
        diags.append(Diagnostic("error", code, msg, file, node.line, node.col, hint))

    def check_type_name(node: A.Node, ann: str | None) -> None:
        if ann and ann not in TYPE_NAMES:
            warn(node, "W4001", f"Unknown type annotation '{ann}'.", f"Valid types: {', '.join(sorted(TYPE_NAMES))}")

    def check_stmt(node: A.Node, scope: _Scope) -> None:
        nonlocal loop_depth, fn_depth
        if isinstance(node, A.LetStmt):
            check_type_name(node, node.type_ann)
            if node.value is not None:
                check_expr(node.value, scope)
            scope.define(node.name, is_const=node.is_const)
            return
        if isinstance(node, A.AssignStmt):
            check_expr(node.value, scope)
            if isinstance(node.target, A.Ident):
                found, is_const = scope.lookup(node.target.name)
                if not found:
                    err(node, "E4002", f"Assignment to undefined variable '{node.target.name}'.", f"Use: let {node.target.name} = ...")
                elif is_const:
                    err(node, "E4003", f"Cannot reassign constant '{node.target.name}'.", "Use 'let' instead of 'const' if mutation is needed.")
            else:
                check_expr(node.target, scope)
            return
        if isinstance(node, A.ExprStmt):
            check_expr(node.expr, scope)
            return
        if isinstance(node, A.FnDecl):
            scope.define(node.name, is_const=False)
            check_type_name(node, node.return_type)
            f_scope = _Scope(scope)
            seen: set[str] = set()
            for p in node.params:
                if p.name in seen:
                    err(p, "E4004", f"Duplicate parameter '{p.name}' in function '{node.name}'.")
                seen.add(p.name)
                check_type_name(p, p.type_ann)
                if p.default is not None:
                    check_expr(p.default, scope)
                f_scope.define(p.name)
            fn_depth += 1
            for s in node.body:
                check_stmt(s, f_scope)
            fn_depth -= 1
            return
        if isinstance(node, A.ReturnStmt):
            if fn_depth == 0:
                err(node, "E4005", "'return' used outside a function.")
            if node.value is not None:
                check_expr(node.value, scope)
            return
        if isinstance(node, A.IfStmt):
            for br in node.branches:
                check_expr(br.cond, scope)
                b_scope = _Scope(scope)
                for s in br.body:
                    check_stmt(s, b_scope)
            if node.else_body:
                e_scope = _Scope(scope)
                for s in node.else_body:
                    check_stmt(s, e_scope)
            return
        if isinstance(node, A.ForStmt):
            check_expr(node.iterable, scope)
            l_scope = _Scope(scope)
            l_scope.define(node.var)
            loop_depth += 1
            for s in node.body:
                check_stmt(s, l_scope)
            loop_depth -= 1
            return
        if isinstance(node, A.WhileStmt):
            check_expr(node.cond, scope)
            l_scope = _Scope(scope)
            loop_depth += 1
            for s in node.body:
                check_stmt(s, l_scope)
            loop_depth -= 1
            return
        if isinstance(node, A.BreakStmt):
            if loop_depth == 0:
                err(node, "E4006", "'break' used outside a loop.")
            return
        if isinstance(node, A.ContinueStmt):
            if loop_depth == 0:
                err(node, "E4006", "'continue' used outside a loop.")
            return
        if isinstance(node, A.TryStmt):
            t_scope = _Scope(scope)
            for s in node.body:
                check_stmt(s, t_scope)
            c_scope = _Scope(scope)
            if node.catch_name:
                c_scope.define(node.catch_name)
            for s in node.catch_body:
                check_stmt(s, c_scope)
            return
        if isinstance(node, A.ThrowStmt):
            check_expr(node.value, scope)
            return
        if isinstance(node, A.UseStmt):
            if node.alias:
                scope.define(node.alias)
            return

    def check_expr(node: A.Node | None, scope: _Scope) -> None:
        nonlocal fn_depth
        if node is None:
            return
        if isinstance(node, A.Ident):
            found, _ = scope.lookup(node.name)
            if not found:
                warn(node, "W4002", f"Potentially undefined identifier '{node.name}'.")
            return
        if isinstance(node, A.InterpString):
            for is_expr, payload in node.parts:
                if is_expr:
                    check_expr(payload, scope)
            return
        if isinstance(node, A.ListExpr):
            for x in node.items:
                check_expr(x, scope)
            return
        if isinstance(node, A.MapExpr):
            for e in node.entries:
                check_expr(e.value, scope)
            return
        if isinstance(node, A.RangeExpr):
            check_expr(node.start, scope)
            check_expr(node.end, scope)
            return
        if isinstance(node, A.UnaryExpr):
            check_expr(node.operand, scope)
            return
        if isinstance(node, A.BinaryExpr):
            check_expr(node.left, scope)
            check_expr(node.right, scope)
            return
        if isinstance(node, A.CallExpr):
            check_expr(node.callee, scope)
            for a in node.args:
                check_expr(a, scope)
            return
        if isinstance(node, A.IndexExpr):
            check_expr(node.obj, scope)
            check_expr(node.index, scope)
            return
        if isinstance(node, A.MemberExpr):
            check_expr(node.obj, scope)
            return
        if isinstance(node, A.FnExpr):
            check_type_name(node, node.return_type)
            f_scope = _Scope(scope)
            for p in node.params:
                check_type_name(p, p.type_ann)
                if p.default is not None:
                    check_expr(p.default, scope)
                f_scope.define(p.name)
            fn_depth += 1
            for s in node.body:
                check_stmt(s, f_scope)
            fn_depth -= 1
            return
        if isinstance(node, A.MatchExpr):
            check_expr(node.subject, scope)
            for c in node.cases:
                if c.pattern is not None:
                    check_expr(c.pattern, scope)
                c_scope = _Scope(scope)
                for s in c.body:
                    if c.is_expr:
                        check_expr(s, c_scope)
                    else:
                        check_stmt(s, c_scope)

    # Pre-register top-level functions so mutually recursive functions check cleanly.
    for stmt in prog.body:
        if isinstance(stmt, A.FnDecl):
            root.define(stmt.name, is_const=False)

    has_wildcard_use = any(isinstance(s, A.UseStmt) and not s.alias for s in prog.body)
    for stmt in prog.body:
        check_stmt(stmt, root)

    # Suppress undefined-identifier warnings when an unaliased module import is present.
    if has_wildcard_use:
        diags = [d for d in diags if d.code != "W4002"]
    return diags
