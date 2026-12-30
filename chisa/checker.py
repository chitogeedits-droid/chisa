"""Static checker with gradual type inference and structured diagnostics."""

from __future__ import annotations

import difflib

from . import ast_nodes as A
from .errors import ChisaError, Diagnostic
from .parser import parse_source
from .stdlib import BUILTIN_ARITY, BUILTIN_SIGNATURES
from .tokens import TYPE_NAMES
from .types import is_valid_type, normalize_type, parse_type, format_type, types_compatible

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
    __slots__ = ("parent", "vars", "types", "fn_sig")

    def __init__(self, parent: _Scope | None = None) -> None:
        self.parent = parent
        self.vars: dict[str, bool] = {}  # name -> is_const
        self.types: dict[str, str] = {}  # name -> inferred/annotated type or 'any'
        self.fn_sig: dict[str, tuple[int, int | None, list[str], str]] = {}  # (min, max, param_types, ret_type)

    def define(
        self,
        name: str,
        is_const: bool = False,
        var_type: str = "any",
        sig: tuple[int, int | None, list[str], str] | None = None,
    ) -> None:
        self.vars[name] = is_const
        self.types[name] = var_type
        if sig is not None:
            self.fn_sig[name] = sig

    def lookup(self, name: str) -> tuple[bool, bool]:
        cur: _Scope | None = self
        while cur is not None:
            if name in cur.vars:
                return True, cur.vars[name]
            cur = cur.parent
        return False, False

    def lookup_type(self, name: str) -> str:
        cur: _Scope | None = self
        while cur is not None:
            if name in cur.types:
                return cur.types[name]
            cur = cur.parent
        return "any"

    def lookup_sig(self, name: str) -> tuple[int, int | None, list[str], str] | None:
        cur: _Scope | None = self
        while cur is not None:
            if name in cur.fn_sig:
                return cur.fn_sig[name]
            cur = cur.parent
        return None

    def all_names(self) -> list[str]:
        names: set[str] = set()
        cur: _Scope | None = self
        while cur is not None:
            names.update(cur.vars.keys())
            cur = cur.parent
        return sorted(names)


def _types_compatible(actual: str, expected: str) -> bool:
    return types_compatible(actual, expected)


def _fn_sig(params: list[A.Param], ret_type: str | None) -> tuple[int, int, list[str], str]:
    required = sum(1 for p in params if p.default is None)
    p_types = [normalize_type(p.type_ann) if is_valid_type(p.type_ann) else "any" for p in params]
    r_type = normalize_type(ret_type) if is_valid_type(ret_type) else "any"
    return required, len(params), p_types, r_type


def _always_returns(stmts: list[A.Node]) -> bool:
    for s in stmts:
        if isinstance(s, (A.ReturnStmt, A.ThrowStmt)):
            return True
        if isinstance(s, A.IfStmt) and s.else_body:
            if all(_always_returns(br.body) for br in s.branches) and _always_returns(s.else_body):
                return True
    return False


def check_source(source: str, file: str = "<stdin>") -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    try:
        prog = parse_source(source, file)
    except ChisaError as exc:
        return [exc.diag]

    root = _Scope()
    for name in BUILTIN_SIGNATURES:
        ar = BUILTIN_ARITY.get(name)
        sig = (ar[0], ar[1], [], "any") if ar is not None else None
        root.define(name, is_const=True, var_type="fn", sig=sig)

    loop_depth = 0
    fn_stack: list[tuple[str, str]] = []  # (fn_name, return_type)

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
        if ann and not is_valid_type(ann):
            matches = difflib.get_close_matches(ann, sorted(TYPE_NAMES), n=1, cutoff=0.6)
            hint = f"Did you mean '{matches[0]}'? Valid types: {', '.join(sorted(TYPE_NAMES))}, T?, A | B, list[T], map[K, V]" if matches else f"Valid types: {', '.join(sorted(TYPE_NAMES))}, T?, A | B, list[T], map[K, V]"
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
        nonlocal loop_depth
        if isinstance(node, A.LetStmt):
            check_type_name(node, node.type_ann)
            val_type = check_expr(node.value, scope) if node.value is not None else "null"
            ann_t = normalize_type(node.type_ann) if (node.type_ann and is_valid_type(node.type_ann)) else None
            if ann_t:
                parsed_ann = parse_type(ann_t)
                if parsed_ann and parsed_ann[0] == "list" and isinstance(node.value, A.ListExpr):
                    elem_t = format_type(parsed_ann[1])
                    for item in node.value.items:
                        it = check_expr(item, scope)
                        if not _types_compatible(it, elem_t):
                            err(item, "E4008", f"List element type mismatch for '{node.name}': expected '{elem_t}', got '{it}'.")
                elif parsed_ann and parsed_ann[0] == "map" and isinstance(node.value, A.MapExpr):
                    val_expected = format_type(parsed_ann[1][1])
                    for entry in node.value.entries:
                        et = check_expr(entry.value, scope)
                        if not _types_compatible(et, val_expected):
                            err(entry, "E4008", f"Map value type mismatch for '{node.name}.{entry.key}': expected '{val_expected}', got '{et}'.")
                elif not _types_compatible(val_type, ann_t):
                    err(node, "E4008", f"Type mismatch for '{node.name}': expected '{ann_t}', got '{val_type}'.", f"Change value to '{ann_t}' or widen annotation.")
            final_t = ann_t or val_type
            sig = _fn_sig(node.value.params, node.value.return_type) if isinstance(node.value, A.FnExpr) else None
            scope.define(node.name, is_const=node.is_const, var_type=final_t, sig=sig)
            return
        if isinstance(node, A.AssignStmt):
            val_type = check_expr(node.value, scope)
            if isinstance(node.target, A.Ident):
                found, is_const = scope.lookup(node.target.name)
                if not found:
                    hint, sug = suggest_name(node.target.name, scope)
                    err(node, "E4002", f"Assignment to undefined variable '{node.target.name}'.", hint or f"Use: let {node.target.name} = ...", sug)
                elif is_const:
                    err(node, "E4003", f"Cannot reassign constant '{node.target.name}'.", "Use 'let' instead of 'const' if mutation is needed.")
                elif node.op == "=":
                    expected_t = scope.lookup_type(node.target.name)
                    if expected_t != "any" and val_type != "any" and not _types_compatible(val_type, expected_t):
                        # Only report strict mismatch when variable was explicitly typed; otherwise widen to 'any'.
                        if expected_t in ("int", "float", "num", "str", "bool", "list", "map", "tensor", "fn"):
                            scope.types[node.target.name] = "any"
            else:
                check_expr(node.target, scope)
            return
        if isinstance(node, A.ExprStmt):
            check_expr(node.expr, scope)
            return
        if isinstance(node, A.FnDecl):
            sig = _fn_sig(node.params, node.return_type)
            scope.define(node.name, is_const=False, var_type="fn", sig=sig)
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
                p_t = normalize_type(p.type_ann) if (p.type_ann and is_valid_type(p.type_ann)) else "any"
                f_scope.define(p.name, var_type=p_t)
            ret_t = normalize_type(node.return_type) if (node.return_type and is_valid_type(node.return_type)) else "any"
            fn_stack.append((node.name, ret_t))
            check_block(node.body, f_scope)
            fn_stack.pop()
            if ret_t not in ("any", "null") and not _always_returns(node.body):
                warn(node, "W4004", f"Function '{node.name}' declares return type '{ret_t}' but may exit without returning a value.", "Add a 'return' on every path.")
            return
        if isinstance(node, A.ReturnStmt):
            if not fn_stack:
                err(node, "E4005", "'return' used outside a function.")
            ret_val_t = check_expr(node.value, scope) if node.value is not None else "null"
            if fn_stack:
                fn_nm, exp_ret = fn_stack[-1]
                if exp_ret != "any" and not _types_compatible(ret_val_t, exp_ret):
                    err(node, "E4008", f"Return type mismatch in '{fn_nm}': expected '{exp_ret}', got '{ret_val_t}'.")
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
            elem_t = "int" if isinstance(node.iterable, A.RangeExpr) else "any"
            l_scope.define(node.var, var_type=elem_t)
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
                c_scope.define(node.catch_name, var_type="str")
            check_block(node.catch_body, c_scope)
            return
        if isinstance(node, A.ThrowStmt):
            check_expr(node.value, scope)
            return
        if isinstance(node, A.UseStmt):
            if node.alias:
                scope.define(node.alias, var_type="map")
            return
        if isinstance(node, A.StructDecl):
            req = sum(1 for f in node.fields if f.default is None)
            ftypes = [normalize_type(f.type_ann) if (f.type_ann and is_valid_type(f.type_ann)) else "any" for f in node.fields]
            scope.define(node.name, is_const=True, var_type="fn", sig=(req, len(node.fields), ftypes, "map"))
            seen_f: set[str] = set()
            for f in node.fields:
                if f.name in seen_f:
                    err(f, "E4004", f"Duplicate field '{f.name}' in struct '{node.name}'.")
                seen_f.add(f.name)
                check_type_name(f, f.type_ann)
                if f.default is not None:
                    dt = check_expr(f.default, scope)
                    if f.type_ann and is_valid_type(f.type_ann) and not _types_compatible(dt, normalize_type(f.type_ann)):
                        err(f, "E4008", f"Default value type mismatch for '{node.name}.{f.name}'.")
            for m in node.methods:
                m_scope = _Scope(scope)
                for p in m.params:
                    check_type_name(p, p.type_ann)
                    if p.default is not None:
                        check_expr(p.default, scope)
                    pt = "map" if p.name == "self" and not p.type_ann else (normalize_type(p.type_ann) if (p.type_ann and is_valid_type(p.type_ann)) else "any")
                    m_scope.define(p.name, var_type=pt)
                rt = normalize_type(m.return_type) if (m.return_type and is_valid_type(m.return_type)) else "any"
                fn_stack.append((f"{node.name}.{m.name}", rt))
                check_block(m.body, m_scope)
                fn_stack.pop()
                if rt not in ("any", "null") and not _always_returns(m.body):
                    warn(m, "W4004", f"Method '{node.name}.{m.name}' declares return type '{rt}' but may exit without returning a value.")
            return

    def check_expr(node: A.Node | None, scope: _Scope) -> str:
        if node is None:
            return "null"
        if isinstance(node, A.Literal):
            return node.kind
        if isinstance(node, A.InterpString):
            for is_expr, payload in node.parts:
                if is_expr:
                    check_expr(payload, scope)
            return "str"
        if isinstance(node, A.Ident):
            found, _ = scope.lookup(node.name)
            if not found:
                hint, sug = suggest_name(node.name, scope)
                warn(node, "W4002", f"Potentially undefined identifier '{node.name}'.", hint, sug)
                return "any"
            return scope.lookup_type(node.name)
        if isinstance(node, A.ListExpr):
            item_types = {check_expr(x, scope) for x in node.items}
            if len(item_types) == 1:
                only = next(iter(item_types))
                if only != "any":
                    return f"list[{only}]"
            return "list"
        if isinstance(node, A.MapExpr):
            val_types = {check_expr(e.value, scope) for e in node.entries}
            if len(val_types) == 1:
                only = next(iter(val_types))
                if only != "any":
                    return f"map[str, {only}]"
            return "map"
        if isinstance(node, A.RangeExpr):
            check_expr(node.start, scope)
            check_expr(node.end, scope)
            return "list[int]"
        if isinstance(node, A.UnaryExpr):
            op_t = check_expr(node.operand, scope)
            if node.op == "not":
                return "bool"
            if op_t in ("int", "float", "num"):
                return op_t
            return "num"
        if isinstance(node, A.BinaryExpr):
            lt = check_expr(node.left, scope)
            rt = check_expr(node.right, scope)
            if node.op in ("==", "!=", "<", "<=", ">", ">=", "in"):
                return "bool"
            if node.op == "+":
                if lt == "str" or rt == "str":
                    return "str"
                if lt == "int" and rt == "int":
                    return "int"
                if lt in ("int", "float", "num") and rt in ("int", "float", "num"):
                    return "num"
                return "any"
            if node.op in ("-", "*", "%", "**"):
                if lt == "int" and rt == "int" and node.op != "**":
                    return "int"
                if lt in ("int", "float", "num") and rt in ("int", "float", "num"):
                    return "num"
                return "any"
            if node.op == "/":
                return "num"
            return "any"
        if isinstance(node, A.CallExpr):
            check_expr(node.callee, scope)
            arg_types = [check_expr(a, scope) for a in node.args]
            if isinstance(node.callee, A.Ident):
                sig = scope.lookup_sig(node.callee.name)
                if sig is not None:
                    min_a, max_a, p_types, ret_t = sig
                    got = len(node.args)
                    if got < min_a:
                        bsig = BUILTIN_SIGNATURES.get(node.callee.name, "")
                        err(node, "E4007", f"'{node.callee.name}()' expects at least {min_a} argument(s), got {got}.", bsig)
                    elif max_a is not None and got > max_a:
                        bsig = BUILTIN_SIGNATURES.get(node.callee.name, "")
                        err(node, "E4007", f"'{node.callee.name}()' expects at most {max_a} argument(s), got {got}.", bsig)
                    for idx, (at, pt) in enumerate(zip(arg_types, p_types)):
                        if pt != "any" and not _types_compatible(at, pt):
                            err(node, "E4008", f"Argument {idx + 1} of '{node.callee.name}()' expects '{pt}', got '{at}'.")
                    return ret_t
            return "any"
        if isinstance(node, A.IndexExpr):
            check_expr(node.obj, scope)
            check_expr(node.index, scope)
            return "any"
        if isinstance(node, A.MemberExpr):
            check_expr(node.obj, scope)
            return "any"
        if isinstance(node, A.FnExpr):
            check_type_name(node, node.return_type)
            f_scope = _Scope(scope)
            for p in node.params:
                check_type_name(p, p.type_ann)
                if p.default is not None:
                    check_expr(p.default, scope)
                f_scope.define(p.name, var_type=(normalize_type(p.type_ann) if (p.type_ann and is_valid_type(p.type_ann)) else "any"))
            ret_t = normalize_type(node.return_type) if (node.return_type and is_valid_type(node.return_type)) else "any"
            fn_stack.append(("<anon>", ret_t))
            check_block(node.body, f_scope)
            fn_stack.pop()
            return "fn"
        if isinstance(node, A.MatchExpr):
            check_expr(node.subject, scope)
            arm_types: set[str] = set()
            for c in node.cases:
                if c.pattern is not None:
                    check_expr(c.pattern, scope)
                c_scope = _Scope(scope)
                if c.is_expr:
                    for s in c.body:
                        arm_types.add(check_expr(s, c_scope))
                else:
                    check_block(c.body, c_scope)
                    arm_types.add("any")
            return next(iter(arm_types)) if len(arm_types) == 1 else "any"
        return "any"

    for stmt in prog.body:
        if isinstance(stmt, A.FnDecl):
            root.define(stmt.name, is_const=False, var_type="fn", sig=_fn_sig(stmt.params, stmt.return_type))
        elif isinstance(stmt, A.StructDecl):
            req = sum(1 for f in stmt.fields if f.default is None)
            ftypes = [normalize_type(f.type_ann) if (f.type_ann and is_valid_type(f.type_ann)) else "any" for f in stmt.fields]
            root.define(stmt.name, is_const=True, var_type="fn", sig=(req, len(stmt.fields), ftypes, "map"))

    has_wildcard_use = any(isinstance(s, A.UseStmt) and not s.alias for s in prog.body)
    check_block(prog.body, root)

    if has_wildcard_use:
        diags = [d for d in diags if d.code != "W4002"]
    return diags
