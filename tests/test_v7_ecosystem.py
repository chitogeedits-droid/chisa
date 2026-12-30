"""Tests for Chisa v0.7.0-alpha.1 ecosystem and production maturity upgrades."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa
from chisa import pkg as chisa_pkg
from chisa.codegen_js import transpile_js
from chisa.registry_server import create_server

HAS_NODE = shutil.which("node") is not None


class ChisaEcosystemV7Test(unittest.TestCase):
    def test_struct_fields_defaults_methods_and_mutation_parity(self):
        src = (ROOT / "examples" / "structs_and_methods.chisa").read_text(encoding="utf-8")
        self.assertEqual([d for d in chisa.check(src) if d.severity == "error"], [])
        expected = "hits=16\n"

        out_fast, out_interp = [], []
        chisa.run(src, write_fn=out_fast.append, engine="fast")
        chisa.run(src, write_fn=out_interp.append, engine="interp")
        self.assertEqual("".join(out_fast), expected)
        self.assertEqual("".join(out_interp), expected)

        py_r = subprocess.run([sys.executable, "-c", chisa.compile_python(src)], capture_output=True, text=True, timeout=15)
        self.assertEqual(py_r.returncode, 0, py_r.stderr)
        self.assertEqual(py_r.stdout, expected)

        if HAS_NODE:
            js_r = subprocess.run(["node", "-"], input=chisa.compile_js(src), capture_output=True, text=True, timeout=15)
            self.assertEqual(js_r.returncode, 0, js_r.stderr)
            self.assertEqual(js_r.stdout, expected)

    def test_comment_preserving_formatter_idempotence(self):
        src = "# Top comment\nlet x=1+2 # inline note\n# Middle comment\nsay(x)\n"
        once = chisa.format_code(src)
        twice = chisa.format_code(once)
        self.assertEqual(once, twice)
        self.assertIn("# Top comment", once)
        self.assertIn("# inline note", once)
        self.assertIn("# Middle comment", once)

    def test_live_http_registry_publish_immutability_install_and_advisory(self):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            reg_dir = tp / "reg"
            token = "test-registry-token-xyz"
            srv = create_server(reg_dir, host="127.0.0.1", port=0, auth_token=token)
            port = srv.server_address[1]
            url = f"http://127.0.0.1:{port}"
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                with urllib.request.urlopen(url + "/healthz", timeout=5) as r:
                    self.assertEqual(json.loads(r.read().decode())["status"], "ok")

                lib = tp / "greetpkg"
                lib.mkdir()
                chisa_pkg.save_manifest(lib, {
                    "name": "greetpkg",
                    "version": "1.0.0",
                    "description": "Greeting package",
                    "license": "MIT",
                    "entry": "main.chisa",
                    "dependencies": {},
                })
                (lib / "main.chisa").write_text('fn hello(w) => "yo {w}"\n', encoding="utf-8")

                # Remote publish with HMAC signing key
                hkey = chisa_pkg.generate_hmac_key()
                pub = chisa_pkg.publish_remote(lib, url, token, signing_key=hkey)
                self.assertTrue(pub["ok"])

                # Immutable overwrite MUST fail with HTTP 409
                with self.assertRaises(Exception) as cm_409:
                    chisa_pkg.publish_remote(lib, url, token)
                self.assertIn("409", str(cm_409.exception))

                # Client installs over HTTP and verifies SHA-256 integrity
                app = tp / "app"
                chisa_pkg.init_project(app, name="app")
                mf = chisa_pkg.load_manifest(app)
                mf["dependencies"] = {"greetpkg": "^1.0.0"}
                chisa_pkg.save_manifest(app, mf)
                lock = chisa_pkg.install_packages(app, registry=url)
                self.assertIn("greetpkg", lock["packages"])
                (app / "main.chisa").write_text('use "greetpkg" as g\nsay(g.hello("chisa"))\n', encoding="utf-8")
                out: list[str] = []
                chisa.run((app / "main.chisa").read_text(encoding="utf-8"), file=str(app / "main.chisa"), write_fn=out.append)
                self.assertEqual("".join(out), "yo chisa\n")

                # Verify HMAC signature recorded in index.json
                idx = json.loads((reg_dir / "index.json").read_text(encoding="utf-8"))
                sig = idx["packages"]["greetpkg"]["1.0.0"]["signature"]
                self.assertTrue(chisa_pkg.verify_signature(pub["integrity"], sig, hkey))
                self.assertFalse(chisa_pkg.verify_signature(pub["integrity"], sig, "wrong-key"))

                # Publish advisory via /api/advisory and verify audit flags it
                adv_req = urllib.request.Request(
                    url + "/api/advisory",
                    data=json.dumps({"package": "greetpkg", "range": "<2.0.0", "severity": "high", "title": "Test advisory"}).encode(),
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
                    method="POST",
                )
                with urllib.request.urlopen(adv_req, timeout=5) as ar:
                    self.assertEqual(ar.status, 201)
                audit = chisa_pkg.audit_project(app, registry=url)
                self.assertFalse(audit["ok"])
                self.assertTrue(any("Test advisory" in f["issue"] for f in audit["findings"]))
            finally:
                srv.shutdown()
                srv.server_close()
                th.join(timeout=2)

    def test_ed25519_signing_roundtrip(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives import serialization
        except Exception:
            self.skipTest("cryptography not installed")
        priv = Ed25519PrivateKey.generate()
        priv_hex = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()).hex()
        pub_hex = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        digest = "sha256-" + ("a" * 64)
        sig = chisa_pkg.sign_integrity(digest, priv_hex, alg="ed25519")
        self.assertTrue(chisa_pkg.verify_signature(digest, sig, pub_hex))
        self.assertFalse(chisa_pkg.verify_signature("sha256-" + ("b" * 64), sig, pub_hex))

    def test_async_js_fetch_syntax_and_vsix_builder(self):
        js_async = transpile_js('let data = http_get("https://example.com")\nsay(data)\n', async_mode=True)
        self.assertIn("await fetch(", js_async)
        self.assertIn("await http_get(", js_async)
        if HAS_NODE:
            with tempfile.TemporaryDirectory() as tmp:
                jp = Path(tmp) / "async_test.js"
                jp.write_text(js_async, encoding="utf-8")
                chk = subprocess.run(["node", "--check", str(jp)], capture_output=True, text=True, timeout=10)
                self.assertEqual(chk.returncode, 0, chk.stderr)

        sys.path.insert(0, str(ROOT / "scripts"))
        from build_vsix import build_vsix
        with tempfile.TemporaryDirectory() as tmp:
            vp = build_vsix(Path(tmp) / "chisa.vsix")
            self.assertTrue(vp.is_file())
            with zipfile.ZipFile(vp, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("[Content_Types].xml", names)
                self.assertIn("extension.vsixmanifest", names)
                self.assertIn("extension/package.json", names)
                self.assertIn("extension/extension.js", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
