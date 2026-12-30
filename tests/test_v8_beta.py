"""Beta v0.8.0 integration tests: optimizer, Adam ML, starter registry, and live stdio LSP."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa
from chisa import pkg as chisa_pkg
from chisa.optimizer import optimize_program
from chisa.parser import parse_source


def _lsp_send(proc: subprocess.Popen[bytes], payload: dict) -> None:
    raw = json.dumps(payload).encode("utf-8")
    assert proc.stdin is not None
    proc.stdin.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    proc.stdin.flush()


def _lsp_recv(proc: subprocess.Popen[bytes]) -> dict:
    assert proc.stdout is not None
    headers: dict[str, str] = {}
    while True:
        line = proc.stdout.readline().decode("ascii").strip()
        if line == "":
            break
        k, v = line.split(":", 1)
        headers[k.strip().lower()] = v.strip()
    n = int(headers["content-length"])
    return json.loads(proc.stdout.read(n).decode("utf-8"))


class ChisaV8BetaTest(unittest.TestCase):
    def test_optimizer_constant_folding(self):
        prog = optimize_program(parse_source('let x = 2 + 3 * 4\nlet s = "a" + "b"\n'))
        self.assertEqual(prog.body[0].value.value, 14)  # type: ignore[attr-defined]
        self.assertEqual(prog.body[1].value.value, "ab")  # type: ignore[attr-defined]

    def test_ml_adam_split_one_hot_and_cross_entropy(self):
        src = """
seed(42)
let X = [[0, 0], [0, 1], [1, 0], [1, 1]]
let y = [0, 1, 1, 0]
let sp = train_test_split(X, y, 0.25)
let oh = one_hot([0, 2, 1], 3)
let ce = cross_entropy_loss([[0.9, 0.05, 0.05]], [[1, 0, 0]])
let m = train_mlp_adam(X, y, 12, 0.05, 350)
return { split_ok: len(sp.x_train) == 3 and len(sp.x_test) == 1, oh: oh, ce: ce, opt: m.optimizer, acc: accuracy(predict_mlp(m, X), y) }
"""
        res = chisa.run(src)
        self.assertTrue(res["split_ok"])
        self.assertEqual(res["oh"], [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 1.0, 0.0]])
        self.assertLess(res["ce"], 0.15)
        self.assertEqual(res["opt"], "adam")
        self.assertEqual(res["acc"], 1.0)

    def test_starter_registry_seed_installs_and_runs(self):
        seed_reg = ROOT / "registry_seed"
        self.assertTrue((seed_reg / "index.json").is_file())
        with tempfile.TemporaryDirectory() as td:
            app = Path(td) / "demo"
            chisa_pkg.init_project(app, name="demo")
            mf = chisa_pkg.load_manifest(app)
            mf["dependencies"] = {"strkit": "^1.0.0", "statkit": "^1.0.0", "envkit": "^1.0.0"}
            chisa_pkg.save_manifest(app, mf)
            chisa_pkg.install_packages(app, registry=str(seed_reg))
            code = (
                'use "strkit" as sk\n'
                'use "statkit" as st\n'
                'use "envkit" as ek\n'
                'say(sk.slugify("Hello Chisa World!"), st.median([10, 2, 8, 4]), ek.get_bool({debug: "yes"}, "debug"))\n'
            )
            (app / "main.chisa").write_text(code, encoding="utf-8")
            out: list[str] = []
            chisa.run(code, file=str(app / "main.chisa"), write_fn=out.append)
            self.assertEqual("".join(out), "hello-chisa-world 6 true\n")
            self.assertTrue(chisa_pkg.audit_project(app, registry=str(seed_reg))["ok"])

    def test_live_stdio_lsp_subprocess_end_to_end(self):
        proc = subprocess.Popen(
            [sys.executable, "-m", "chisa", "lsp"],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            _lsp_send(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            init_r = _lsp_recv(proc)
            self.assertEqual(init_r["result"]["serverInfo"]["name"], "chisa-lsp")
            self.assertTrue(init_r["result"]["capabilities"]["definitionProvider"])
            self.assertTrue(init_r["result"]["capabilities"]["renameProvider"])

            _lsp_send(proc, {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {"textDocument": {"uri": "file:///a.chisa", "text": "fn hi(x) => x + 1\nsay(hi(5))\n"}},
            })
            diag = _lsp_recv(proc)
            self.assertEqual(diag["method"], "textDocument/publishDiagnostics")
            self.assertEqual(diag["params"]["diagnostics"], [])

            _lsp_send(proc, {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "textDocument/definition",
                "params": {"textDocument": {"uri": "file:///a.chisa"}, "position": {"line": 1, "character": 5}},
            })
            defn = _lsp_recv(proc)
            self.assertEqual(defn["result"]["range"]["start"]["line"], 0)

            _lsp_send(proc, {"jsonrpc": "2.0", "id": 3, "method": "shutdown"})
            self.assertIsNone(_lsp_recv(proc)["result"])
            _lsp_send(proc, {"jsonrpc": "2.0", "method": "exit"})
            proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 0)
        finally:
            if proc.poll() is None:
                proc.kill()
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
