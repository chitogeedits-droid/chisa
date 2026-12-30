"""Static checker producing structured diagnostics for humans and AI tools."""

from __future__ import annotations

import difflib

from . import ast_nodes as A
from .errors import ChisaError, Diagnostic
from .parser import parse_source
from .stdlib import BUILTIN_ARITY, BUILTIN_SIGNATURES
from .tokens import TYPE_NAMES

_CROSS_LANG_IDENT_FIXES: dict[str, str] = {
    "True": "true",
    "False": "false",
    "None": "null",
    "undefined": "null",
    "nil": "null",
    "console": "say",
    "length": "len",
}


class _Scope:
    __slots__ = ("parent", "vars", "fn_arity")

    def __init__(self, parent: _Scope | None = None) -> None:
        self.parent = parent
        self.vars: dict[str, bool] = {}  # name -> is_const
        self.fn_arity: dict[str, tuple[int, int | None]] = {}

    def define(self, name: str, is_const: bool = False, arity: tuple[int, int | None] | None = None) -> None:
        self.vars[name] = is_const
        if arity is not None:
            self.fn_arity[name] = arity

    def lookup(self, name: str) -> tuple[bool, bool]:
        cur: _Scope | None = self
        while cur is not None:
            if name in cur.vars:
                return True, cur.vars[name]
            cur = cur.parent
        return False, False

    def lookup_arity(self, name: str) -> tuple[int, int | None] | None:
        cur: _Scope | None = self
        while cur is not None:
            if name in cur.fn_arity:
                return cur.fn_arity[name]
            cur = cur.parent
        return None

    def all_names(self) -> list[str]:
        names: set[str] = set()
        cur: _Scope | None = self
        while cur is not None:
            names.update(cur.vars.keys())
            cur = cur.parent
        return sorted(names)


def _fn_arity(params: list[A.Param]) -> tuple[int, int]:
    required = sum(1 for p in params if p.default is None)
    return required, len(params)


def check_source(source: str, file: str = "<stdin>") -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    try:
        prog = parse_source(source, file)
    except ChisaError as exc:
        return [exc.diag]

    root = _Scope()
    for name in BUILTIN_SIGNATURES:
        root.define(name, is_const=True, arity=BUILTIN_ARITY.get(name))

    loop_depth = 0
    fn_depth = 0

    def warn(node: A.Node, code: str, msg: str, hint: str = "", suggestion: str = "") -> None:
        diags.append(Diagnostic("warning", code, msg, file, node.line, node.col, hint, suggestion))

    def err(node: A.Node, code: str, msg: str, hint: str = "", suggestion: str = "") -> None:
        diags.append(Diagnostic("error", code, msg, file, node.line, node.col, hint, suggestion))

    def suggest_name(name: str, scope: _Scope) -> tuple[str, str]:
        if name in _CROSS_LANG_IDENT_FIXES:
            fix = _CROSS_LANG_IDENT_FIXES[name]
            return f"Use '{fix}' in Chisa instead of '{name}'.", fix
        matches = difflib.get_close_matches(name, scope.all_names(), n=1, cutoff=0.72)
        if matches:
            return f"Did you mean '{matches[0]}'?", matches[0]
        return "", ""

    def check_type_name(node: A.Node, ann: str | None) -> None:
        if ann and ann not in TYPE_NAMES:
            matches = difflib.get_close_matches(ann, sorted(TYPE_NAMES), n=1, cutoff=0.6)
            hint = f"Did you mean '{matches[0]}'? Valid types: {', '.join(sorted(TYPE_NAMES))}" if matches else f"Valid types: {', '.join(sorted(TYPE_NAMES))}"
            warn(node, "W4001", f"Unknown type annotation '{ann}'.", hint, matches[0] if matches else "")

    def check_block(stmts: list[A.Node], scope: _Scope) -> None:
        terminated = False
        warned_dead = False
        for s in stmts:
            if terminated and not warned_dead:
                warn(s, "W4003", "Unreachable statement after terminating control flow.", "Remove dead code after return/break/continue/throw.")
                warned_dead = True
            check_stmt(s, scope)
            if isinstance(s, (A.ReturnStmt, A.BreakStmt, A.ContinueStmt, A.ThrowStmt)):
                terminated = True

    def check_stmt(node: A.Node, scope: _Scope) -> None:
        nonlocal loop_depth, fn_depth
        if isinstance(node, A.LetStmt):
            check_type_name(node, node.type_ann)
            if node.value is not None:
                check_expr(node.value, scope)
            fn_a = _fn_arity(node.value.params) if isinstance(node.value, A.FnExpr) else None
            scope.define(node.name, is_const=node.is_const, arity=fn_a)
            return
        if isinstance(node, A.AssignStmt):
            check_expr(node.value, scope)
            if isinstance(node.target, A.Ident):
                found, is_const = scope.lookup(node.target.name)
                if not found:
                    hint, sug = suggest_name(node.target.name, scope)
                    err(node, "E4002", f"Assignment to undefined variable '{node.target.name}'.", hint or f"Use: let {node.target.name} = ...", sug)
                elif is_const:
                    err(node, "E4003", f"Cannot reassign constant '{node.target.name}'.", "Use 'let' instead of 'const' if mutation is needed.")
            else:
                check_expr(node.target, scope)
            return
        if isinstance(node, A.ExprStmt):
            check_expr(node.expr, scope)
            return
        if isinstance(node, A.FnDecl):
            scope.define(node.name, is_const=False, arity=_fn_arity(node.params))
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
            check_block(node.body, f_scope)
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
                check_block(br.body, _Scope(scope))
            if node.else_body:
                check_block(node.else_body, _Scope(scope))
            return
        if isinstance(node, A.ForStmt):
            check_expr(node.iterable, scope)
            l_scope = _Scope(scope)
            l_scope.define(node.var)
            loop_depth += 1
            check_block(node.body, l_scope)
            loop_depth -= 1
            return
        if isinstance(node, A.WhileStmt):
            check_expr(node.cond, scope)
            loop_depth += 1
            check_block(node.body, _Scope(scope))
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
            check_block(node.body, _Scope(scope))
            c_scope = _Scope(scope)
            if node.catch_name:
                c_scope.define(node.catch_name)
            check_block(node.catch_body, c_scope)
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
                hint, sug = suggest_name(node.name, scope)
                warn(node, "W4002", f"Potentially undefined identifier '{node.name}'.", hint, sug)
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
            if isinstance(node.callee, A.Ident):
                arity = scope.lookup_arity(node.callee.name)
                if arity is not None:
                    min_a, max_a = arity
                    got = len(node.args)
                    if got < min_a:
                        sig = BUILTIN_SIGNATURES.get(node.callee.name, "")
                        err(node, "E4007", f"'{node.callee.name}()' expects at least {min_a} argument(s), got {got}.", sig)
                    elif max_a is not None and got > max_a:
                        sig = BUILTIN_SIGNATURES.get(node.callee.name, "")
                        err(node, "E4007", f"'{node.callee.name}()' expects at most {max_a} argument(s), got {got}.", sig)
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
            check_block(node.body, f_scope)
            fn_depth -= 1
            return
        if isinstance(node, A.MatchExpr):
            check_expr(node.subject, scope)
            for c in node.cases:
                if c.pattern is not None:
                    check_expr(c.pattern, scope)
                c_scope = _Scope(scope)
                if c.is_expr:
                    for s in c.body:
                        check_expr(s, c_scope)
                else:
                    check_block(c.body, c_scope)

    # Pre-register top-level functions so mutually recursive functions and forward calls check cleanly.
    for stmt in prog.body:
        if isinstance(stmt, A.FnDecl):
            root.define(stmt.name, is_const=False, arity=_fn_arity(stmt.params))

    has_wildcard_use = any(isinstance(s, A.UseStmt) and not s.alias for s in prog.body)
    check_block(prog.body, root)

    if has_wildcard_use:
        diags = [d for d in diags if d.code != "W4002"]
    return diags
