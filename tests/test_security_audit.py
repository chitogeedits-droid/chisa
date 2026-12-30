"""Automated security audit suite for Chisa v0.8.0-beta.1.

Tests 14 exploit vectors across sandbox escapes, path traversal, symlink escape,
shell injection, network policy, archive decompression bombs, and supply chain checks.
Reproducible locally and in CI; not a substitute for an external third-party audit.
"""

from __future__ import annotations

import gzip
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa
from chisa import ChisaRuntimeError, SecurityPolicy
from chisa import pkg as chisa_pkg


class ChisaSecurityAuditTest(unittest.TestCase):
    def test_01_sandbox_blocks_all_host_capabilities(self):
        probes = [
            'read_file("README.md")',
            'write_file("x.txt", "pwn")',
            'exists("README.md")',
            'list_dir(".")',
            'make_dir("tmp_pwn")',
            'remove_file("README.md")',
            'is_file("README.md")',
            'is_dir(".")',
            'env("PATH")',
            'http_get("https://example.com")',
            'http_post("https://example.com", "hi")',
            'http_request("GET", "https://example.com")',
            'run_cmd(["python", "--version"])',
            'db_open(":memory:")',
            'save_model({}, "m.json")',
            'load_model("m.json")',
            'spawn(fn() => 1, [])',
            'use "./examples/hello"',
        ]
        for code in probes:
            with self.subTest(code=code):
                with self.assertRaises(ChisaRuntimeError) as cm:
                    chisa.run(code, sandbox=True)
                self.assertEqual(cm.exception.diag.code, "E3011")

    def test_02_path_traversal_and_null_byte_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            jail = Path(tmp) / "jail"
            jail.mkdir()
            secret = Path(tmp) / "secret.txt"
            secret.write_text("TOP_SECRET", encoding="utf-8")
            pol = SecurityPolicy(allowed_paths=(jail,))
            for bad in (f"{jail.as_posix()}/../secret.txt", secret.as_posix(), "a\x00b.txt"):
                with self.assertRaises(ChisaRuntimeError) as cm:
                    chisa.run(f'read_file({bad!r})\n', policy=pol)
                self.assertEqual(cm.exception.diag.code, "E3012")

    def test_03_shell_metacharacters_are_never_interpreted(self):
        marker = "CHISA_SAFE_LITERAL; echo PWNED"
        res = chisa.run(
            f'return run_cmd(["{Path(sys.executable).as_posix()}", "-c", "import sys; print(sys.argv[1])", "{marker}"])\n',
            allow_process=True,
        )
        self.assertEqual(res["code"], 0)
        self.assertEqual(res["stdout"].strip(), marker)

    def test_04_run_cmd_rejects_string_shell_invocation(self):
        with self.assertRaises(ChisaRuntimeError) as cm:
            chisa.run('run_cmd("echo hi")', allow_process=True)
        self.assertEqual(cm.exception.diag.code, "E3014")

    def test_05_non_http_url_schemes_blocked(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "javascript:alert(1)"):
            with self.assertRaises(ChisaRuntimeError) as cm:
                chisa.run(f'http_request("GET", "{url}")\n')
            self.assertEqual(cm.exception.diag.code, "E3013")

    def test_06_resource_exhaustion_guards(self):
        with self.assertRaises(ChisaRuntimeError) as cm_step:
            chisa.run("while true\n  let x = 1\nend\n", max_steps=500)
        self.assertEqual(cm_step.exception.diag.code, "E3099")

        with self.assertRaises(ChisaRuntimeError) as cm_time:
            chisa.run("while true\n  let x = 1\nend\n", timeout_sec=0.1)
        self.assertEqual(cm_time.exception.diag.code, "E3096")

        with self.assertRaises(ChisaRuntimeError) as cm_stk:
            chisa.run("fn r()\n  return r()\nend\nr()\n", max_call_depth=24)
        self.assertEqual(cm_stk.exception.diag.code, "E3097")

        with self.assertRaises(ChisaRuntimeError) as cm_col:
            chisa.run("let xs = 0..1000\n", max_collection_len=50)
        self.assertEqual(cm_col.exception.diag.code, "E3098")

    def test_07_tar_traversal_symlink_and_bomb_rejected(self):
        # Traversal
        buf1 = io.BytesIO()
        with tarfile.open(fileobj=buf1, mode="w:gz") as tf:
            ti = tarfile.TarInfo("../evil.chisa")
            ti.size = 1
            tf.addfile(ti, io.BytesIO(b"x"))
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                chisa_pkg._safe_extract_tar(buf1.getvalue(), Path(td) / "out1")

        # Symlink
        buf2 = io.BytesIO()
        with tarfile.open(fileobj=buf2, mode="w:gz") as tf:
            ti = tarfile.TarInfo("link.chisa")
            ti.type = tarfile.SYMTYPE
            ti.linkname = "/etc/passwd"
            tf.addfile(ti)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                chisa_pkg._safe_extract_tar(buf2.getvalue(), Path(td) / "out2")

        # Real gzip bomb (51 MiB of zeros compresses to ~50 KiB)
        buf3 = io.BytesIO()
        payload = b"\x00" * (51 * 1024 * 1024)
        with gzip.GzipFile(filename="", mode="wb", fileobj=buf3, mtime=0, compresslevel=1) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tf:
                ti = tarfile.TarInfo("bomb.bin")
                ti.size = len(payload)
                tf.addfile(ti, io.BytesIO(payload))
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                chisa_pkg._safe_extract_tar(buf3.getvalue(), Path(td) / "out3")

    def test_08_insecure_remote_http_registry_refused(self):
        with self.assertRaises(ValueError):
            chisa_pkg._load_registry_index("http://evil-registry.example.com")
        with self.assertRaises(ValueError):
            chisa_pkg.publish_remote(ROOT, "http://evil-registry.example.com", "tok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
