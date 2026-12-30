"""Zero-dependency self-hostable HTTP Package Registry Server for Chisa.

Endpoints:
- GET  /healthz                  -> {"status": "ok", "packages": N}
- GET  /index.json               -> canonical package index + advisories
- GET  /packages/<archive>       -> immutable .chpkg.tar.gz archive
- POST /api/publish              -> Bearer-authenticated publish (rejects overwrites, bad hashes, scripts)
- POST /api/advisory             -> Bearer-authenticated advisory registration

For internet-facing deployments, place behind TLS (Caddy, Nginx, Cloudflare Tunnel, etc.)
and set CHISA_REGISTRY_TOKEN to a strong random secret.
"""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

from . import pkg as chisa_pkg

_ARCHIVE_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}-\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?\.chpkg\.tar\.gz$")
_MAX_PUBLISH_BYTES = 20 * 1024 * 1024


class ChisaRegistryState:
    __slots__ = ("root", "index_path", "packages_dir", "auth_token")

    def __init__(self, root: Path, auth_token: str = "") -> None:
        self.root = root.resolve()
        self.packages_dir = self.root / "packages"
        self.index_path = self.root / "index.json"
        self.auth_token = auth_token
        self.packages_dir.mkdir(parents=True, exist_ok=True)
        if not self.index_path.is_file():
            self.index_path.write_text(json.dumps({"packages": {}, "advisories": []}, indent=2) + "\n", encoding="utf-8")

    def load_index(self) -> dict[str, Any]:
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def save_index(self, data: dict[str, Any]) -> None:
        self.index_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _make_handler(state: ChisaRegistryState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, obj: dict[str, Any]) -> None:
            body = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            if not state.auth_token:
                return False
            header = self.headers.get("Authorization", "")
            expected = f"Bearer {state.auth_token}"
            return hmac.compare_digest(header, expected)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/healthz":
                idx = state.load_index()
                self._send_json(200, {"status": "ok", "packages": len(idx.get("packages", {}))})
                return
            if path == "/index.json":
                raw = state.index_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)
                return
            if path.startswith("/packages/"):
                fname = path[len("/packages/") :]
                if not _ARCHIVE_RE.match(fname):
                    self._send_json(400, {"error": "Invalid archive filename."})
                    return
                fp = (state.packages_dir / fname).resolve()
                try:
                    fp.relative_to(state.packages_dir.resolve())
                except ValueError:
                    self._send_json(403, {"error": "Path traversal rejected."})
                    return
                if not fp.is_file():
                    self._send_json(404, {"error": "Archive not found."})
                    return
                raw = fp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)
                return
            self._send_json(404, {"error": "Not found."})

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path not in ("/api/publish", "/api/advisory"):
                self._send_json(404, {"error": "Not found."})
                return
            if not self._authorized():
                self._send_json(401, {"error": "Missing or invalid Bearer token."})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > _MAX_PUBLISH_BYTES:
                self._send_json(413, {"error": "Invalid or oversized payload."})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "Malformed JSON body."})
                return

            if path == "/api/advisory":
                pkg_name = str(payload.get("package", "")).strip()
                rng = str(payload.get("range", "*")).strip()
                title = str(payload.get("title", "")).strip()
                sev = str(payload.get("severity", "high")).strip()
                if not pkg_name or not title:
                    self._send_json(400, {"error": "Advisory requires 'package' and 'title'."})
                    return
                idx = state.load_index()
                idx.setdefault("advisories", []).append({
                    "package": pkg_name,
                    "range": rng,
                    "severity": sev,
                    "title": title,
                })
                state.save_index(idx)
                self._send_json(201, {"ok": True, "advisory_count": len(idx["advisories"])})
                return

            # POST /api/publish
            manifest = payload.get("manifest")
            archive_b64 = payload.get("archive_b64", "")
            integrity = str(payload.get("integrity", ""))
            signature = payload.get("signature")
            if not isinstance(manifest, dict) or not isinstance(archive_b64, str):
                self._send_json(400, {"error": "Publish requires 'manifest' object and 'archive_b64' string."})
                return
            errs = chisa_pkg.validate_manifest(manifest)
            if errs:
                self._send_json(400, {"error": "Manifest validation failed.", "details": errs})
                return
            try:
                archive_bytes = base64.b64decode(archive_b64.encode("ascii"), validate=True)
            except Exception:
                self._send_json(400, {"error": "Invalid base64 archive."})
                return
            actual = chisa_pkg.sha256_bytes(archive_bytes)
            if integrity and actual != integrity:
                self._send_json(400, {"error": f"SHA-256 mismatch: expected {integrity}, got {actual}."})
                return

            name, ver = str(manifest["name"]), str(manifest["version"])
            idx = state.load_index()
            existing = idx.setdefault("packages", {}).setdefault(name, {})
            if ver in existing:
                self._send_json(409, {"error": f"Version {name}@{ver} already exists (immutable registry)."})
                return
            archive_name = f"{name}-{ver}.chpkg.tar.gz"
            if not _ARCHIVE_RE.match(archive_name):
                self._send_json(400, {"error": "Invalid archive filename."})
                return
            (state.packages_dir / archive_name).write_bytes(archive_bytes)
            rec: dict[str, Any] = {
                "version": ver,
                "archive": f"packages/{archive_name}",
                "integrity": actual,
                "dependencies": manifest.get("dependencies", {}),
                "entry": manifest.get("entry", "main.chisa"),
            }
            if isinstance(signature, dict):
                rec["signature"] = signature
            existing[ver] = rec
            state.save_index(idx)
            self._send_json(201, {"ok": True, "name": name, "version": ver, "integrity": actual})

    return Handler


def create_server(
    registry_dir: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    auth_token: str | None = None,
) -> ThreadingHTTPServer:
    token = auth_token if auth_token is not None else os.environ.get("CHISA_REGISTRY_TOKEN", "")
    state = ChisaRegistryState(registry_dir, auth_token=token)
    return ThreadingHTTPServer((host, port), _make_handler(state))


def serve_registry(
    registry_dir: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    auth_token: str | None = None,
) -> int:
    srv = create_server(registry_dir, host=host, port=port, auth_token=auth_token)
    actual_host, actual_port = srv.server_address[:2]
    print(f"Chisa registry serving {registry_dir.resolve()} at http://{actual_host}:{actual_port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nRegistry stopped.")
    finally:
        srv.server_close()
    return 0
