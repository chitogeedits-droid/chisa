"""Production-readiness tests for Chisa v0.6.0-alpha.1.

Covers: compiler regression, gradual types (optional/union/generic), extended stdlib,
package manager + lockfiles + tampering + traversal + script rejection, security policy
(sandbox `use` escape fix, allowed_paths, timeout, process/net gates), LSP features
(definition, documentSymbol, rename), fuzzing, and property-based checks.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa
from chisa import ChisaError, ChisaRuntimeError, SecurityPolicy
from chisa import pkg as chisa_pkg
from chisa.lsp import ChisaLspServer
from chisa.types import is_valid_type, normalize_type, types_compatible

HAS_NODE = shutil.which("node") is not None


class ChisaCompilerRegressionTest(unittest.TestCase):
    def test_for_loop_with_closure_and_break_works(self):
        src = """
let fns = []
for i in 0..5
  if i == 3
    break
  end
  push(fns, fn() => i)
end
say(len(fns))
"""
        out_fast, out_interp = [], []
        chisa.run(src, write_fn=out_fast.append, engine="fast")
        chisa.run(src, write_fn=out_interp.append, engine="interp")
        self.assertEqual("".join(out_fast), "3\n")
        self.assertEqual("".join(out_interp), "3\n")
        py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(src)], capture_output=True, text=True, timeout=15)
        self.assertEqual(py_r.returncode, 0, py_r.stderr)
        self.assertEqual(py_r.stdout, "3\n")

    def test_nested_contracts_inside_binary_and_interp_are_enforced(self):
        with self.assertRaises(ChisaRuntimeError) as cm:
            chisa.run('let x = 1 + (fn(a: int) => a)("bad")\n')
        self.assertEqual(cm.exception.diag.code, "E3004")

        with self.assertRaises(ChisaRuntimeError) as cm2:
            chisa.run('''say("{(fn(a: int) => a)('bad')}")\n''')
        self.assertEqual(cm2.exception.diag.code, "E3004")

    def test_nested_use_bundling_inside_if_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            (tp / "helper.chisa").write_text("fn twice(x) => x * 2\n", encoding="utf-8")
            main_p = tp / "main.chisa"
            main_p.write_text('if true\n  use "./helper" as h\n  say(h.twice(21))\nend\n', encoding="utf-8")
            py_code = chisa.compile_python(main_p.read_text(encoding="utf-8"), file=str(main_p))
            py_r = subprocess.run([sys.executable, "-c", py_code], capture_output=True, text=True, timeout=15)
            self.assertEqual(py_r.returncode, 0, py_r.stderr)
            self.assertEqual(py_r.stdout, "42\n")

    def test_standalone_python_formats_tensors_identically(self):
        src = "say(tensor([[1, 2], [3, 4]]))\n"
        interp_out: list[str] = []
        chisa.run(src, write_fn=interp_out.append, engine="interp")
        py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(src)], capture_output=True, text=True, timeout=15)
        self.assertEqual(py_r.returncode, 0, py_r.stderr)
        self.assertEqual(py_r.stdout, "".join(interp_out))

    def test_formatter_preserves_nested_match_indentation(self):
        src = "fn f(x)\n  return match x\n    case 1 => \"a\"\n    case _ => \"b\"\n  end\nend\n"
        once = chisa.format_code(src)
        twice = chisa.format_code(once)
        self.assertEqual(once, twice)
        self.assertIn("    case 1 => \"a\"", once)

    def test_pipeline_fusion_respects_shadowed_builtins(self):
        cases = [
            (
                "fn sum(xs) => 999\nsay(0..10 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 3) |> sum())\n",
                "999\n",
            ),
            (
                "fn map(xs, f) => [999]\nsay(0..10 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 3) |> sum())\n",
                "999\n",
            ),
            (
                "fn filter(xs, f) => [7]\nsay(0..10 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 3) |> sum())\n",
                "21\n",
            ),
            (
                "fn run_local(sum)\n  return 0..6 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 2) |> sum()\nend\nsay(run_local(fn(xs) => 555))\n",
                "555\n",
            ),
        ]
        for src, expected in cases:
            with self.subTest(src=src.splitlines()[0]):
                out_i, out_f = [], []
                chisa.run(src, write_fn=out_i.append, engine="interp")
                chisa.run(src, write_fn=out_f.append, engine="fast")
                self.assertEqual("".join(out_i), expected)
                self.assertEqual("".join(out_f), expected)
                py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(src)], capture_output=True, text=True, timeout=15)
                self.assertEqual(py_r.returncode, 0, py_r.stderr)
                self.assertEqual(py_r.stdout, expected)
                if HAS_NODE:
                    js_r = subprocess.run(["node", "-"], input=chisa.compile_js(src), capture_output=True, text=True, timeout=15)
                    self.assertEqual(js_r.returncode, 0, js_r.stderr)
                    self.assertEqual(js_r.stdout, expected)

        # Host-injected custom `sum` via functions={...} must also bypass fusion!
        host_src = "return 0..6 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 2) |> sum()\n"
        self.assertEqual(chisa.run(host_src, functions={"sum": lambda xs: 777}, engine="fast"), 777)
        self.assertEqual(chisa.run(host_src, functions={"sum": lambda xs: 777}, engine="interp"), 777)
        # Unshadowed call in the SAME process must still return exact sum (12)
        self.assertEqual(chisa.run(host_src, engine="fast"), 12)


class ChisaTypeSystemTest(unittest.TestCase):
    def test_optional_union_and_generic_parsing_and_compatibility(self):
        self.assertTrue(is_valid_type("int?"))
        self.assertTrue(is_valid_type("int | str"))
        self.assertTrue(is_valid_type("list[int]"))
        self.assertTrue(is_valid_type("map[str, list[num]]"))
        self.assertFalse(is_valid_type("list[int, str]"))
        self.assertFalse(is_valid_type("bogus_type"))
        self.assertEqual(normalize_type("int?"), "int?")
        self.assertTrue(types_compatible("int", "int | str"))
        self.assertTrue(types_compatible("null", "str?"))
        self.assertFalse(types_compatible("bool", "int | str"))
        self.assertTrue(types_compatible("list[int]", "list[num]"))
        self.assertFalse(types_compatible("list[str]", "list[int]"))

    def test_static_and_runtime_optional_union_generic_checks(self):
        ok_src = """
let maybe_name: str? = null
let id: int | str = "u-1"
let scores: list[num] = [1, 2.5, 3]
let lookup: map[str, int] = { a: 1, b: 2 }
fn pick(x: int | str) -> str?
  return "{x}"
end
say(pick(id), len(scores), lookup.a, maybe_name)
"""
        self.assertEqual(chisa.check(ok_src), [])
        out: list[str] = []
        chisa.run(ok_src, write_fn=out.append)
        self.assertEqual("".join(out), "u-1 3 1 null\n")

        bad_src = 'let scores: list[int] = [1, "oops"]\n'
        self.assertIn("E4008", {d.code for d in chisa.check(bad_src)})
        with self.assertRaises(ChisaRuntimeError) as cm:
            chisa.run(bad_src)
        self.assertEqual(cm.exception.diag.code, "E3004")


class ChisaStdlibExtTest(unittest.TestCase):
    def test_fs_path_datetime_sqlite_and_threads(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = str(Path(tmp)).replace("\\", "/")
            src = f"""
let d = path_join("{tp}", "sub")
make_dir(d)
let f = path_join(d, "note.txt")
write_file(f, "hello")
say(is_dir(d), is_file(f), path_base(f), path_ext(f), len(list_dir(d)))
remove_file(d)
say(exists(f))

let ts = parse_iso("2025-01-01T00:00:00Z")
say(iso_time(ts), time_ms() > 0)

let db = db_open(":memory:")
db_exec(db, "CREATE TABLE t (k TEXT, v INT)")
db_exec(db, "INSERT INTO t VALUES (?, ?)", ["alpha", 42])
let rows = db_query(db, "SELECT k, v FROM t WHERE k = ?", ["alpha"])
db_close(db)
say(rows[0].k, rows[0].v)

let t1 = spawn(fn(x) => x * 2, [21])
let t2 = spawn(fn(x) => x + 1, [9])
say(await_all([t1, t2]))
"""
            expected = "true true note.txt .txt 1\nfalse\n2025-01-01T00:00:00Z true\nalpha 42\n[42, 10]\n"
            out_f, out_i = [], []
            chisa.run(src, write_fn=out_f.append, engine="fast")
            chisa.run(src, write_fn=out_i.append, engine="interp")
            self.assertEqual("".join(out_f), expected)
            self.assertEqual("".join(out_i), expected)
            py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(src)], capture_output=True, text=True, timeout=20)
            self.assertEqual(py_r.returncode, 0, py_r.stderr)
            self.assertEqual(py_r.stdout, expected)

    def test_js_path_and_time_helpers(self):
        if not HAS_NODE:
            self.skipTest("Node not installed")
        src = 'say(path_join("a", "b.chisa"), path_base("a/b.chisa"), path_ext("a/b.chisa"), iso_time(parse_iso("2025-01-01T00:00:00Z")))\n'
        js_r = subprocess.run(["node", "-"], input=chisa.compile_js(src), capture_output=True, text=True, timeout=15)
        self.assertEqual(js_r.returncode, 0, js_r.stderr)
        self.assertEqual(js_r.stdout, "a/b.chisa b.chisa .chisa 2025-01-01T00:00:00Z\n")


class ChisaSecurityTest(unittest.TestCase):
    def test_use_import_blocked_in_sandbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            secret = Path(tmp) / "secret.chisa"
            secret.write_text('say("leaked")\n', encoding="utf-8")
            with self.assertRaises(ChisaRuntimeError) as cm:
                chisa.run(f'use "{secret.as_posix()}"\n', sandbox=True)
            self.assertEqual(cm.exception.diag.code, "E3011")

    def test_allowed_paths_blocks_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "jail"
            root.mkdir()
            outside = Path(tmp) / "outside.txt"
            outside.write_text("nope", encoding="utf-8")
            pol = SecurityPolicy(allowed_paths=(root,))
            with self.assertRaises(ChisaRuntimeError) as cm:
                chisa.run(f'read_file("{outside.as_posix()}")\n', policy=pol)
            self.assertEqual(cm.exception.diag.code, "E3012")
            inside = root / "ok.txt"
            inside.write_text("safe", encoding="utf-8")
            res = chisa.run(f'return read_file("{inside.as_posix()}")\n', policy=pol)
            self.assertEqual(res, "safe")

    def test_timeout_net_and_process_gates(self):
        with self.assertRaises(ChisaRuntimeError) as cm_to:
            chisa.run("while true\n  let x = 1\nend\n", timeout_sec=0.15)
        self.assertEqual(cm_to.exception.diag.code, "E3096")

        with self.assertRaises(ChisaRuntimeError) as cm_net:
            chisa.run('http_get("https://example.com")', allow_net=False)
        self.assertEqual(cm_net.exception.diag.code, "E3011")

        with self.assertRaises(ChisaRuntimeError) as cm_proc:
            chisa.run('run_cmd(["python", "--version"])')
        self.assertEqual(cm_proc.exception.diag.code, "E3011")

        out = chisa.run(f'return run_cmd(["{Path(sys.executable).as_posix()}", "-c", "print(123)"])\n', allow_process=True)
        self.assertEqual(out["code"], 0)
        self.assertEqual(out["stdout"].strip(), "123")


class ChisaPackageManagerTest(unittest.TestCase):
    def test_publish_resolve_install_lock_use_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            reg = tp / "registry"
            lib = tp / "mathlib"
            lib.mkdir()
            chisa_pkg.save_manifest(lib, {
                "name": "mathlib",
                "version": "1.2.0",
                "description": "Test math package",
                "license": "MIT",
                "entry": "main.chisa",
                "dependencies": {},
            })
            (lib / "main.chisa").write_text("fn quad(x) => x * 4\n", encoding="utf-8")
            pub = chisa_pkg.publish_to_registry(lib, reg)
            self.assertTrue(pub["integrity"].startswith("sha256-"))

            app = tp / "myapp"
            chisa_pkg.init_project(app, name="myapp")
            mf = chisa_pkg.load_manifest(app)
            mf["dependencies"] = {"mathlib": "^1.0.0"}
            mf["trusted_sources"] = [str(reg)]
            chisa_pkg.save_manifest(app, mf)

            lock = chisa_pkg.install_packages(app, registry=str(reg))
            self.assertIn("mathlib", lock["packages"])
            (app / "main.chisa").write_text('use "mathlib" as ml\nsay(ml.quad(5))\n', encoding="utf-8")

            # Runs directly AND bundles into standalone Python via bare package import!
            out: list[str] = []
            chisa.run((app / "main.chisa").read_text(encoding="utf-8"), file=str(app / "main.chisa"), write_fn=out.append)
            self.assertEqual("".join(out), "20\n")
            py_r = subprocess.run([sys.executable, "-c", chisa.compile_python((app / "main.chisa").read_text(encoding="utf-8"), file=str(app / "main.chisa"))], capture_output=True, text=True, timeout=15)
            self.assertEqual(py_r.returncode, 0, py_r.stderr)
            self.assertEqual(py_r.stdout, "20\n")

            # Clean audit passes; tampered lockfile archive fails SHA-256 verification.
            self.assertTrue(chisa_pkg.audit_project(app, registry=str(reg))["ok"])
            Path(pub["archive"]).write_bytes(b"corrupted")
            with self.assertRaises(ValueError):
                chisa_pkg.install_packages(app, registry=str(reg), frozen=True)

            # Forbidden install scripts rejected.
            bad_errs = chisa_pkg.validate_manifest({
                "name": "evil",
                "version": "1.0.0",
                "scripts": {"postinstall": "rm -rf /"},
            })
            self.assertTrue(any("postinstall" in e for e in bad_errs))

            # Tar path traversal rejected.
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tf:
                ti = tarfile.TarInfo(name="../escape.txt")
                ti.size = 4
                tf.addfile(ti, io.BytesIO(b"nope"))
            with self.assertRaises(ValueError):
                chisa_pkg._safe_extract_tar(buf.getvalue(), tp / "extract")

    def test_semver_conflict_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            reg = tp / "reg"
            for name, ver, deps in (
                ("core", "1.0.0", {}),
                ("core", "2.0.0", {}),
                ("pkga", "1.0.0", {"core": "^1.0.0"}),
                ("pkgb", "1.0.0", {"core": "^2.0.0"}),
            ):
                d = tp / f"{name}_{ver}"
                d.mkdir()
                chisa_pkg.save_manifest(d, {"name": name, "version": ver, "entry": "main.chisa", "dependencies": deps})
                (d / "main.chisa").write_text("let ok = true\n", encoding="utf-8")
                chisa_pkg.publish_to_registry(d, reg)
            with self.assertRaises(ValueError) as cm:
                chisa_pkg.resolve_dependencies({"pkga": "^1.0.0", "pkgb": "^1.0.0"}, tp, str(reg))
            self.assertIn("conflict", str(cm.exception).lower())


class ChisaLspAndFuzzTest(unittest.TestCase):
    def test_lsp_definition_symbol_and_rename(self):
        srv = ChisaLspServer()
        src = "fn double_val(n)\n  return n * 2\nend\nsay(double_val(6))\n"
        uri = "file:///demo.chisa"
        srv.handle({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {"uri": uri, "text": src}}})
        syms = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "textDocument/documentSymbol", "params": {"textDocument": {"uri": uri}}})
        self.assertEqual(syms[0]["result"][0]["name"], "double_val")
        defn = srv.handle({"jsonrpc": "2.0", "id": 2, "method": "textDocument/definition", "params": {"textDocument": {"uri": uri}, "position": {"line": 3, "character": 6}}})
        self.assertEqual(defn[0]["result"]["range"]["start"]["line"], 0)
        ren = srv.handle({"jsonrpc": "2.0", "id": 3, "method": "textDocument/rename", "params": {"textDocument": {"uri": uri}, "position": {"line": 3, "character": 6}, "newName": "times_two"}})
        self.assertEqual(len(ren[0]["result"]["changes"][uri]), 2)

    def test_property_and_fuzz_resilience(self):
        rng = random.Random(12345)
        alphabet = 'let fn if else end + - * / () [] {} "" # 1 2 a b _ |> => : ? | \n ;'
        for _ in range(150):
            length = rng.randint(1, 40)
            sample = "".join(rng.choice(alphabet) for _ in range(length))
            try:
                chisa.check(sample)
            except Exception as exc:
                self.fail(f"Checker crashed unexpectedly on fuzz input {sample!r}: {exc}")

        # Property test: formatter idempotence and arithmetic parity across 40 random expressions.
        for _ in range(40):
            a, b, c = rng.randint(1, 20), rng.randint(1, 20), rng.randint(1, 20)
            expr = f"({a} + {b}) * {c} - {a}"
            src = f"let v = {expr}\nsay(v)\n"
            once = chisa.format_code(src)
            twice = chisa.format_code(once)
            self.assertEqual(once, twice)
            out_f, out_i = [], []
            chisa.run(src, write_fn=out_f.append, engine="fast")
            chisa.run(src, write_fn=out_i.append, engine="interp")
            self.assertEqual("".join(out_f), f"{(a + b) * c - a}\n")
            self.assertEqual("".join(out_i), f"{(a + b) * c - a}\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
