"""Command-line interface for Chisa."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import run as chisa_run
from .ast_nodes import node_to_dict
from .checker import check_source
from .codegen_js import transpile_js
from .codegen_py import transpile_python
from .errors import ChisaError
from .formatter import format_source
from .interpreter import Interpreter
from .parser import parse_source
from .spec import VERSION, get_spec
from .stdlib import chisa_format


def _read_source(path: str) -> tuple[str, str]:
    if path == "-":
        return sys.stdin.read(), "<stdin>"
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    return p.read_text(encoding="utf-8"), str(p)


def _run_repl() -> int:
    print(f"Chisa {VERSION} REPL (type 'exit' or Ctrl+D to quit)")
    interp = Interpreter()
    buf: list[str] = []
    while True:
        prompt = "... " if buf else "chisa> "
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not buf and line.strip() in ("exit", "quit"):
            return 0
        buf.append(line)
        src = "\n".join(buf)
        try:
            prog = parse_source(src, "<repl>")
        except ChisaError as exc:
            # Keep reading lines when a block or string is still open.
            if any(k in str(exc) for k in ("Expected 'end'", "Unterminated", "Expected 'catch'")):
                continue
            print(exc.format_human(), file=sys.stderr)
            buf.clear()
            continue
        buf.clear()
        try:
            val = interp.run(src, file="<repl>")
            if val is not None and prog.body and prog.body[-1].__class__.__name__ == "ExprStmt":
                print(chisa_format(val))
        except ChisaError as exc:
            print(exc.format_human(), file=sys.stderr)
        except SystemExit:
            return 0


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        return _run_repl()

    parser = argparse.ArgumentParser(
        prog="chisa",
        description="Chisa programming language: simple for humans and AI, runs anywhere.",
    )
    parser.add_argument("--version", action="version", version=f"chisa {VERSION}")
    sub = parser.add_subparsers(dest="cmd")

    p_run = sub.add_parser("run", help="Run a .chisa script with the direct interpreter.")
    p_run.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_run.add_argument("script_args", nargs=argparse.REMAINDER, help="Arguments passed to args().")
    p_run.add_argument("--engine", choices=["fast", "interp"], default="fast", help="Execution engine (default: native compiled fast mode).")
    p_run.add_argument("--safe", action="store_true", help="Sandbox mode with step/depth/collection caps (ideal for AI-generated code).")
    p_run.add_argument("--max-steps", type=int, default=0, help="Override execution step limit.")
    p_run.add_argument("--max-collection-len", type=int, default=0, help="Override max list/map/range length.")
    p_run.add_argument("--json-errors", action="store_true", help="Emit errors as JSON.")

    p_eval = sub.add_parser("eval", help="Evaluate an inline Chisa snippet.")
    p_eval.add_argument("code", help="Chisa source code.")
    p_eval.add_argument("--engine", choices=["fast", "interp"], default="fast", help="Execution engine (default: native compiled fast mode).")
    p_eval.add_argument("--safe", action="store_true", help="Sandbox mode with step/depth/collection caps.")
    p_eval.add_argument("--json-errors", action="store_true", help="Emit errors as JSON.")

    p_build = sub.add_parser("build", help="Transpile Chisa to standalone Python or JavaScript.")
    p_build.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_build.add_argument("--target", choices=["python", "js"], default="python", help="Target language.")
    p_build.add_argument("-o", "--output", default="", help="Output file path (defaults to stdout).")

    p_chk = sub.add_parser("check", help="Parse and statically check a Chisa file.")
    p_chk.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_chk.add_argument("--json", action="store_true", help="Output diagnostics list as JSON.")
    p_chk.add_argument("--strict", action="store_true", help="Treat warnings as failures (exit code 1).")

    p_fmt = sub.add_parser("fmt", help="Format a Chisa file into canonical style.")
    p_fmt.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_fmt.add_argument("-w", "--write", action="store_true", help="Write formatted output back in place.")
    p_fmt.add_argument("--check", action="store_true", help="Exit 1 if file is not already canonically formatted.")

    p_ast = sub.add_parser("ast", help="Print the parsed AST as JSON.")
    p_ast.add_argument("file", help="Path to .chisa file (or '-' for stdin).")

    p_spec = sub.add_parser("spec", help="Print the compact machine-readable Chisa spec for AI agents.")
    p_spec.add_argument("--json", action="store_true", help="Output JSON (default).")

    sub.add_parser("repl", help="Start interactive REPL.")
    sub.add_parser("lsp", help="Start stdio JSON-RPC 2.0 Language Server (LSP) for editors.")

    # Shorthand: `chisa file.chisa [args...]` runs the file directly.
    known_cmds = {"run", "eval", "build", "check", "fmt", "ast", "spec", "repl", "lsp", "-h", "--help", "--version"}
    if args_list[0] not in known_cmds and not args_list[0].startswith("-"):
        args_list = ["run", *args_list]

    ns = parser.parse_args(args_list)
    if ns.cmd == "repl" or ns.cmd is None:
        return _run_repl()
    if ns.cmd == "lsp":
        from .lsp import run_stdio_lsp
        return run_stdio_lsp()

    try:
        if ns.cmd == "spec":
            print(json.dumps(get_spec(), indent=2))
            return 0

        if ns.cmd == "eval":
            val = chisa_run(
                ns.code,
                file="<eval>",
                max_steps=100_000 if ns.safe else 0,
                max_call_depth=128 if ns.safe else 256,
                max_collection_len=50_000 if ns.safe else 0,
                sandbox=ns.safe,
                engine=ns.engine,
            )
            if val is not None:
                print(chisa_format(val))
            return 0

        src, fname = _read_source(ns.file)

        if ns.cmd == "run":
            s_args = list(ns.script_args or [])
            if s_args and s_args[0] == "--":
                s_args = s_args[1:]
            chisa_run(
                src,
                file=fname,
                cli_args=s_args,
                max_steps=ns.max_steps or (100_000 if ns.safe else 0),
                max_call_depth=128 if ns.safe else 256,
                max_collection_len=ns.max_collection_len or (50_000 if ns.safe else 0),
                sandbox=ns.safe,
                engine=ns.engine,
            )
            return 0

        if ns.cmd == "build":
            out = transpile_python(src, fname) if ns.target == "python" else transpile_js(src, fname)
            if ns.output:
                op = Path(ns.output)
                op.parent.mkdir(parents=True, exist_ok=True)
                op.write_text(out, encoding="utf-8")
            else:
                sys.stdout.write(out)
            return 0

        if ns.cmd == "check":
            diags = check_source(src, fname)
            if ns.json:
                print(json.dumps([d.to_dict() for d in diags], indent=2))
            else:
                for d in diags:
                    print(d.format_human(src), file=sys.stderr)
                if not diags:
                    print(f"ok: {fname}")
            fail_sevs = ("error", "warning") if ns.strict else ("error",)
            return 1 if any(d.severity in fail_sevs for d in diags) else 0

        if ns.cmd == "fmt":
            formatted = format_source(src, fname)
            if ns.check:
                if formatted != src.replace("\r\n", "\n"):
                    print(f"unformatted: {fname}", file=sys.stderr)
                    return 1
                return 0
            if ns.write and ns.file != "-":
                Path(ns.file).write_text(formatted, encoding="utf-8")
            else:
                sys.stdout.write(formatted)
            return 0

        if ns.cmd == "ast":
            ast_obj = node_to_dict(parse_source(src, fname))
            print(json.dumps(ast_obj, indent=2))
            return 0

    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ChisaError as exc:
        if getattr(ns, "json_errors", False):
            print(json.dumps(exc.to_dict(), indent=2), file=sys.stderr)
        else:
            print(exc.format_human(), file=sys.stderr)
        return 1
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1

    return 0
