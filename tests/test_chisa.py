"""Comprehensive tests for Chisa: interpreter, Python target, JS target, checker, formatter, AST, spec."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa
from chisa import ChisaError, ChisaLexError, ChisaParseError, ChisaRuntimeError


HAS_NODE = shutil.which("node") is not None


class ChisaParityTest(unittest.TestCase):
    """Run every program through Interpreter, transpiled Python, and transpiled JS."""

    def _assert_parity(self, source: str, expected_stdout: str) -> None:
        # 1. Interpreter
        chunks: list[str] = []
        chisa.run(source, write_fn=chunks.append)
        interp_out = "".join(chunks)
        self.assertEqual(interp_out, expected_stdout, f"Interpreter mismatch:\n{source}")

        # 2. Python target
        py_code = chisa.compile_python(source)
        py_res = subprocess.run(
            [sys.executable, "-c", py_code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(py_res.returncode, 0, f"Python target failed:\n{py_res.stderr}\n{py_code}")
        self.assertEqual(py_res.stdout, expected_stdout, f"Python target mismatch:\n{py_code}")

        # 3. JavaScript target (when Node is installed)
        if HAS_NODE:
            js_code = chisa.compile_js(source)
            js_res = subprocess.run(
                ["node", "-"],
                input=js_code,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
            )
            self.assertEqual(js_res.returncode, 0, f"JS target failed:\n{js_res.stderr}\n{js_code}")
            self.assertEqual(js_res.stdout, expected_stdout, f"JS target mismatch:\n{js_code}")

    def test_hello_interpolation_and_defaults(self):
        src = '''
let name: str = "Chisa"
const VER = 1
fn greet(who, prefix = "Hi") => "{prefix}, {who} v{VER}!"
say(greet(name))
say(greet("dev", "Welcome"))
'''
        self._assert_parity(src, "Hi, Chisa v1!\nWelcome, dev v1!\n")

    def test_arithmetic_precedence_and_formatting(self):
        src = '''
say(2 + 3 * 4)
say((2 + 3) * 4)
say(6 / 2)
say(2 ** 3 ** 2)
say("count: " + 5)
say(true, false, null)
say(round(3.14159, 2), abs(-7), floor(3.9), ceil(3.1))
'''
        self._assert_parity(src, "14\n20\n3\n512\ncount: 5\ntrue false null\n3.14 7 3 4\n")

    def test_pipelines_and_closures(self):
        src = '''
let total = 1..=10
  |> filter(fn(x) => x % 2 == 0)
  |> map(fn(x) => x * x)
  |> sum()
say(total)

fn make_adder(base)
  return fn(n)
    return base + n
  end
end
let add10 = make_adder(10)
say(add10(7), 3 |> add10())
say("  hello chisa  " |> trim() |> upper() |> replace(" ", "_"))
say([1, 2, 3, 4] |> reduce(fn(a, b) => a + b, 0))
'''
        self._assert_parity(src, "220\n17 13\nHELLO_CHISA\n10\n")

    def test_lists_maps_and_json(self):
        src = '''
let user = { name: "alpha_user", scores: [10, 20], active: true }
push(user.scores, 30)
user.name = "vip_member"
user["tier"] = 2
say(user.name, len(user.scores), user.tier, has(user, "active"))
say(to_json(user))
let back = from_json(to_json(user))
say(back.scores[2], back.active)
say(sort([5, 2, 9, 1]))
say(reverse("abc"))
'''
        expected = (
            "vip_member 3 2 true\n"
            '{"name":"vip_member","scores":[10,20,30],"active":true,"tier":2}\n'
            "30 true\n"
            "[1, 2, 5, 9]\n"
            "cba\n"
        )
        self._assert_parity(src, expected)

    def test_control_flow_loops_and_match(self):
        src = '''
fn tag(n)
  return match n
    case 1 => "one"
    case 2 => "two"
    case _ => "many:{n}"
  end
end

for i in 1..4
  say(tag(i))
end

let acc = 0
let k = 0
while k < 10
  k += 1
  if k == 3
    continue
  end
  if k == 6
    break
  end
  acc += k
end
say(acc)
fn if_truthy_check(v)
  if [] or {} or v or ""
    return "yes"
  else
    return "no"
  end
end
say(if_truthy_check(0))
'''
        self._assert_parity(src, "one\ntwo\nmany:3\n12\nno\n")

    def test_try_catch_and_throw(self):
        src = '''
fn risky(flag)
  if flag
    throw "boom"
  end
  return "ok"
end

try
  say(risky(false))
  say(risky(true))
catch err
  say("caught:", err)
end
'''
        self._assert_parity(src, "ok\ncaught: boom\n")

    def test_examples_run_everywhere(self):
        for fname in ("hello.chisa", "pipeline.chisa", "fizzbuzz.chisa", "structs_and_match.chisa"):
            src = (ROOT / "examples" / fname).read_text(encoding="utf-8")
            chunks: list[str] = []
            chisa.run(src, file=fname, write_fn=chunks.append)
            self._assert_parity(src, "".join(chunks))

    def test_reserved_host_keywords_safe(self):
        src = '''
let class = "warrior"
let import = 42
say(class, import)
'''
        self._assert_parity(src, "warrior 42\n")


class ChisaToolingTest(unittest.TestCase):
    def test_const_and_type_runtime_checks(self):
        with self.assertRaises(ChisaRuntimeError):
            chisa.run("const X = 1\nX = 2\n")
        with self.assertRaises(ChisaRuntimeError):
            chisa.run('let n: int = "not_int"\n')
        with self.assertRaises(ChisaRuntimeError):
            chisa.run("fn f(a: num) -> num => a\nf(\"bad\")\n")

    def test_static_checker_diagnostics(self):
        bad = "const A = 1\nA = 2\nbreak\nreturn 5\nfn f(x, x) => x\n"
        codes = {d.code for d in chisa.check(bad)}
        self.assertIn("E4003", codes)  # const reassign
        self.assertIn("E4006", codes)  # break outside loop
        self.assertIn("E4005", codes)  # return outside fn
        self.assertIn("E4004", codes)  # duplicate param

        clean = (ROOT / "examples" / "pipeline.chisa").read_text(encoding="utf-8")
        self.assertEqual(chisa.check(clean), [])

    def test_lex_and_parse_errors_include_location(self):
        with self.assertRaises(ChisaLexError) as cm:
            chisa.run('let s = "unterminated\n', file="bad.chisa")
        self.assertIn("bad.chisa:1:", cm.exception.format_human())

        with self.assertRaises(ChisaParseError) as cm2:
            chisa.run("if true\n  say(1)\n", file="miss.chisa")
        self.assertIn("end", str(cm2.exception))

    def test_formatter_idempotent_and_preserves_precedence(self):
        src = "let x=(2+3)*4\nfn add(a:num,b:num)->num\nreturn a+b\nend\nsay(add(x,1))\n"
        once = chisa.format_code(src)
        twice = chisa.format_code(once)
        self.assertEqual(once, twice)
        out: list[str] = []
        chisa.run(once, write_fn=out.append)
        self.assertEqual("".join(out), "21\n")

    def test_ast_and_spec_json(self):
        ast_obj = chisa.parse_ast('let x = 1 + 2\nsay("{x}")\n')
        self.assertEqual(ast_obj["type"], "Program")
        self.assertEqual(len(ast_obj["body"]), 2)
        spec = chisa.get_spec()
        self.assertEqual(spec["language"], "chisa")
        self.assertIn("say", spec["builtins"])
        self.assertIn("js", spec["targets"])

    def test_module_use_and_cycle_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            (tp / "math_util.chisa").write_text("fn triple(n) => n * 3\nlet _hidden = 9\n", encoding="utf-8")
            (tp / "main.chisa").write_text('use "./math_util" as m\nsay(m.triple(7))\n', encoding="utf-8")
            out: list[str] = []
            chisa.run((tp / "main.chisa").read_text(encoding="utf-8"), file=str(tp / "main.chisa"), write_fn=out.append)
            self.assertEqual("".join(out), "21\n")

            (tp / "a.chisa").write_text('use "./b"\n', encoding="utf-8")
            (tp / "b.chisa").write_text('use "./a"\n', encoding="utf-8")
            with self.assertRaises(ChisaRuntimeError):
                chisa.run((tp / "a.chisa").read_text(encoding="utf-8"), file=str(tp / "a.chisa"))

    def test_host_embedding_and_step_limit(self):
        val = chisa.run(
            "return greet(name)",
            env={"name": "alpha_user"},
            functions={"greet": lambda who: f"hi:{who}"},
        )
        self.assertEqual(val, "hi:alpha_user")
        with self.assertRaises(ChisaRuntimeError):
            chisa.run("while true\n  let x = 1\nend\n", max_steps=200)

    def test_cli_smoke(self):
        spec_r = subprocess.run([sys.executable, "-m", "chisa", "spec", "--json"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(spec_r.returncode, 0)
        self.assertEqual(json.loads(spec_r.stdout)["language"], "chisa")

        chk_r = subprocess.run([sys.executable, "-m", "chisa", "check", "examples/hello.chisa", "--json"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(chk_r.returncode, 0)
        self.assertEqual(json.loads(chk_r.stdout), [])

        run_r = subprocess.run([sys.executable, "-m", "chisa", "run", "examples/hello.chisa"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run_r.returncode, 0)
        self.assertEqual(run_r.stdout, "Hello, world! Welcome to Chisa.\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
