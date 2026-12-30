"""Tree-walking interpreter for Chisa with lexical closures and host embedding."""

from __future__ import annotations

import difflib
from pathlib import Path
import time
from typing import Any, Callable

from . import ast_nodes as A
from .bundler import has_nested_fn as _has_nested_fn, resolve_module_path
from .errors import ChisaRuntimeError, ChisaThrownValue
from .parser import parse_source
from .security import SecurityPolicy, deadline_from_policy, resolve_checked_path
from .stdlib import SANDBOX_BLOCKED, build_builtins, chisa_format, chisa_is_truthy, matches_type_ann


class _BreakSignal(Exception):
    __slots__ = ()


class _ContinueSignal(Exception):
    __slots__ = ()


class _ReturnSignal(Exception):
    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value


class Environment:
    """Lexically scoped variable environment with lazy const tracking and __slots__."""

    __slots__ = ("parent", "values", "consts")

    def __init__(self, parent: Environment | None = None) -> None:
        self.parent = parent
        self.values: dict[str, Any] = {}
        self.consts: set[str] | None = None

    def define(self, name: str, value: Any, *, is_const: bool = False) -> None:
        self.values[name] = value
        if is_const:
            if self.consts is None:
                self.consts = {name}
            else:
                self.consts.add(name)
        elif self.consts is not None:
            self.consts.discard(name)

    def get(self, name: str) -> tuple[bool, Any]:
        cur: Environment | None = self
        while cur is not None:
            if name in cur.values:
                return True, cur.values[name]
            cur = cur.parent
        return False, None

    def all_names(self) -> list[str]:
        seen: set[str] = set()
        cur: Environment | None = self
        while cur is not None:
            seen.update(cur.values.keys())
            cur = cur.parent
        return sorted(seen)

    def assign(self, name: str, value: Any) -> str:
        """Assign to an existing binding. Returns 'ok', 'const', or 'missing'."""
        cur: Environment | None = self
        while cur is not None:
            if name in cur.values:
                if cur.consts is not None and name in cur.consts:
                    return "const"
                cur.values[name] = value
                return "ok"
            cur = cur.parent
        return "missing"


class ChisaFunction:
    __slots__ = ("name", "params", "body", "closure", "return_type", "file")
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
    """Executes Chisa ASTs directly with low memory overhead and safety limits."""

    __slots__ = (
        "globals",
        "file",
        "source",
        "call_stack",
        "_modules",
        "_loading",
        "_steps",
        "_deadline",
        "_handles",
        "policy",
        "max_steps",
        "max_call_depth",
        "max_collection_len",
        "sandbox",
    )

    def __init__(
        self,
        *,
        write_fn: Callable[[str], None] | None = None,
        cli_args: list[str] | None = None,
        max_steps: int = 0,
        max_call_depth: int = 256,
        max_collection_len: int = 0,
        sandbox: bool = False,
        policy: SecurityPolicy | None = None,
    ) -> None:
        self.globals = Environment()
        self.file = "<stdin>"
        self.source = ""
        self.call_stack: list[str] = []
        self._modules: dict[str, dict[str, Any]] = {}
        self._loading: set[str] = set()
        self._steps = 0
        self._handles: dict[str, Any] = {}
        if policy is not None:
            self.policy = policy
        else:
            self.policy = SecurityPolicy(
                sandbox=bool(sandbox),
                max_steps=max_steps,
                max_call_depth=max(1, max_call_depth),
                max_collection_len=max(0, max_collection_len),
            )
        self._deadline = 0.0
        self.max_steps = self.policy.max_steps
        self.max_call_depth = max(1, self.policy.max_call_depth)
        self.max_collection_len = max(0, self.policy.max_collection_len)
        self.sandbox = bool(self.policy.sandbox)

        builtins = build_builtins(
            write_fn=write_fn,
            call_fn=self._call_value_simple,
            cli_args=cli_args,
            policy=self.policy,
            base_dir_fn=lambda: Path(self.file).resolve().parent if self.file not in ("<stdin>", "<eval>", "<repl>") else Path.cwd(),
            file_fn=lambda: self.file,
            handles_out=self._handles,
        )
        for name, fn in builtins.items():
            if self.sandbox and name in SANDBOX_BLOCKED:
                self.globals.define(name, self._make_blocked_fn(name), is_const=True)
            else:
                self.globals.define(name, fn, is_const=True)

    def close(self) -> None:
        """Close any open SQLite connections or worker thread pools created during execution."""
        for conn in list(self._handles.get("dbs", {}).values()):
            try:
                conn.close()
            except Exception:
                pass
        if isinstance(self._handles.get("dbs"), dict):
            self._handles["dbs"].clear()
        pool = self._handles.get("pool")
        if pool is not None:
            pool.shutdown(wait=False)
            self._handles["pool"] = None

    def _make_blocked_fn(self, name: str) -> Callable[..., Any]:
        def _blocked(*_args: Any) -> Any:
            raise ChisaRuntimeError(
                f"'{name}()' is disabled in sandbox mode.",
                code="E3011",
                file=self.file,
                hint="Run without --safe / sandbox=True to allow host I/O.",
            )
        return _blocked

    def define_fn(self, name: str, fn: Callable[..., Any]) -> None:
        """Expose a host Python function directly to Chisa code."""
        self.globals.define(name, fn, is_const=True)

    def set_var(self, name: str, value: Any, *, is_const: bool = False) -> None:
        """Expose a host Python value directly to Chisa code."""
        self.globals.define(name, value, is_const=is_const)

    def get_var(self, name: str, default: Any = None) -> Any:
        ok, val = self.globals.get(name)
        return val if ok else default

    def _err(self, node: A.Node, msg: str, code: str = "E3001", hint: str = "", suggestion: str = "") -> ChisaRuntimeError:
        return ChisaRuntimeError(
            msg,
            code=code,
            file=self.file,
            line=getattr(node, "line", 1),
            col=getattr(node, "col", 1),
            hint=hint,
            suggestion=suggestion,
            source=self.source,
            stack=list(reversed(self.call_stack)),
        )

    def _tick(self, node: A.Node) -> None:
        if self.max_steps > 0:
            self._steps += 1
            if self._steps > self.max_steps:
                raise self._err(node, f"Execution exceeded step limit ({self.max_steps}).", code="E3099")
        if self._deadline > 0.0 and time.monotonic() > self._deadline:
            raise self._err(node, f"Execution timed out ({self.policy.timeout_sec}s).", code="E3096")

    def _check_len(self, node: A.Node, size: int, label: str = "collection") -> None:
        if self.max_collection_len > 0 and size > self.max_collection_len:
            raise self._err(
                node,
                f"{label} size {size} exceeds max_collection_len ({self.max_collection_len}).",
                code="E3098",
            )

    def run(self, source: str, file: str = "<stdin>") -> Any:
        self.source = source
        self.file = file
        self._deadline = deadline_from_policy(self.policy)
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
        finally:
            self._deadline = 0.0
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
            # O(1) memory path for `for i in a..b` (never allocates a list!).
            if isinstance(node.iterable, A.RangeExpr):
                rs = int(self._eval_expr(node.iterable.start, env))
                re_val = int(self._eval_expr(node.iterable.end, env))
                seq: Any = range(rs, re_val + (1 if node.iterable.inclusive else 0))
            else:
                it_val = self._eval_expr(node.iterable, env)
                if not isinstance(it_val, (list, str, dict, range)):
                    raise self._err(node, f"Cannot iterate over {type(it_val).__name__}.", code="E3005")
                seq = list(it_val.keys()) if isinstance(it_val, dict) else it_val
            last: Any = None
            reuse_scope = not _has_nested_fn(node.body)
            loop_env = Environment(env) if reuse_scope else None
            for item in seq:
                self._tick(node)
                cur_env = loop_env if loop_env is not None else Environment(env)
                if reuse_scope:
                    cur_env.values.clear()
                    cur_env.consts = None
                cur_env.values[node.var] = item
                try:
                    last = self._exec_block(node.body, cur_env)
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return last

        if isinstance(node, A.WhileStmt):
            last = None
            reuse_scope = not _has_nested_fn(node.body)
            body_env = Environment(env) if reuse_scope else None
            while chisa_is_truthy(self._eval_expr(node.cond, env)):
                self._tick(node)
                cur_env = body_env if body_env is not None else Environment(env)
                if reuse_scope:
                    cur_env.values.clear()
                    cur_env.consts = None
                try:
                    last = self._exec_block(node.body, cur_env)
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

        if isinstance(node, A.StructDecl):
            def _ctor(*args: Any, _node: A.StructDecl = node, _env: Environment = env) -> dict[str, Any]:
                if len(args) > len(_node.fields):
                    raise self._err(_node, f"Struct '{_node.name}' expects at most {len(_node.fields)} argument(s), got {len(args)}.", code="E3007")
                inst: dict[str, Any] = {"__type": _node.name}
                for i, f in enumerate(_node.fields):
                    if i < len(args):
                        val = args[i]
                    elif f.default is not None:
                        val = self._eval_expr(f.default, _env)
                    else:
                        raise self._err(_node, f"Missing required field '{f.name}' for struct '{_node.name}'.", code="E3007")
                    self._check_type(f, val, f.type_ann, f"field '{_node.name}.{f.name}'")
                    inst[f.name] = val
                for m in _node.methods:
                    m_params = m.params[1:] if (m.params and m.params[0].name == "self") else m.params
                    m_env = Environment(_env)
                    m_env.define("self", inst)
                    inst[m.name] = ChisaFunction(f"{_node.name}.{m.name}", m_params, m.body, m_env, m.return_type, self.file)
                return inst

            env.define(node.name, _ctor, is_const=True)
            return _ctor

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
        if self.sandbox:
            raise self._err(
                node,
                f"Module import '{node.path}' is disabled in sandbox mode.",
                code="E3011",
                hint="Disable --safe / sandbox=True or bundle modules ahead of time.",
            )
        raw_path = node.path
        cand = resolve_module_path(raw_path, self.file)
        resolved = resolve_checked_path(str(cand), self.policy, file=self.file)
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
            if len(self.call_stack) >= self.max_call_depth:
                raise self._err(
                    call_node,
                    f"Call depth exceeded max_call_depth ({self.max_call_depth}) in '{fn.name}'.",
                    code="E3097",
                    hint="Check for missing base case in recursive calls.",
                )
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
                matches = difflib.get_close_matches(node.name, env.all_names(), n=1, cutoff=0.72)
                sug = matches[0] if matches else ""
                hint = f"Did you mean '{sug}'?" if sug else f"Check spelling or declare with: let {node.name} = ..."
                raise self._err(node, f"Undefined variable '{node.name}'.", code="E3002", hint=hint, suggestion=sug)
            return val

        if isinstance(node, A.ListExpr):
            self._check_len(node, len(node.items), "list")
            return [self._eval_expr(x, env) for x in node.items]

        if isinstance(node, A.MapExpr):
            self._check_len(node, len(node.entries), "map")
            return {e.key: self._eval_expr(e.value, env) for e in node.entries}

        if isinstance(node, A.RangeExpr):
            s = int(self._eval_expr(node.start, env))
            e = int(self._eval_expr(node.end, env))
            span = max(0, (e + (1 if node.inclusive else 0)) - s)
            self._check_len(node, span, "range")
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
