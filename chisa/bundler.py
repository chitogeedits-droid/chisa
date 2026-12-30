"""Module resolution and cycle-safe AST bundling for standalone Chisa builds."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import ast_nodes as A
from .errors import ChisaError
from .parser import parse_source


def resolve_module_path(raw_path: str, current_file: str) -> Path:
    base = Path(current_file).resolve().parent if current_file not in ("<stdin>", "<eval>", "<repl>") else Path.cwd()
    cand = Path(raw_path)
    if not cand.is_absolute():
        cand = base / raw_path
    if cand.suffix == "":
        for ext in (".chisa", ".csa"):
            if cand.with_suffix(ext).is_file():
                cand = cand.with_suffix(ext)
                break
    return cand.resolve()


def collect_exports(stmts: list[A.Node]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for s in stmts:
        if isinstance(s, (A.LetStmt, A.FnDecl)):
            if not s.name.startswith("_") and s.name not in seen:
                seen.add(s.name)
                names.append(s.name)
        elif isinstance(s, A.UseStmt) and s.alias:
            if not s.alias.startswith("_") and s.alias not in seen:
                seen.add(s.alias)
                names.append(s.alias)
    return names


def has_use_stmt(node: A.Node | None) -> bool:
    if node is None:
        return False
    stack: list[Any] = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, A.UseStmt):
            return True
        if isinstance(cur, A.Program):
            stack.extend(cur.body)
        elif isinstance(cur, A.IfStmt):
            for br in cur.branches:
                stack.extend(br.body)
            stack.extend(cur.else_body)
        elif isinstance(cur, (A.ForStmt, A.WhileStmt, A.FnDecl, A.FnExpr)):
            stack.extend(cur.body)
        elif isinstance(cur, A.TryStmt):
            stack.extend(cur.body)
            stack.extend(cur.catch_body)
        elif isinstance(cur, A.MatchExpr):
            for c in cur.cases:
                stack.extend(c.body)
    return False


def has_nested_fn(stmts: list[A.Node]) -> bool:
    """Return True if any nested function or lambda exists anywhere inside stmts."""
    stack: list[Any] = list(stmts)
    while stack:
        n = stack.pop()
        if isinstance(n, (A.FnDecl, A.FnExpr)):
            return True
        if isinstance(n, A.IfStmt):
            for br in n.branches:
                stack.append(br.cond)
                stack.extend(br.body)
            stack.extend(n.else_body)
        elif isinstance(n, A.ForStmt):
            stack.append(n.iterable)
            stack.extend(n.body)
        elif isinstance(n, A.WhileStmt):
            stack.append(n.cond)
            stack.extend(n.body)
        elif isinstance(n, A.TryStmt):
            stack.extend(n.body)
            stack.extend(n.catch_body)
        elif isinstance(n, A.MatchExpr):
            stack.append(n.subject)
            for c in n.cases:
                if c.pattern is not None:
                    stack.append(c.pattern)
                stack.extend(c.body)
        elif isinstance(n, A.LetStmt):
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.AssignStmt):
            stack.append(n.target)
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.ExprStmt):
            if n.expr is not None:
                stack.append(n.expr)
        elif isinstance(n, A.ReturnStmt):
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.ThrowStmt):
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.CallExpr):
            if n.callee is not None:
                stack.append(n.callee)
            stack.extend(n.args)
        elif isinstance(n, A.ListExpr):
            stack.extend(n.items)
        elif isinstance(n, A.MapExpr):
            for e in n.entries:
                stack.append(e.value)
        elif isinstance(n, A.BinaryExpr):
            stack.append(n.left)
            stack.append(n.right)
        elif isinstance(n, A.UnaryExpr):
            stack.append(n.operand)
        elif isinstance(n, A.IndexExpr):
            stack.append(n.obj)
            stack.append(n.index)
        elif isinstance(n, A.MemberExpr):
            stack.append(n.obj)
        elif isinstance(n, A.InterpString):
            for is_expr, payload in n.parts:
                if is_expr:
                    stack.append(payload)
    return False


def has_strict_contracts(prog: A.Program) -> bool:
    """Return True if any const declaration or type annotation appears anywhere in the AST."""
    stack: list[Any] = list(prog.body)
    while stack:
        n = stack.pop()
        if isinstance(n, A.LetStmt):
            if n.is_const or n.type_ann:
                return True
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, (A.FnDecl, A.FnExpr)):
            if n.return_type or any(p.type_ann for p in n.params):
                return True
            for p in n.params:
                if p.default is not None:
                    stack.append(p.default)
            stack.extend(n.body)
        elif isinstance(n, A.IfStmt):
            for br in n.branches:
                stack.append(br.cond)
                stack.extend(br.body)
            stack.extend(n.else_body)
        elif isinstance(n, A.ForStmt):
            stack.append(n.iterable)
            stack.extend(n.body)
        elif isinstance(n, A.WhileStmt):
            stack.append(n.cond)
            stack.extend(n.body)
        elif isinstance(n, A.TryStmt):
            stack.extend(n.body)
            stack.extend(n.catch_body)
        elif isinstance(n, A.MatchExpr):
            stack.append(n.subject)
            for c in n.cases:
                if c.pattern is not None:
                    stack.append(c.pattern)
                stack.extend(c.body)
        elif isinstance(n, A.AssignStmt):
            stack.append(n.target)
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.ExprStmt) and n.expr is not None:
            stack.append(n.expr)
        elif isinstance(n, A.ReturnStmt) and n.value is not None:
            stack.append(n.value)
        elif isinstance(n, A.CallExpr):
            if n.callee is not None:
                stack.append(n.callee)
            stack.extend(n.args)
        elif isinstance(n, A.ListExpr):
            stack.extend(n.items)
        elif isinstance(n, A.MapExpr):
            for e in n.entries:
                stack.append(e.value)
    return False


def collect_called_names(prog: A.Program) -> set[str]:
    """Collect identifier names referenced anywhere in the AST (for tree-shaken preludes)."""
    names: set[str] = set()
    stack: list[Any] = list(prog.body)
    while stack:
        n = stack.pop()
        if isinstance(n, A.Ident):
            names.add(n.name)
        elif isinstance(n, A.Program):
            stack.extend(n.body)
        elif isinstance(n, A.LetStmt):
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.AssignStmt):
            stack.append(n.target)
            if n.value is not None:
                stack.append(n.value)
        elif isinstance(n, A.ExprStmt) and n.expr is not None:
            stack.append(n.expr)
        elif isinstance(n, (A.FnDecl, A.FnExpr)):
            for p in n.params:
                if p.default is not None:
                    stack.append(p.default)
            stack.extend(n.body)
        elif isinstance(n, A.ReturnStmt) and n.value is not None:
            stack.append(n.value)
        elif isinstance(n, A.ThrowStmt) and n.value is not None:
            stack.append(n.value)
        elif isinstance(n, A.IfStmt):
            for br in n.branches:
                stack.append(br.cond)
                stack.extend(br.body)
            stack.extend(n.else_body)
        elif isinstance(n, A.ForStmt):
            stack.append(n.iterable)
            stack.extend(n.body)
        elif isinstance(n, A.WhileStmt):
            stack.append(n.cond)
            stack.extend(n.body)
        elif isinstance(n, A.TryStmt):
            stack.extend(n.body)
            stack.extend(n.catch_body)
        elif isinstance(n, A.MatchExpr):
            stack.append(n.subject)
            for c in n.cases:
                if c.pattern is not None:
                    stack.append(c.pattern)
                stack.extend(c.body)
        elif isinstance(n, A.CallExpr):
            if n.callee is not None:
                stack.append(n.callee)
            stack.extend(n.args)
        elif isinstance(n, A.BinaryExpr):
            stack.append(n.left)
            stack.append(n.right)
        elif isinstance(n, A.UnaryExpr):
            stack.append(n.operand)
        elif isinstance(n, A.RangeExpr):
            stack.append(n.start)
            stack.append(n.end)
        elif isinstance(n, A.IndexExpr):
            stack.append(n.obj)
            stack.append(n.index)
        elif isinstance(n, A.MemberExpr):
            stack.append(n.obj)
        elif isinstance(n, A.ListExpr):
            stack.extend(n.items)
        elif isinstance(n, A.MapExpr):
            for e in n.entries:
                stack.append(e.value)
        elif isinstance(n, A.InterpString):
            for is_expr, payload in n.parts:
                if is_expr:
                    stack.append(payload)
    return names


def bundle_program(prog: A.Program, file: str = "<stdin>") -> A.Program:
    """Recursively inline `use` imports into a self-contained AST with cycle detection."""
    if not has_use_stmt(prog):
        return prog

    loading: set[str] = set()
    counter = 0

    def _expand_block(stmts: list[A.Node], cur_file: str) -> list[A.Node]:
        nonlocal counter
        out: list[A.Node] = []
        for s in stmts:
            if isinstance(s, A.UseStmt):
                resolved = resolve_module_path(s.path, cur_file)
                if not resolved.is_file():
                    raise ChisaError(
                        f"Module not found: {s.path!r}.",
                        code="E3008",
                        file=cur_file,
                        line=s.line,
                        col=s.col,
                    )
                key = str(resolved)
                if key in loading:
                    raise ChisaError(
                        f"Circular import detected: {s.path!r}.",
                        code="E3009",
                        file=cur_file,
                        line=s.line,
                        col=s.col,
                    )
                loading.add(key)
                try:
                    mod_src = resolved.read_text(encoding="utf-8")
                    mod_prog = parse_source(mod_src, key)
                    mod_body = _expand_block(mod_prog.body, key)
                finally:
                    loading.discard(key)

                if s.alias:
                    counter += 1
                    helper_name = f"__ch_mod_{counter}"
                    exports = collect_exports(mod_body)
                    entries = [
                        A.MapEntry(line=s.line, col=s.col, key=nm, value=A.Ident(line=s.line, col=s.col, name=nm))
                        for nm in exports
                    ]
                    mod_body.append(A.ReturnStmt(line=s.line, col=s.col, value=A.MapExpr(line=s.line, col=s.col, entries=entries)))
                    out.append(A.FnDecl(line=s.line, col=s.col, name=helper_name, params=[], return_type=None, body=mod_body))
                    out.append(
                        A.LetStmt(
                            line=s.line,
                            col=s.col,
                            name=s.alias,
                            value=A.CallExpr(line=s.line, col=s.col, callee=A.Ident(line=s.line, col=s.col, name=helper_name), args=[]),
                            is_const=True,
                        )
                    )
                else:
                    # Wildcard import: wrap private `_` bindings inside a module scope and unpack exports.
                    counter += 1
                    helper_name = f"__ch_mod_{counter}"
                    mod_var = f"__ch_m_{counter}"
                    exports = collect_exports(mod_body)
                    entries = [
                        A.MapEntry(line=s.line, col=s.col, key=nm, value=A.Ident(line=s.line, col=s.col, name=nm))
                        for nm in exports
                    ]
                    mod_body.append(A.ReturnStmt(line=s.line, col=s.col, value=A.MapExpr(line=s.line, col=s.col, entries=entries)))
                    out.append(A.FnDecl(line=s.line, col=s.col, name=helper_name, params=[], return_type=None, body=mod_body))
                    out.append(
                        A.LetStmt(
                            line=s.line,
                            col=s.col,
                            name=mod_var,
                            value=A.CallExpr(line=s.line, col=s.col, callee=A.Ident(line=s.line, col=s.col, name=helper_name), args=[]),
                            is_const=True,
                        )
                    )
                    for nm in exports:
                        out.append(
                            A.LetStmt(
                                line=s.line,
                                col=s.col,
                                name=nm,
                                value=A.MemberExpr(line=s.line, col=s.col, obj=A.Ident(line=s.line, col=s.col, name=mod_var), name=nm),
                                is_const=False,
                            )
                        )
            else:
                out.append(s)
        return out

    if file not in ("<stdin>", "<eval>", "<repl>"):
        rp = Path(file).resolve()
        if rp.is_file():
            loading.add(str(rp))
    try:
        expanded = _expand_block(prog.body, file)
    finally:
        loading.clear()
    return A.Program(line=prog.line, col=prog.col, body=expanded)
