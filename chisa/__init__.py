"""Public Python embedding API for Chisa (fast compiled execution + sandboxed AST engine)."""

from __future__ import annotations

import difflib
import re as _re
import traceback
from typing import Any, Callable

from .ast_nodes import node_to_dict
from .bundler import bundle_program, has_strict_contracts, has_use_stmt
from .checker import check_source
from .codegen_js import transpile_js
from .codegen_py import PythonCodegen, transpile_python
from .errors import ChisaError, ChisaLexError, ChisaParseError, ChisaRuntimeError, Diagnostic
from .formatter import format_source
from .interpreter import Interpreter
from .ml import Tensor, ml_backend
from .parser import parse_source
from .spec import VERSION, get_spec
from .stdlib import build_builtins, chisa_format, chisa_is_truthy

__all__ = [
    "VERSION",
    "ChisaError",
    "ChisaLexError",
    "ChisaParseError",
    "ChisaRuntimeError",
    "Diagnostic",
    "Interpreter",
    "Tensor",
    "bundle_program",
    "check",
    "compile_js",
    "compile_python",
    "eval_code",
    "format_code",
    "get_spec",
    "ml_backend",
    "parse_ast",
    "run",
    "chisa_format",
]


def _extract_chisa_line(tb: Any, file: str, line_map: dict[int, int]) -> int:
    """Resolve the Chisa source line from a Python traceback using the generated line map."""
    py_line = 1
    for frame in traceback.extract_tb(tb):
        if frame.filename == file and frame.lineno:
            py_line = frame.lineno
    return line_map.get(py_line, 1)


def _run_compiled(
    source: str,
    *,
    prog: Any | None = None,
    file: str,
    env: dict[str, Any] | None,
    functions: dict[str, Callable[..., Any]] | None,
    write_fn: Callable[[str], None] | None,
    cli_args: list[str] | None,
) -> Any:
    prog = prog if prog is not None else parse_source(source, file)
    gen = PythonCodegen(file)
    body_lines: list[str] = ["def __ch_main__():"]
    line_map: dict[int, int] = {}
    if not prog.body:
        body_lines.append("    return None")
    else:
        for i, s in enumerate(prog.body):
            s_line = getattr(s, "line", 1)
            lines = gen._stmt(s, 1)
            start_py = len(body_lines) + 1
            if i == len(prog.body) - 1 and s.__class__.__name__ == "ExprStmt":
                pre = lines[:-1]
                body_lines.extend(pre)
                body_lines.append("    return " + lines[-1].strip())
            else:
                body_lines.extend(lines)
            for py_ln in range(start_py, len(body_lines) + 1):
                line_map[py_ln] = s_line
        body_lines.append("    return None")
    py_src = "\n".join(body_lines) + "\n__ch_result__ = __ch_main__()\n"

    ns: dict[str, Any] = {
        "_str": str,
        "_int": int,
        "_float": float,
        "_bool": bool,
        "_list": list,
        "_dict": dict,
        "_range": range,
        "__c_truthy": chisa_is_truthy,
        "__c_fmt": chisa_format,
        "__c_add": lambda a, b: (chisa_format(a) + chisa_format(b)) if (type(a) is str or type(b) is str) else (a + b),
        "__c_div": lambda a, b: (_raise_div0() if b == 0 else (int(a / b) if type(a / b) is float and (a / b).is_integer() else a / b)),
        "__c_in": lambda a, b: (str(a) in b or a in b) if type(b) is dict else (a in b),
        "__c_get": lambda o, k: o.get(str(k), o.get(k)) if type(o) is dict else o[int(k)],
        "__c_set": _c_set,
    }
    builtins = build_builtins(
        write_fn=write_fn,
        call_fn=lambda fn, args: fn(*args),
        cli_args=cli_args,
    )
    ns.update(builtins)
    if env:
        ns.update(env)
    if functions:
        ns.update(functions)

    code_obj = compile(py_src, file, "exec")
    try:
        exec(code_obj, ns, ns)
    except ChisaError:
        raise
    except ZeroDivisionError as exc:
        ln = _extract_chisa_line(exc.__traceback__, file, line_map)
        raise ChisaRuntimeError("Division by zero.", code="E3006", file=file, line=ln, source=source) from exc
    except NameError as exc:
        ln = _extract_chisa_line(exc.__traceback__, file, line_map)
        m = _re.search(r"name '([^']+)'", str(exc))
        bad = m.group(1) if m else ""
        cands = sorted(k for k in ns if not k.startswith("__"))
        if bad:
            code_names = _re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=", py_src)
            cands = sorted(set(cands) | set(code_names))
        matches = difflib.get_close_matches(bad, cands, n=1, cutoff=0.72) if bad else []
        sug = matches[0] if matches else ""
        hint = f"Did you mean '{sug}'?" if sug else (f"Declare with: let {bad} = ..." if bad else "")
        raise ChisaRuntimeError(f"Undefined variable '{bad}'." if bad else str(exc), code="E3002", file=file, line=ln, hint=hint, suggestion=sug, source=source) from exc
    except Exception as exc:
        ln = _extract_chisa_line(exc.__traceback__, file, line_map)
        raise ChisaRuntimeError(str(exc), code="E3001", file=file, line=ln, source=source) from exc
    return ns.get("__ch_result__")


def _raise_div0() -> Any:
    raise ZeroDivisionError("Division by zero.")


def _c_set(o: Any, k: Any, v: Any) -> Any:
    if type(o) is dict:
        o[str(k)] = v
    else:
        o[int(k)] = v
    return v


def run(
    source: str,
    *,
    file: str = "<stdin>",
    env: dict[str, Any] | None = None,
    functions: dict[str, Callable[..., Any]] | None = None,
    write_fn: Callable[[str], None] | None = None,
    cli_args: list[str] | None = None,
    max_steps: int = 0,
    max_call_depth: int = 256,
    max_collection_len: int = 0,
    sandbox: bool = False,
    engine: str = "fast",
) -> Any:
    """Execute Chisa via fast native CPython compilation (default) or sandboxed AST interpreter."""
    need_interp = (
        engine == "interp"
        or sandbox
        or max_steps > 0
        or max_collection_len > 0
        or max_call_depth != 256
    )
    if not need_interp:
        prog_chk = parse_source(source, file)
        if has_strict_contracts(prog_chk) or has_use_stmt(prog_chk):
            need_interp = True
        else:
            return _run_compiled(
                source,
                prog=prog_chk,
                file=file,
                env=env,
                functions=functions,
                write_fn=write_fn,
                cli_args=cli_args,
            )
    interp = Interpreter(
        write_fn=write_fn,
        cli_args=cli_args,
        max_steps=max_steps,
        max_call_depth=max_call_depth,
        max_collection_len=max_collection_len,
        sandbox=sandbox,
    )
    for k, v in (env or {}).items():
        interp.set_var(k, v)
    for k, fn in (functions or {}).items():
        interp.define_fn(k, fn)
    return interp.run(source, file=file)


def eval_code(source: str, **kwargs: Any) -> Any:
    return run(source, **kwargs)


def compile_python(source: str, file: str = "<stdin>") -> str:
    return transpile_python(source, file=file)


def compile_js(source: str, file: str = "<stdin>") -> str:
    return transpile_js(source, file=file)


def check(source: str, file: str = "<stdin>") -> list[Diagnostic]:
    return check_source(source, file=file)


def format_code(source: str, file: str = "<stdin>") -> str:
    return format_source(source, file=file)


def parse_ast(source: str, file: str = "<stdin>") -> dict[str, Any]:
    return node_to_dict(parse_source(source, file=file))
