"""Tree-walking interpreter for Chisa with lexical closures and host embedding."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from . import ast_nodes as A
from .errors import ChisaRuntimeError, ChisaThrownValue
from .parser import parse_source
from .stdlib import build_builtins, chisa_format, chisa_is_truthy, matches_type_ann


class _BreakSignal(Exception):
    pass


class _ContinueSignal(Exception):
    pass


class _ReturnSignal(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value


class Environment:
    """Lexically scoped variable environment with const tracking."""

    def __init__(self, parent: Environment | None = None) -> None:
        self.parent = parent
        self.values: dict[str, Any] = {}
        self.consts: set[str] = set()

    def define(self, name: str, value: Any, *, is_const: bool = False) -> None:
        self.values[name] = value
        if is_const:
            self.consts.add(name)
        else:
            self.consts.discard(name)

    def get(self, name: str) -> tuple[bool, Any]:
        if name in self.values:
            return True, self.values[name]
        if self.parent is not None:
            return self.parent.get(name)
        return False, None

    def assign(self, name: str, value: Any) -> str:
        """Assign to an existing binding. Returns 'ok', 'const', or 'missing'."""
        if name in self.values:
            if name in self.consts:
                return "const"
            self.values[name] = value
            return "ok"
        if self.parent is not None:
            return self.parent.assign(name, value)
        return "missing"


class ChisaFunction:
    _is_chisa_fn = True

    def __init__(
        self,
        name: str,
        params: list[A.Param],
        body: list[A.Node],
        closure: Environment,
        return_type: str | None = None,
        file: str = "<stdin>",
    ) -> None:
        self.name = name or "<anon>"
        self.params = params
        self.body = body
        self.closure = closure
        self.return_type = return_type
        self.file = file

    def __repr__(self) -> str:
        return f"<fn {self.name}>"


class Interpreter:
    """Executes Chisa ASTs directly with zero external dependencies."""

    def __init__(
        self,
        *,
        write_fn: Callable[[str], None] | None = None,
        cli_args: list[str] | None = None,
        max_steps: int = 0,
    ) -> None:
        self.globals = Environment()
        self.file = "<stdin>"
        self.source = ""
        self.call_stack: list[str] = []
        self._modules: dict[str, dict[str, Any]] = {}
        self._loading: set[str] = set()
        self._steps = 0
        self.max_steps = max_steps

        builtins = build_builtins(
            write_fn=write_fn,
            call_fn=self._call_value_simple,
            cli_args=cli_args,
        )
        for name, fn in builtins.items():
            self.globals.define(name, fn, is_const=True)

    def define_fn(self, name: str, fn: Callable[..., Any]) -> None:
        """Expose a host Python function directly to Chisa code."""
        self.globals.define(name, fn, is_const=True)

    def set_var(self, name: str, value: Any, *, is_const: bool = False) -> None:
        """Expose a host Python value directly to Chisa code."""
        self.globals.define(name, value, is_const=is_const)

    def get_var(self, name: str, default: Any = None) -> Any:
        ok, val = self.globals.get(name)
        return val if ok else default

    def _err(self, node: A.Node, msg: str, code: str = "E3001", hint: str = "") -> ChisaRuntimeError:
        return ChisaRuntimeError(
            msg,
            code=code,
            file=self.file,
            line=getattr(node, "line", 1),
            col=getattr(node, "col", 1),
            hint=hint,
            source=self.source,
            stack=list(reversed(self.call_stack)),
        )

    def _tick(self, node: A.Node) -> None:
        if self.max_steps > 0:
            self._steps += 1
            if self._steps > self.max_steps:
                raise self._err(node, f"Execution exceeded step limit ({self.max_steps}).", code="E3099")

    def run(self, source: str, file: str = "<stdin>") -> Any:
        self.source = source
        self.file = file
        prog = parse_source(source, file)
        last: Any = None
        try:
            for stmt in prog.body:
                last = self._exec_stmt(stmt, self.globals)
        except _ReturnSignal as sig:
            return sig.value
        except ChisaThrownValue as exc:
            raise ChisaRuntimeError(
                f"Uncaught error: {chisa_format(exc.value)}",
                code="E3010",
                file=exc.file,
                line=exc.line,
                col=exc.col,
                source=self.source,
                stack=list(reversed(self.call_stack)),
            ) from exc
        return last

    def eval_expr_source(self, source: str, file: str = "<eval>") -> Any:
        self.source = source
        self.file = file
        prog = parse_source(source, file)
        last: Any = None
        for stmt in prog.body:
            last = self._exec_stmt(stmt, self.globals)
        return last

    def _exec_block(self, stmts: list[A.Node], env: Environment) -> Any:
        last: Any = None
        for stmt in stmts:
            last = self._exec_stmt(stmt, env)
        return last

    def _check_type(self, node: A.Node, val: Any, ann: str | None, label: str) -> None:
        if ann and not matches_type_ann(val, ann):
            raise self._err(
                node,
                f"Type mismatch for {label}: expected '{ann}', got '{type(val).__name__}' ({chisa_format(val)}).",
                code="E3004",
            )

    def _exec_stmt(self, node: A.Node, env: Environment) -> Any:
        self._tick(node)
        if isinstance(node, A.LetStmt):
            val = self._eval_expr(node.value, env) if node.value is not None else None
            self._check_type(node, val, node.type_ann, f"'{node.name}'")
            env.define(node.name, val, is_const=node.is_const)
            return val

        if isinstance(node, A.AssignStmt):
            return self._exec_assign(node, env)

        if isinstance(node, A.ExprStmt):
            return self._eval_expr(node.expr, env) if node.expr is not None else None

        if isinstance(node, A.FnDecl):
            fn = ChisaFunction(node.name, node.params, node.body, env, node.return_type, self.file)
            env.define(node.name, fn, is_const=False)
            return fn

        if isinstance(node, A.ReturnStmt):
            val = self._eval_expr(node.value, env) if node.value is not None else None
            raise _ReturnSignal(val)

        if isinstance(node, A.IfStmt):
            for br in node.branches:
                if chisa_is_truthy(self._eval_expr(br.cond, env)):
                    return self._exec_block(br.body, Environment(env))
            if node.else_body:
                return self._exec_block(node.else_body, Environment(env))
            return None

        if isinstance(node, A.ForStmt):
            it_val = self._eval_expr(node.iterable, env)
            if not isinstance(it_val, (list, str, dict)):
                raise self._err(node, f"Cannot iterate over {type(it_val).__name__}.", code="E3005")
            last: Any = None
            seq = list(it_val.keys()) if isinstance(it_val, dict) else it_val
            for item in seq:
                self._tick(node)
                loop_env = Environment(env)
                loop_env.define(node.var, item)
                try:
                    last = self._exec_block(node.body, loop_env)
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return last

        if isinstance(node, A.WhileStmt):
            last = None
            while chisa_is_truthy(self._eval_expr(node.cond, env)):
                self._tick(node)
                try:
                    last = self._exec_block(node.body, Environment(env))
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return last

        if isinstance(node, A.BreakStmt):
            raise _BreakSignal()

        if isinstance(node, A.ContinueStmt):
            raise _ContinueSignal()

        if isinstance(node, A.TryStmt):
            try:
                return self._exec_block(node.body, Environment(env))
            except (ChisaThrownValue, ChisaRuntimeError) as exc:
                err_val: Any = exc.value if isinstance(exc, ChisaThrownValue) else str(exc)
                c_env = Environment(env)
                if node.catch_name:
                    c_env.define(node.catch_name, err_val)
                return self._exec_block(node.catch_body, c_env)

        if isinstance(node, A.ThrowStmt):
            val = self._eval_expr(node.value, env) if node.value is not None else "error"
            raise ChisaThrownValue(val, node.line, node.col, self.file)

        if isinstance(node, A.UseStmt):
            return self._exec_use(node, env)

        raise self._err(node, f"Unsupported statement node: {node.__class__.__name__}.")

    def _exec_assign(self, node: A.AssignStmt, env: Environment) -> Any:
        target = node.target
        rhs = self._eval_expr(node.value, env) if node.value is not None else None

        def apply_op(cur: Any) -> Any:
            if node.op == "=":
                return rhs
            if node.op == "+=":
                return cur + rhs
            if node.op == "-=":
                return cur - rhs
            if node.op == "*=":
                return cur * rhs
            if node.op == "/=":
                if rhs == 0:
                    raise self._err(node, "Division by zero.", code="E3006")
                return cur / rhs
            raise self._err(node, f"Unknown assignment operator {node.op!r}.")

        if isinstance(target, A.Ident):
            ok, cur = env.get(target.name)
            if not ok:
                raise self._err(
                    node,
                    f"Undefined variable '{target.name}'.",
                    code="E3002",
                    hint=f"Declare it first with: let {target.name} = ...",
                )
            new_val = apply_op(cur)
            res = env.assign(target.name, new_val)
            if res == "const":
                raise self._err(node, f"Cannot reassign constant '{target.name}'.", code="E3003")
            return new_val

        if isinstance(target, A.IndexExpr):
            obj = self._eval_expr(target.obj, env)
            idx = self._eval_expr(target.index, env)
            if isinstance(obj, dict):
                k = str(idx)
                cur = obj.get(k) if node.op != "=" else None
                obj[k] = apply_op(cur)
                return obj[k]
            if isinstance(obj, list):
                i = int(idx)
                obj[i] = apply_op(obj[i] if node.op != "=" else None)
                return obj[i]
            raise self._err(node, f"Cannot index-assign on {type(obj).__name__}.", code="E3005")

        if isinstance(target, A.MemberExpr):
            obj = self._eval_expr(target.obj, env)
            if not isinstance(obj, dict):
                raise self._err(node, f"Cannot assign property '{target.name}' on {type(obj).__name__}.", code="E3005")
            cur = obj.get(target.name) if node.op != "=" else None
            obj[target.name] = apply_op(cur)
            return obj[target.name]

        raise self._err(node, "Invalid assignment target.")

    def _exec_use(self, node: A.UseStmt, env: Environment) -> Any:
        raw_path = node.path
        base = Path(self.file).resolve().parent if self.file not in ("<stdin>", "<eval>") else Path.cwd()
        cand = Path(raw_path)
        if not cand.is_absolute():
            cand = (base / raw_path)
        if cand.suffix == "":
            for ext in (".chisa", ".csa"):
                if cand.with_suffix(ext).is_file():
                    cand = cand.with_suffix(ext)
                    break
        resolved = cand.resolve()
        if not resolved.is_file():
            raise self._err(node, f"Module not found: {raw_path!r}.", code="E3008")
        key = str(resolved)
        if key in self._loading:
            raise self._err(node, f"Circular import detected: {raw_path!r}.", code="E3009")

        if key in self._modules:
            exports = self._modules[key]
        else:
            self._loading.add(key)
            prev_file, prev_src = self.file, self.source
            mod_env = Environment(self.globals)
            try:
                src = resolved.read_text(encoding="utf-8")
                self.file, self.source = str(resolved), src
                prog = parse_source(src, str(resolved))
                for stmt in prog.body:
                    self._exec_stmt(stmt, mod_env)
            finally:
                self.file, self.source = prev_file, prev_src
                self._loading.discard(key)
            exports = dict(mod_env.values)
            self._modules[key] = exports

        if node.alias:
            env.define(node.alias, exports)
            return exports
        for k, v in exports.items():
            if not k.startswith("_"):
                env.define(k, v)
        return exports

    def _call_value_simple(self, fn: Any, args: list[Any]) -> Any:
        return self._call_value(fn, args, A.Node())

    def _call_value(self, fn: Any, args: list[Any], call_node: A.Node) -> Any:
        if isinstance(fn, ChisaFunction):
            if len(args) > len(fn.params):
                raise self._err(
                    call_node,
                    f"Function '{fn.name}' expects at most {len(fn.params)} arg(s), got {len(args)}.",
                    code="E3007",
                )
            f_env = Environment(fn.closure)
            for i, p in enumerate(fn.params):
                if i < len(args):
                    val = args[i]
                elif p.default is not None:
                    val = self._eval_expr(p.default, fn.closure)
                else:
                    raise self._err(
                        call_node,
                        f"Missing required argument '{p.name}' in call to '{fn.name}'.",
                        code="E3007",
                    )
                self._check_type(call_node, val, p.type_ann, f"parameter '{p.name}' of '{fn.name}'")
                f_env.define(p.name, val)

            frame = f"{fn.name} ({fn.file}:{call_node.line})"
            self.call_stack.append(frame)
            prev_file = self.file
            self.file = fn.file
            try:
                self._exec_block(fn.body, f_env)
                ret_val: Any = None
            except _ReturnSignal as sig:
                ret_val = sig.value
            finally:
                self.file = prev_file
                self.call_stack.pop()
            self._check_type(call_node, ret_val, fn.return_type, f"return value of '{fn.name}'")
            return ret_val

        if callable(fn):
            try:
                return fn(*args)
            except (ChisaRuntimeError, ChisaThrownValue, SystemExit):
                raise
            except Exception as exc:
                raise self._err(call_node, str(exc), code="E3001") from exc

        raise self._err(call_node, f"Value of type {type(fn).__name__} is not callable.", code="E3005")

    def _eval_expr(self, node: A.Node | None, env: Environment) -> Any:
        if node is None:
            return None
        self._tick(node)

        if isinstance(node, A.Literal):
            return node.value

        if isinstance(node, A.InterpString):
            chunks: list[str] = []
            for is_expr, payload in node.parts:
                if not is_expr:
                    chunks.append(str(payload))
                else:
                    chunks.append(chisa_format(self._eval_expr(payload, env)))
            return "".join(chunks)

        if isinstance(node, A.Ident):
            ok, val = env.get(node.name)
            if not ok:
                raise self._err(
                    node,
                    f"Undefined variable '{node.name}'.",
                    code="E3002",
                    hint=f"Check spelling or declare with: let {node.name} = ...",
                )
            return val

        if isinstance(node, A.ListExpr):
            return [self._eval_expr(x, env) for x in node.items]

        if isinstance(node, A.MapExpr):
            return {e.key: self._eval_expr(e.value, env) for e in node.entries}

        if isinstance(node, A.RangeExpr):
            s = int(self._eval_expr(node.start, env))
            e = int(self._eval_expr(node.end, env))
            return list(range(s, e + 1 if node.inclusive else e))

        if isinstance(node, A.UnaryExpr):
            val = self._eval_expr(node.operand, env)
            if node.op == "-":
                return -val
            if node.op == "+":
                return +val
            if node.op == "not":
                return not chisa_is_truthy(val)
            raise self._err(node, f"Unknown unary operator {node.op!r}.")

        if isinstance(node, A.BinaryExpr):
            if node.op == "and":
                left = self._eval_expr(node.left, env)
                return self._eval_expr(node.right, env) if chisa_is_truthy(left) else left
            if node.op == "or":
                left = self._eval_expr(node.left, env)
                return left if chisa_is_truthy(left) else self._eval_expr(node.right, env)
            left = self._eval_expr(node.left, env)
            right = self._eval_expr(node.right, env)
            if node.op == "+":
                if isinstance(left, str) or isinstance(right, str):
                    return chisa_format(left) + chisa_format(right)
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            if node.op == "/":
                if right == 0:
                    raise self._err(node, "Division by zero.", code="E3006")
                res = left / right
                return int(res) if isinstance(res, float) and res.is_integer() else res
            if node.op == "%":
                if right == 0:
                    raise self._err(node, "Modulo by zero.", code="E3006")
                return left % right
            if node.op == "**":
                return left ** right
            if node.op == "==":
                return left == right
            if node.op == "!=":
                return left != right
            if node.op == "<":
                return left < right
            if node.op == "<=":
                return left <= right
            if node.op == ">":
                return left > right
            if node.op == ">=":
                return left >= right
            if node.op == "in":
                if isinstance(right, dict):
                    return str(left) in right or left in right
                return left in right
            raise self._err(node, f"Unknown operator {node.op!r}.")

        if isinstance(node, A.CallExpr):
            callee = self._eval_expr(node.callee, env)
            args = [self._eval_expr(a, env) for a in node.args]
            return self._call_value(callee, args, node)

        if isinstance(node, A.IndexExpr):
            obj = self._eval_expr(node.obj, env)
            idx = self._eval_expr(node.index, env)
            if isinstance(obj, dict):
                return obj.get(str(idx), obj.get(idx))
            if isinstance(obj, (list, str)):
                try:
                    return obj[int(idx)]
                except IndexError as exc:
                    raise self._err(node, f"Index {idx} out of range (len={len(obj)}).", code="E3005") from exc
            raise self._err(node, f"Cannot index into {type(obj).__name__}.", code="E3005")

        if isinstance(node, A.MemberExpr):
            obj = self._eval_expr(node.obj, env)
            if isinstance(obj, dict):
                return obj.get(node.name)
            raise self._err(node, f"Cannot access property '.{node.name}' on {type(obj).__name__}.", code="E3005")

        if isinstance(node, A.FnExpr):
            return ChisaFunction("<anon>", node.params, node.body, env, node.return_type, self.file)

        if isinstance(node, A.MatchExpr):
            subj = self._eval_expr(node.subject, env)
            for c in node.cases:
                if c.pattern is None or subj == self._eval_expr(c.pattern, env):
                    if c.is_expr:
                        return self._eval_expr(c.body[0], Environment(env))
                    return self._exec_block(c.body, Environment(env))
            return None

        raise self._err(node, f"Unsupported expression node: {node.__class__.__name__}.")
