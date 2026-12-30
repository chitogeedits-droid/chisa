"""Command-line interface for Chisa."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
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
from . import pkg as chisa_pkg
from .security import SecurityPolicy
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
    print(f"Chisa {VERSION} REPL (type ':help' for commands, 'exit' or Ctrl+D to quit)")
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
        if not buf and line.strip() == ":help":
            print("Commands: :help  :clear  :ast <code>  :check <code>  :py <code>  :js <code>  exit")
            continue
        if not buf and line.strip() == ":clear":
            interp = Interpreter()
            print("State cleared.")
            continue
        if not buf and line.startswith(":ast "):
            print(json.dumps(node_to_dict(parse_source(line[5:], "<repl>")), indent=2))
            continue
        if not buf and line.startswith(":check "):
            diags = check_source(line[7:], "<repl>")
            print("ok" if not diags else "\n".join(d.format_human(line[7:]) for d in diags))
            continue
        if not buf and line.startswith(":py "):
            print(transpile_python(line[4:], "<repl>"))
            continue
        if not buf and line.startswith(":js "):
            print(transpile_js(line[4:], "<repl>"))
            continue
        buf.append(line)
        src = "\n".join(buf)
        try:
            prog = parse_source(src, "<repl>")
        except ChisaError as exc:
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


def _handle_pkg(ns: argparse.Namespace) -> int:
    proj = Path(ns.dir).resolve()
    action = ns.pkg_cmd
    if action == "init":
        mf = chisa_pkg.init_project(proj, name=ns.name, version=ns.pkg_version)
        print(f"initialized: {mf}")
        return 0
    if action == "add":
        data = chisa_pkg.load_manifest(proj)
        data.setdefault("dependencies", {})[ns.package] = ns.constraint
        chisa_pkg.save_manifest(proj, data)
        print(f"added {ns.package} ({ns.constraint}) to chisa.json")
        if ns.install:
            lock = chisa_pkg.install_packages(proj, registry=ns.registry)
            print(f"installed {len(lock['packages'])} package(s)")
        return 0
    if action == "remove":
        data = chisa_pkg.load_manifest(proj)
        removed = data.get("dependencies", {}).pop(ns.package, None)
        chisa_pkg.save_manifest(proj, data)
        dest = proj / "chisa_modules" / ns.package
        if dest.exists():
            shutil.rmtree(dest)
        print(f"removed {ns.package}" if removed is not None else f"{ns.package} was not in dependencies")
        return 0
    if action == "install":
        lock = chisa_pkg.install_packages(proj, registry=ns.registry, frozen=ns.frozen)
        print(f"installed {len(lock['packages'])} package(s); wrote chisa.lock")
        return 0
    if action == "update":
        lock = chisa_pkg.install_packages(proj, registry=ns.registry, frozen=False)
        print(f"updated {len(lock['packages'])} package(s); refreshed chisa.lock")
        return 0
    if action == "publish":
        if ns.registry.startswith("http://") or ns.registry.startswith("https://"):
            import os
            tok = ns.auth_token or os.environ.get("CHISA_REGISTRY_TOKEN", "")
            res = chisa_pkg.publish_remote(proj, ns.registry, tok, signing_key=ns.signing_key or "")
        else:
            res = chisa_pkg.publish_to_registry(proj, Path(ns.registry).resolve())
        print(json.dumps(res, indent=2))
        return 0
    if action == "serve":
        from .registry_server import serve_registry
        return serve_registry(Path(ns.registry).resolve(), host=ns.host, port=ns.port, auth_token=ns.auth_token)
    if action == "keygen":
        if ns.alg == "ed25519":
            try:
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # type: ignore[import-not-found]
                from cryptography.hazmat.primitives import serialization  # type: ignore[import-not-found]
            except Exception as exc:
                raise ValueError("Ed25519 keygen requires 'cryptography'. Use --alg hmac-sha256 or pip install cryptography.") from exc
            priv = Ed25519PrivateKey.generate()
            priv_hex = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()).hex()
            pub_hex = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
            print(json.dumps({"alg": "ed25519", "private_key": priv_hex, "public_key": pub_hex}, indent=2))
        else:
            print(json.dumps({"alg": "hmac-sha256", "key": chisa_pkg.generate_hmac_key()}, indent=2))
        return 0
    if action == "sign":
        sig = chisa_pkg.sign_integrity(ns.integrity, ns.key, alg=ns.alg)
        print(json.dumps(sig, indent=2))
        return 0
    if action == "verify-sig":
        ok = chisa_pkg.verify_signature(ns.integrity, {"alg": ns.alg, "sig": ns.sig}, ns.key)
        print(json.dumps({"valid": ok}))
        return 0 if ok else 1
    if action in ("audit", "verify"):
        rep = chisa_pkg.audit_project(proj, registry=ns.registry)
        print(json.dumps(rep, indent=2))
        return 0 if rep["ok"] else 1
    return 1


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        return _run_repl()

    parser = argparse.ArgumentParser(
        prog="chisa",
        description="Chisa programming language: unambiguous for humans and AI, portable across runtimes.",
    )
    parser.add_argument("--version", action="version", version=f"chisa {VERSION}")
    sub = parser.add_subparsers(dest="cmd")

    def _add_security_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--safe", action="store_true", help="Sandbox mode (blocks I/O, net, process, imports + resource caps).")
        p.add_argument("--max-steps", type=int, default=0, help="Override execution step limit.")
        p.add_argument("--max-collection-len", type=int, default=0, help="Override max list/map/range length.")
        p.add_argument("--timeout", type=float, default=0.0, help="Wall-clock execution timeout in seconds.")
        p.add_argument("--allow-path", action="append", default=None, help="Allow filesystem access only inside this directory (repeatable).")
        p.add_argument("--no-net", action="store_true", help="Disable HTTP network calls.")
        p.add_argument("--allow-process", action="store_true", help="Allow run_cmd() list-argv subprocess execution.")
        p.add_argument("--json-errors", action="store_true", help="Emit errors as JSON.")

    p_run = sub.add_parser("run", help="Run a .chisa script.")
    p_run.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_run.add_argument("script_args", nargs=argparse.REMAINDER, help="Arguments passed to args().")
    p_run.add_argument("--engine", choices=["fast", "interp"], default="fast", help="Execution engine (default: fast compiled).")
    _add_security_flags(p_run)

    p_eval = sub.add_parser("eval", help="Evaluate an inline Chisa snippet.")
    p_eval.add_argument("code", help="Chisa source code.")
    p_eval.add_argument("--engine", choices=["fast", "interp"], default="fast", help="Execution engine.")
    _add_security_flags(p_eval)

    p_build = sub.add_parser("build", help="Transpile (and bundle `use` imports) to standalone Python or JavaScript.")
    p_build.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_build.add_argument("--target", choices=["python", "js"], default="python", help="Target language.")
    p_build.add_argument("--async-js", action="store_true", help="Emit async/await native fetch() HTTP support for JS target.")
    p_build.add_argument("-o", "--output", default="", help="Output file path (defaults to stdout).")

    for cname, chelp in (("check", "Parse and statically type-check a Chisa file."), ("lint", "Alias for check --strict.")):
        p_chk = sub.add_parser(cname, help=chelp)
        p_chk.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
        p_chk.add_argument("--json", action="store_true", help="Output diagnostics list as JSON.")
        p_chk.add_argument("--strict", action="store_true", default=(cname == "lint"), help="Treat warnings as errors.")

    p_fmt = sub.add_parser("fmt", help="Format a Chisa file into canonical style.")
    p_fmt.add_argument("file", help="Path to .chisa file (or '-' for stdin).")
    p_fmt.add_argument("-w", "--write", action="store_true", help="Write formatted output back in place.")
    p_fmt.add_argument("--check", action="store_true", help="Exit 1 if file is not already canonically formatted.")

    p_ast = sub.add_parser("ast", help="Print the parsed AST as JSON.")
    p_ast.add_argument("file", help="Path to .chisa file (or '-' for stdin).")

    p_spec = sub.add_parser("spec", help="Print the machine-readable Chisa spec for AI agents.")
    p_spec.add_argument("--json", action="store_true", help="Output JSON (default).")

    p_pkg = sub.add_parser("pkg", help="Package manager (SemVer, SHA-256 lockfiles, local/HTTPS registry).")
    pkg_sub = p_pkg.add_subparsers(dest="pkg_cmd", required=True)
    for sc in ("init", "add", "remove", "install", "update", "publish", "audit", "verify", "serve", "keygen", "sign", "verify-sig"):
        sp = pkg_sub.add_parser(sc)
        sp.add_argument("--dir", default=".", help="Project directory (default: .).")
        if sc == "init":
            sp.add_argument("--name", default=None)
            sp.add_argument("--pkg-version", default="0.1.0")
        elif sc == "add":
            sp.add_argument("package")
            sp.add_argument("constraint", nargs="?", default="*")
            sp.add_argument("--registry", default=None)
            sp.add_argument("--install", action="store_true")
        elif sc == "remove":
            sp.add_argument("package")
        elif sc in ("install", "update", "audit", "verify"):
            sp.add_argument("--registry", default=None)
            if sc == "install":
                sp.add_argument("--frozen", action="store_true")
        elif sc == "publish":
            sp.add_argument("--registry", required=True, help="Local registry directory or HTTP(S) registry URL.")
            sp.add_argument("--auth-token", default=None)
            sp.add_argument("--signing-key", default="")
        elif sc == "serve":
            sp.add_argument("--registry", default="./registry", help="Registry directory to serve.")
            sp.add_argument("--host", default="127.0.0.1")
            sp.add_argument("--port", type=int, default=8765)
            sp.add_argument("--auth-token", default=None)
        elif sc == "keygen":
            sp.add_argument("--alg", choices=["hmac-sha256", "ed25519"], default="hmac-sha256")
        elif sc == "sign":
            sp.add_argument("integrity")
            sp.add_argument("--key", required=True)
            sp.add_argument("--alg", choices=["hmac-sha256", "ed25519"], default="hmac-sha256")
        elif sc == "verify-sig":
            sp.add_argument("integrity")
            sp.add_argument("--sig", required=True)
            sp.add_argument("--key", required=True)
            sp.add_argument("--alg", choices=["hmac-sha256", "ed25519"], default="hmac-sha256")

    sub.add_parser("repl", help="Start interactive REPL.")
    sub.add_parser("lsp", help="Start stdio JSON-RPC 2.0 Language Server (LSP).")

    known_cmds = {"run", "eval", "build", "check", "lint", "fmt", "ast", "spec", "pkg", "repl", "lsp", "-h", "--help", "--version"}
    if args_list[0] not in known_cmds and not args_list[0].startswith("-"):
        args_list = ["run", *args_list]

    ns = parser.parse_args(args_list)
    if ns.cmd == "repl" or ns.cmd is None:
        return _run_repl()
    if ns.cmd == "lsp":
        from .lsp import run_stdio_lsp
        return run_stdio_lsp()

    try:
        if ns.cmd == "pkg":
            return _handle_pkg(ns)

        if ns.cmd == "spec":
            print(json.dumps(get_spec(), indent=2))
            return 0

        if ns.cmd in ("eval", "run"):
            allowed = tuple(Path(p) for p in ns.allow_path) if ns.allow_path else None
            if ns.safe:
                pol = SecurityPolicy.for_sandbox(
                    max_steps=ns.max_steps or 100_000,
                    max_call_depth=128,
                    max_collection_len=ns.max_collection_len or 50_000,
                    timeout_sec=ns.timeout or 5.0,
                )
            else:
                pol = SecurityPolicy(
                    sandbox=False,
                    max_steps=ns.max_steps,
                    max_call_depth=256,
                    max_collection_len=ns.max_collection_len,
                    timeout_sec=ns.timeout,
                    allowed_paths=allowed,
                    allow_net=not ns.no_net,
                    allow_process=bool(ns.allow_process),
                )

            if ns.cmd == "eval":
                val = chisa_run(ns.code, file="<eval>", policy=pol, engine=ns.engine)
                if val is not None:
                    print(chisa_format(val))
                return 0

            src, fname = _read_source(ns.file)
            s_args = list(ns.script_args or [])
            if s_args and s_args[0] == "--":
                s_args = s_args[1:]
            chisa_run(src, file=fname, cli_args=s_args, policy=pol, engine=ns.engine)
            return 0

        src, fname = _read_source(ns.file)

        if ns.cmd == "build":
            out = transpile_python(src, fname) if ns.target == "python" else transpile_js(src, fname, async_mode=ns.async_js)
            if ns.output:
                op = Path(ns.output)
                op.parent.mkdir(parents=True, exist_ok=True)
                op.write_text(out, encoding="utf-8")
            else:
                sys.stdout.write(out)
            return 0

        if ns.cmd in ("check", "lint"):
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

    except (FileNotFoundError, ValueError) as exc:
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
