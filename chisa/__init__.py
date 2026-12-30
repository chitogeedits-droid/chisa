"""Public Python embedding API for Chisa."""

from __future__ import annotations

from typing import Any, Callable

from .ast_nodes import node_to_dict
from .checker import check_source
from .codegen_js import transpile_js
from .codegen_py import transpile_python
from .errors import ChisaError, ChisaLexError, ChisaParseError, ChisaRuntimeError, Diagnostic
from .formatter import format_source
from .interpreter import Interpreter
from .parser import parse_source
from .spec import VERSION, get_spec
from .stdlib import chisa_format

__all__ = [
    "VERSION",
    "ChisaError",
    "ChisaLexError",
    "ChisaParseError",
    "ChisaRuntimeError",
    "Diagnostic",
    "Interpreter",
    "check",
    "compile_js",
    "compile_python",
    "eval_code",
    "format_code",
    "get_spec",
    "parse_ast",
    "run",
    "chisa_format",
]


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
) -> Any:
    """Execute Chisa source directly inside any Python application."""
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
    """Alias for run() suited to single expressions or small snippets."""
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
