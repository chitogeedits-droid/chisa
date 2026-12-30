"""Module resolution (local + chisa_modules packages) and cycle-safe AST bundling."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import ast_nodes as A
from .errors import ChisaError
from .parser import parse_source


def _find_project_root(start_dir: Path) -> Path | None:
    cur = start_dir.resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / "chisa.toml").is_file() or (candidate / "chisa.json").is_file() or (candidate / "chisa_modules").is_dir():
            return candidate
    return None


def resolve_module_path(raw_path: str, current_file: str) -> Path:
    base = Path(current_file).resolve().parent if current_file not in ("<stdin>", "<eval>", "<repl>") else Path.cwd()
    # Package import: bare name (no ./, ../, or absolute path) resolves via chisa_modules/<pkg>.
    is_bare_pkg = (
        not raw_path.startswith("./")
        and not raw_path.startswith("../")
        and not raw_path.startswith("/")
        and not raw_path.startswith("\\")
        and not Path(raw_path).is_absolute()
    )
    if is_bare_pkg:
        parts = raw_path.split("/", 1)
        pkg_name = parts[0]
        subpath = parts[1] if len(parts) > 1 else ""
        root = _find_project_root(base) or Path.cwd()
        pkg_dir = root / "chisa_modules" / pkg_name
        if pkg_dir.is_dir():
            if subpath:
                cand = pkg_dir / subpath
            else:
                entry = "main.chisa"
                meta_file = pkg_dir / "chisa.json"
                if meta_file.is_file():
                    try:
                        entry = str(json.loads(meta_file.read_text(encoding="utf-8")).get("entry", entry))
                    except Exception:
                        pass
                cand = pkg_dir / entry
            if cand.suffix == "":
                for ext in (".chisa", ".csa"):
                    if cand.with_suffix(ext).is_file():
                        cand = cand.with_suffix(ext)
                        break
            return cand.resolve()

    cand = Path(raw_path)
    if not cand.is_absolute():
        cand = base / raw_path
    if cand.suffix == "":
        for ext in (".chisa", ".csa"):
            if cand.with_suffix(ext).is_file():
                cand = cand.with_suffix(ext)
                break
    return cand.resolve()


def _iter_children(node: Any):
    """Yield every child AST node in full generality (prevents partial-walk bugs)."""
    if isinstance(node, A.Program):
        yield from node.body
    elif isinstance(node, A.LetStmt):
        if node.value is not None:
            yield node.value
    elif isinstance(node, A.AssignStmt):
        if node.target is not None:
            yield node.target
        if node.value is not None:
            yield node.value
    elif isinstance(node, A.ExprStmt):
        if node.expr is not None:
            yield node.expr
    elif isinstance(node, (A.FnDecl, A.FnExpr)):
        for p in node.params:
            if p.default is not None:
                yield p.default
        yield from node.body
    elif isinstance(node, A.ReturnStmt):
        if node.value is not None:
            yield node.value
    elif isinstance(node, A.ThrowStmt):
        if node.value is not None:
            yield node.value
    elif isinstance(node, A.IfStmt):
        for br in node.branches:
            if br.cond is not None:
                yield br.cond
            yield from br.body
        yield from node.else_body
    elif isinstance(node, A.ForStmt):
        if node.iterable is not None:
            yield node.iterable
        yield from node.body
    elif isinstance(node, A.WhileStmt):
        if node.cond is not None:
            yield node.cond
        yield from node.body
    elif isinstance(node, A.TryStmt):
        yield from node.body
        yield from node.catch_body
    elif isinstance(node, A.MatchExpr):
        if node.subject is not None:
            yield node.subject
        for c in node.cases:
            if c.pattern is not None:
                yield c.pattern
            yield from c.body
    elif isinstance(node, A.CallExpr):
        if node.callee is not None:
            yield node.callee
        yield from node.args
    elif isinstance(node, A.BinaryExpr):
        if node.left is not None:
            yield node.left
        if node.right is not None:
            yield node.right
    elif isinstance(node, A.UnaryExpr):
        if node.operand is not None:
            yield node.operand
    elif isinstance(node, A.RangeExpr):
        if node.start is not None:
            yield node.start
        if node.end is not None:
            yield node.end
    elif isinstance(node, A.IndexExpr):
        if node.obj is not None:
            yield node.obj
        if node.index is not None:
            yield node.index
    elif isinstance(node, A.MemberExpr):
        if node.obj is not None:
            yield node.obj
    elif isinstance(node, A.ListExpr):
        yield from node.items
    elif isinstance(node, A.MapExpr):
        for e in node.entries:
            if e.value is not None:
                yield e.value
    elif isinstance(node, A.StructDecl):
        for f in node.fields:
            if f.default is not None:
                yield f.default
        yield from node.methods
    elif isinstance(node, A.InterpString):
        for is_expr, payload in node.parts:
            if is_expr and payload is not None:
                yield payload


def collect_exports(stmts: list[A.Node]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for s in stmts:
        if isinstance(s, (A.LetStmt, A.FnDecl, A.StructDecl)):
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
        stack.extend(_iter_children(cur))
    return False


def has_nested_fn(stmts: list[A.Node]) -> bool:
    """Return True if any nested function or lambda exists anywhere inside stmts."""
    stack: list[Any] = list(stmts)
    while stack:
        n = stack.pop()
        if isinstance(n, (A.FnDecl, A.FnExpr)):
            return True
        stack.extend(_iter_children(n))
    return False


def has_loop_exit(stmts: list[A.Node]) -> bool:
    """Return True if break/continue/return appears directly inside a loop body (not in inner fn)."""
    stack: list[Any] = list(stmts)
    while stack:
        n = stack.pop()
        if isinstance(n, (A.BreakStmt, A.ContinueStmt, A.ReturnStmt)):
            return True
        if isinstance(n, (A.FnDecl, A.FnExpr)):
            continue
        if isinstance(n, (A.ForStmt, A.WhileStmt)):
            # Only return escapes the outer function through an inner loop.
            inner = list(n.body)
            while inner:
                m = inner.pop()
                if isinstance(m, A.ReturnStmt):
                    return True
                if not isinstance(m, (A.FnDecl, A.FnExpr)):
                    inner.extend(_iter_children(m))
            continue
        stack.extend(_iter_children(n))
    return False


def has_strict_contracts(prog: A.Program) -> bool:
    """Return True if any const declaration or type annotation appears anywhere in the AST."""
    stack: list[Any] = list(prog.body)
    while stack:
        n = stack.pop()
        if isinstance(n, A.LetStmt) and (n.is_const or n.type_ann):
            return True
        if isinstance(n, (A.FnDecl, A.FnExpr)) and (n.return_type or any(p.type_ann for p in n.params)):
            return True
        if isinstance(n, A.StructDecl) and any(f.type_ann for f in n.fields):
            return True
        stack.extend(_iter_children(n))
    return False


def collect_called_names(prog: A.Program) -> set[str]:
    """Collect identifier names referenced anywhere in the AST (for tree-shaken preludes)."""
    names: set[str] = set()
    stack: list[Any] = list(prog.body)
    while stack:
        n = stack.pop()
        if isinstance(n, A.Ident):
            names.add(n.name)
        stack.extend(_iter_children(n))
    return names


def bundle_program(prog: A.Program, file: str = "<stdin>") -> A.Program:
    """Recursively inline `use` imports (including nested blocks) with cycle detection."""
    if not has_use_stmt(prog):
        return prog

    loading: set[str] = set()
    counter = 0

    def _expand_stmt(s: A.Node, cur_file: str) -> list[A.Node]:
        nonlocal counter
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

            counter += 1
            helper_name = f"__ch_mod_{counter}"
            exports = collect_exports(mod_body)
            entries = [
                A.MapEntry(line=s.line, col=s.col, key=nm, value=A.Ident(line=s.line, col=s.col, name=nm))
                for nm in exports
            ]
            mod_body.append(A.ReturnStmt(line=s.line, col=s.col, value=A.MapExpr(line=s.line, col=s.col, entries=entries)))
            fn_decl = A.FnDecl(line=s.line, col=s.col, name=helper_name, params=[], return_type=None, body=mod_body)
            call_expr = A.CallExpr(line=s.line, col=s.col, callee=A.Ident(line=s.line, col=s.col, name=helper_name), args=[])
            if s.alias:
                return [fn_decl, A.LetStmt(line=s.line, col=s.col, name=s.alias, value=call_expr, is_const=True)]
            mod_var = f"__ch_m_{counter}"
            res: list[A.Node] = [fn_decl, A.LetStmt(line=s.line, col=s.col, name=mod_var, value=call_expr, is_const=True)]
            for nm in exports:
                res.append(
                    A.LetStmt(
                        line=s.line,
                        col=s.col,
                        name=nm,
                        value=A.MemberExpr(line=s.line, col=s.col, obj=A.Ident(line=s.line, col=s.col, name=mod_var), name=nm),
                        is_const=False,
                    )
                )
            return res

        # Recurse into nested compound statements so `use` inside if/fn/for/try also bundles cleanly.
        if isinstance(s, A.IfStmt):
            branches = [A.IfBranch(line=b.line, col=b.col, cond=b.cond, body=_expand_block(b.body, cur_file)) for b in s.branches]
            return [A.IfStmt(line=s.line, col=s.col, branches=branches, else_body=_expand_block(s.else_body, cur_file))]
        if isinstance(s, A.FnDecl):
            return [A.FnDecl(line=s.line, col=s.col, name=s.name, params=s.params, return_type=s.return_type, body=_expand_block(s.body, cur_file))]
        if isinstance(s, A.ForStmt):
            return [A.ForStmt(line=s.line, col=s.col, var=s.var, iterable=s.iterable, body=_expand_block(s.body, cur_file))]
        if isinstance(s, A.WhileStmt):
            return [A.WhileStmt(line=s.line, col=s.col, cond=s.cond, body=_expand_block(s.body, cur_file))]
        if isinstance(s, A.TryStmt):
            return [A.TryStmt(line=s.line, col=s.col, body=_expand_block(s.body, cur_file), catch_name=s.catch_name, catch_body=_expand_block(s.catch_body, cur_file))]
        return [s]

    def _expand_block(stmts: list[A.Node], cur_file: str) -> list[A.Node]:
        out: list[A.Node] = []
        for s in stmts:
            out.extend(_expand_stmt(s, cur_file))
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
