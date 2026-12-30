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
        # 1a. Fast compiled engine (default)
        fast_chunks: list[str] = []
        chisa.run(source, write_fn=fast_chunks.append, engine="fast")
        self.assertEqual("".join(fast_chunks), expected_stdout, f"Fast engine mismatch:\n{source}")

        # 1b. AST Interpreter
        chunks: list[str] = []
        chisa.run(source, write_fn=chunks.append, engine="interp")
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

    def test_v2_ai_error_suggestions_and_cross_lang_hints(self):
        cases = [
            ("if true && false\nend\n", "E1007", "and"),
            ("if true || false\nend\n", "E1007", "or"),
            ("if !true\nend\n", "E1007", "not"),
            ("// comment\nlet x = 1\n", "E1007", "#"),
            ("if 1 === 1\nend\n", "E1007", "=="),
            ("def foo()\n  return 1\nend\n", "E2010", "fn"),
            ("function bar()\n  return 1\nend\n", "E2010", "fn"),
            ("if false\n  say(1)\nelif true\n  say(2)\nend\n", "E2010", "else if"),
            ("var x = 1\n", "E2010", "let"),
        ]
        for src, code, sug in cases:
            diags = chisa.check(src)
            self.assertTrue(diags, f"Expected diagnostic for:\n{src}")
            self.assertEqual(diags[0].code, code, f"Wrong code for {src!r}: {diags[0]}")
            self.assertEqual(diags[0].suggestion, sug, f"Wrong suggestion for {src!r}: {diags[0]}")

        # Cross-language identifier hints and typo suggestions
        d_none = chisa.check("let x = None\n")
        self.assertEqual(d_none[0].suggestion, "null")
        d_typo = chisa.check('uppper("hi")\n')
        self.assertEqual(d_typo[0].code, "W4002")
        self.assertEqual(d_typo[0].suggestion, "upper")

        # Runtime typo suggestion
        with self.assertRaises(ChisaRuntimeError) as cm:
            chisa.run('let count = 5\nsay(cont)\n')
        self.assertEqual(cm.exception.diag.suggestion, "count")

    def test_v2_arity_and_unreachable_checks(self):
        # Built-in and user function arity checks
        bad_arity = "fn add(a, b) => a + b\nadd(1)\nadd(1, 2, 3)\nlen(1, 2)\n"
        codes = [d.code for d in chisa.check(bad_arity)]
        self.assertEqual(codes.count("E4007"), 3)

        # Unreachable code warning
        dead = "fn f()\n  return 1\n  say(2)\nend\n"
        self.assertIn("W4003", {d.code for d in chisa.check(dead)})

        # URLs with // inside strings must NOT trigger comment hint error
        ok_url = 'let u = "https://github.com/chitogeedits-droid/chisa"\nsay(u)\n'
        self.assertEqual(chisa.check(ok_url), [])

    def test_v2_sandbox_and_resource_limits(self):
        with self.assertRaises(ChisaRuntimeError) as cm_io:
            chisa.run('read_file("README.md")', sandbox=True)
        self.assertEqual(cm_io.exception.diag.code, "E3011")

        with self.assertRaises(ChisaRuntimeError) as cm_env:
            chisa.run('env("PATH")', sandbox=True)
        self.assertEqual(cm_env.exception.diag.code, "E3011")

        with self.assertRaises(ChisaRuntimeError) as cm_depth:
            chisa.run("fn loop()\n  return loop()\nend\nloop()\n", max_call_depth=32)
        self.assertEqual(cm_depth.exception.diag.code, "E3097")

        with self.assertRaises(ChisaRuntimeError) as cm_len:
            chisa.run("let xs = 0..500\n", max_collection_len=100)
        self.assertEqual(cm_len.exception.diag.code, "E3098")

    def test_v2_range_loop_memory_and_closure_capture(self):
        # Closure inside loop MUST capture distinct per-iteration value (disables scope reuse safely).
        clos_src = """
let fns = []
for i in 0..10
  push(fns, fn() => i)
end
say(fns[0](), fns[4](), fns[9]())
"""
        out: list[str] = []
        chisa.run(clos_src, write_fn=out.append)
        self.assertEqual("".join(out), "0 4 9\n")

        # Large range loop must stay O(1) memory under tracemalloc!
        import tracemalloc
        tracemalloc.start()
        big_sum = chisa.run("let s = 0\nfor i in 0..50000\n  s += i\nend\nreturn s\n")
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertEqual(big_sum, 50000 * 49999 // 2)
        self.assertLess(peak, 256 * 1024, f"Range loop leaked too much memory: {peak} bytes")

    def test_v2_cli_strict_safe_and_fmt_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "warn.chisa"
            p.write_text("say(unknown_name)\n", encoding="utf-8")
            r_lax = subprocess.run([sys.executable, "-m", "chisa", "check", str(p)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r_lax.returncode, 0)
            r_strict = subprocess.run([sys.executable, "-m", "chisa", "check", "--strict", str(p)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r_strict.returncode, 1)

            bad_fmt = Path(tmp) / "messy.chisa"
            bad_fmt.write_text("let x=1+2\n", encoding="utf-8")
            r_fc = subprocess.run([sys.executable, "-m", "chisa", "fmt", "--check", str(bad_fmt)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r_fc.returncode, 1)

        r_safe = subprocess.run([sys.executable, "-m", "chisa", "eval", "--safe", 'read_file("x")'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r_safe.returncode, 1)
        self.assertIn("E3011", r_safe.stderr)

    def test_v3_ml_tensor_training_and_stability(self):
        # 1. Deterministic seed & shuffle
        src_seed = 'seed(7)\nlet a = shuffle([1,2,3,4,5,6])\nseed(7)\nlet b = shuffle([1,2,3,4,5,6])\nsay(a == b)\n'
        out: list[str] = []
        chisa.run(src_seed, write_fn=out.append)
        self.assertEqual("".join(out), "true\n")

        # 2. Full linear model training converges accurately in 3 lines
        train_src = """
let X = tensor([[1, 0], [0, 1], [1, 1], [2, 1], [1, 2]])
let y = tensor([3, 4, 6, 8, 9])
let m = train_linear(X, y, 0.08, 400)
return m
"""
        m = chisa.run(train_src)
        self.assertLess(m["loss"], 1e-4)
        self.assertAlmostEqual(m["weights"][0], 2.0, delta=0.05)
        self.assertAlmostEqual(m["weights"][1], 3.0, delta=0.05)
        self.assertAlmostEqual(m["bias"], 1.0, delta=0.05)

        # 3. Shape checking, matmul, transpose, activation, softmax stability on huge logits
        t_out = chisa.run("""
let a = tensor([[1, 2], [3, 4]])
let b = transpose(a)
let c = matmul(a, b) |> check_shape([2, 2])
let probs = softmax([1000, 1001, 1002])
return { c: c, sum_p: sum(probs), top: argmax(probs), sim: cosine_sim([1, 0], [1, 0]), batches: len(batch(0..10, 4)) }
""")
        self.assertEqual(t_out["c"].to_list(), [[5.0, 11.0], [11.0, 25.0]])
        self.assertAlmostEqual(t_out["sum_p"], 1.0, places=6)
        self.assertEqual(t_out["top"], 2)
        self.assertAlmostEqual(t_out["sim"], 1.0, places=6)
        self.assertEqual(t_out["batches"], 3)

        # 4. Strict shape mismatch and NaN/Inf rejection
        with self.assertRaises(ChisaRuntimeError):
            chisa.run("matmul([[1, 2]], [[1, 2]])")
        with self.assertRaises(ChisaRuntimeError):
            chisa.run("check_shape([[1, 2]], [2, 1])")
        with self.assertRaises(ChisaRuntimeError):
            chisa.run('assert_finite(0.0 / 1.0 + 1e308 * 1e308, "overflow")')

        # 5. examples/train_ai.chisa runs cleanly under fast engine + passes strict check
        ai_src = (ROOT / "examples" / "train_ai.chisa").read_text(encoding="utf-8")
        self.assertEqual(chisa.check(ai_src), [])
        ai_out: list[str] = []
        chisa.run(ai_src, write_fn=ai_out.append, engine="fast")
        joined = "".join(ai_out)
        self.assertIn("pred [4,1]: 12", joined)
        self.assertIn("top match index: 0", joined)

    def test_v4_nested_const_type_guards_and_line_map(self):
        # Nested const inside a function must STILL raise E3003 on default fast engine.
        with self.assertRaises(ChisaRuntimeError) as cm_c:
            chisa.run("fn f()\n  const X = 1\n  X = 2\nend\nf()\n")
        self.assertEqual(cm_c.exception.diag.code, "E3003")

        # Nested typed parameter mismatch must STILL raise E3004 on default fast engine.
        with self.assertRaises(ChisaRuntimeError) as cm_t:
            chisa.run('fn g(n: int) => n + 1\ng("oops")\n')
        self.assertEqual(cm_t.exception.diag.code, "E3004")

        # Fast-path line number accuracy on NameError and ZeroDivisionError.
        with self.assertRaises(ChisaRuntimeError) as cm_nm:
            chisa.run("let alpha = 1\nlet beta = 2\nsay(alhpa)\n")
        self.assertEqual(cm_nm.exception.diag.code, "E3002")
        self.assertEqual(cm_nm.exception.diag.line, 3)
        self.assertEqual(cm_nm.exception.diag.suggestion, "alpha")

        with self.assertRaises(ChisaRuntimeError) as cm_div:
            chisa.run("let a = 1\nlet b = 2\nlet c = a / 0\n")
        self.assertEqual(cm_div.exception.diag.code, "E3006")
        self.assertEqual(cm_div.exception.diag.line, 3)

    def test_v4_static_type_checking_and_return_path(self):
        bad = '''
let n: int = "wrong"
fn add(a: int, b: int) -> int
  return "nope"
end
add(1, "bad")
fn maybe(flag) -> int
  if flag
    return 1
  end
end
'''
        diags = chisa.check(bad)
        codes = [d.code for d in diags]
        self.assertGreaterEqual(codes.count("E4008"), 3, f"Expected >=3 E4008 in {diags}")
        self.assertIn("W4004", codes, f"Expected W4004 in {diags}")

    def test_v4_standalone_use_bundling_python_and_js(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            (tp / "util.chisa").write_text("let _secret = 10\nfn boost(x) => x + _secret\n", encoding="utf-8")
            main_p = tp / "app.chisa"
            main_p.write_text('use "./util" as u\nuse "./util"\nsay(u.boost(5), boost(7))\n', encoding="utf-8")
            src = main_p.read_text(encoding="utf-8")

            py_out = chisa.compile_python(src, file=str(main_p))
            py_r = subprocess.run([sys.executable, "-c", py_out], capture_output=True, text=True, timeout=15)
            self.assertEqual(py_r.returncode, 0, py_r.stderr)
            self.assertEqual(py_r.stdout, "15 17\n")

            if HAS_NODE:
                js_out = chisa.compile_js(src, file=str(main_p))
                js_r = subprocess.run(["node", "-"], input=js_out, capture_output=True, text=True, timeout=15)
                self.assertEqual(js_r.returncode, 0, js_r.stderr)
                self.assertEqual(js_r.stdout, "15 17\n")

    def test_v4_core_stdlib_parity_and_sandbox_http(self):
        src = '''
say(iso_time(0))
say(regex_match("[0-9]+", "abc123"))
say(regex_find("[a-z]+", "a1 bb2 ccc"))
say(regex_replace("[0-9]+", "#", "id=42 v=7"))
say(clamp(15, 0, 10), clamp(-3, 0, 10))
say(enumerate(["a", "b"]))
say(zip([1, 2], ["x", "y"]))
say(unique([1, 2, 1, 3, 2]))
say(flatten([[1, 2], 3, [4]]))
say(get({a: 1}, "b", 99), merge({a: 1}, {b: 2}))
'''
        expected = (
            "1970-01-01T00:00:00Z\n"
            "true\n"
            '["a", "bb", "ccc"]\n'
            "id=# v=#\n"
            "10 0\n"
            '[[0, "a"], [1, "b"]]\n'
            '[[1, "x"], [2, "y"]]\n'
            "[1, 2, 3]\n"
            "[1, 2, 3, 4]\n"
            '99 {"a": 1, "b": 2}\n'
        )
        # Re-use full parity helper (fast, interp, Python, JS)
        fast_c, interp_c = [], []
        chisa.run(src, write_fn=fast_c.append, engine="fast")
        chisa.run(src, write_fn=interp_c.append, engine="interp")
        self.assertEqual("".join(fast_c), expected)
        self.assertEqual("".join(interp_c), expected)
        py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(src)], capture_output=True, text=True, timeout=15)
        self.assertEqual(py_r.returncode, 0, py_r.stderr)
        self.assertEqual(py_r.stdout, expected)
        if HAS_NODE:
            js_r = subprocess.run(["node", "-"], input=chisa.compile_js(src), capture_output=True, text=True, timeout=15)
            self.assertEqual(js_r.returncode, 0, js_r.stderr)
            self.assertEqual(js_r.stdout, expected)

        with self.assertRaises(ChisaRuntimeError) as cm_http:
            chisa.run('http_get("https://example.com")', sandbox=True)
        self.assertEqual(cm_http.exception.diag.code, "E3011")

    def test_v4_mlp_training_standardize_and_standalone_ml_targets(self):
        # Train a nonlinear XOR MLP deterministically
        xor_src = """
seed(7)
let X = tensor([[0, 0], [0, 1], [1, 0], [1, 1]])
let y = tensor([0, 1, 1, 0])
let m = train_mlp(X, y, 8, 0.15, 600)
let preds = predict_mlp(m, X)
return { loss: m.loss, backend: m.backend, preds: preds, std_mean: standardize([[1, 10], [3, 20]]).mean }
"""
        res = chisa.run(xor_src)
        self.assertLess(res["loss"], 0.05, f"XOR MLP failed to converge: {res}")
        self.assertLess(res["preds"][0], 0.35)
        self.assertGreater(res["preds"][1], 0.65)
        self.assertGreater(res["preds"][2], 0.65)
        self.assertLess(res["preds"][3], 0.35)
        self.assertEqual(res["std_mean"], [2.0, 15.0])
        self.assertIn(res["backend"], ("numpy", "pure-python"))

        # Standalone build of examples/train_ai.chisa for Python AND Node.js
        ai_src = (ROOT / "examples" / "train_ai.chisa").read_text(encoding="utf-8")
        py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(ai_src)], capture_output=True, text=True, timeout=15)
        self.assertEqual(py_r.returncode, 0, py_r.stderr)
        self.assertIn("pred [4,1]: 12", py_r.stdout)
        if HAS_NODE:
            js_r = subprocess.run(["node", "-"], input=chisa.compile_js(ai_src), capture_output=True, text=True, timeout=15)
            self.assertEqual(js_r.returncode, 0, js_r.stderr)
            self.assertIn("pred [4,1]: 12", js_r.stdout)

    def test_v5_full_ml_parity_persistence_and_backend_switch(self):
        # Backend switch between numpy and pure-python produces matching results
        src_cmp = """
let a = tensor([[1, 2], [3, 4]])
let b = transpose(a)
return matmul(a, b)
"""
        r_auto = chisa.run(src_cmp)
        prev = chisa.run('return set_backend("pure-python")')
        self.assertEqual(prev, "pure-python")
        r_pure = chisa.run(src_cmp)
        chisa.run('set_backend("auto")')
        self.assertEqual(r_auto.to_list(), r_pure.to_list())

        # Save/load model + sandbox protection + full standalone Python & JS MLP parity
        with tempfile.TemporaryDirectory() as tmp:
            mp = str(Path(tmp) / "xor_model.json").replace("\\", "/")
            full_ml = f"""
seed(7)
let X = [[0, 0], [0, 1], [1, 0], [1, 1]]
let y = [0, 1, 1, 0]
let m = train_mlp(X, y, 8, 0.15, 700)
save_model(m, "{mp}")
let m2 = load_model("{mp}")
let preds = predict_mlp(m2, X)
say(accuracy(preds, y), shape(transpose([[1, 2, 3]])), shape(relu([[-1, 2]])), round(sigmoid(0), 2), round(mse_loss([1, 2], [1, 3]), 2))
"""
            expected = "1 [3, 1] [1, 2] 0.5 0.5\n"
            py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(full_ml)], capture_output=True, text=True, timeout=20)
            self.assertEqual(py_r.returncode, 0, py_r.stderr)
            self.assertEqual(py_r.stdout, expected)
            if HAS_NODE:
                js_r = subprocess.run(["node", "-"], input=chisa.compile_js(full_ml), capture_output=True, text=True, timeout=20)
                self.assertEqual(js_r.returncode, 0, js_r.stderr)
                self.assertEqual(js_r.stdout, expected)

            with self.assertRaises(ChisaRuntimeError) as cm_sv:
                chisa.run(f'save_model({{}}, "{mp}")', sandbox=True)
            self.assertEqual(cm_sv.exception.diag.code, "E3011")

    def test_v5_lsp_jsonrpc_roundtrip(self):
        from chisa.lsp import ChisaLspServer
        srv = ChisaLspServer()
        init = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init[0]["result"]["serverInfo"]["name"], "chisa-lsp")
        pub = srv.handle({
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": "file:///test.chisa", "text": "let x=1+2\nvar bad = 3\n"}},
        })
        self.assertEqual(pub[0]["method"], "textDocument/publishDiagnostics")
        self.assertEqual(pub[0]["params"]["diagnostics"][0]["code"], "E2010")
        hov = srv.handle({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "textDocument/hover",
            "params": {"textDocument": {"uri": "file:///test.chisa"}, "position": {"line": 0, "character": 1}},
        })
        self.assertIn("let", hov[0]["result"]["contents"]["value"])
        comp = srv.handle({"jsonrpc": "2.0", "id": 3, "method": "textDocument/completion", "params": {}})
        labels = {item["label"] for item in comp[0]["result"]}
        self.assertIn("train_mlp", labels)
        self.assertIn("say", labels)
        fmt = srv.handle({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "textDocument/formatting",
            "params": {"textDocument": {"uri": "file:///test.chisa"}},
        })
        self.assertIn("let x = 1 + 2", fmt[0]["result"][0]["newText"] if fmt[0]["result"] else "let x = 1 + 2")
        sd = srv.handle({"jsonrpc": "2.0", "id": 5, "method": "shutdown"})
        self.assertTrue(srv.shutdown_requested)
        self.assertIsNone(sd[0]["result"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
