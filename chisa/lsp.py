"""Zero-dependency stdio JSON-RPC 2.0 Language Server (LSP) for Chisa."""

from __future__ import annotations

import json
import re
import sys
from typing import Any

from .checker import check_source
from .formatter import format_source
from .spec import VERSION
from .stdlib import BUILTIN_SIGNATURES
from .tokens import KEYWORDS, TYPE_NAMES

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _read_message(stream: Any) -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        raw = stream.readline()
        if not raw:
            return None
        line = raw.decode("ascii", errors="replace").strip()
        if line == "":
            break
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0"))
    if length <= 0:
        return None
    body = stream.read(length)
    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def _write_message(stream: Any, payload: dict[str, Any]) -> None:
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    stream.write(f"Content-Length: {len(data)}\r\n\r\n".encode("ascii") + data)
    stream.flush()


def _word_at(text: str, line_idx: int, col_idx: int) -> str:
    lines = text.splitlines()
    if line_idx < 0 or line_idx >= len(lines):
        return ""
    line = lines[line_idx]
    for m in _IDENT_RE.finditer(line):
        if m.start() <= col_idx <= m.end():
            return m.group(0)
    return ""


def _to_lsp_diagnostics(source: str, uri: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for d in check_source(source, uri):
        ln = max(0, d.line - 1)
        cl = max(0, d.col - 1)
        msg = d.message
        if d.hint:
            msg = f"{msg} ({d.hint})"
        out.append({
            "range": {
                "start": {"line": ln, "character": cl},
                "end": {"line": ln, "character": cl + 1},
            },
            "severity": 1 if d.severity == "error" else 2,
            "code": d.code,
            "source": "chisa",
            "message": msg,
        })
    return out


def _completion_items() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name, sig in sorted(BUILTIN_SIGNATURES.items()):
        items.append({"label": name, "kind": 3, "detail": sig})
    for kw in sorted(KEYWORDS):
        items.append({"label": kw, "kind": 14, "detail": "keyword"})
    for tp in sorted(TYPE_NAMES):
        items.append({"label": tp, "kind": 25, "detail": "type"})
    return items


class ChisaLspServer:
    """Minimal LSP server supporting diagnostics, hover, completion, and formatting."""

    def __init__(self) -> None:
        self.docs: dict[str, str] = {}
        self.shutdown_requested = False

    def handle(self, msg: dict[str, Any]) -> list[dict[str, Any]]:
        method = msg.get("method", "")
        msg_id = msg.get("id")
        params = msg.get("params") or {}
        replies: list[dict[str, Any]] = []

        if method == "initialize":
            replies.append({
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "serverInfo": {"name": "chisa-lsp", "version": VERSION},
                    "capabilities": {
                        "textDocumentSync": 1,
                        "hoverProvider": True,
                        "completionProvider": {"triggerCharacters": ["."]},
                        "documentFormattingProvider": True,
                    },
                },
            })
        elif method == "textDocument/didOpen":
            td = params.get("textDocument") or {}
            uri, text = td.get("uri", ""), td.get("text", "")
            self.docs[uri] = text
            replies.append({
                "jsonrpc": "2.0",
                "method": "textDocument/publishDiagnostics",
                "params": {"uri": uri, "diagnostics": _to_lsp_diagnostics(text, uri)},
            })
        elif method == "textDocument/didChange":
            td = params.get("textDocument") or {}
            changes = params.get("contentChanges") or []
            uri = td.get("uri", "")
            if changes:
                text = changes[-1].get("text", "")
                self.docs[uri] = text
                replies.append({
                    "jsonrpc": "2.0",
                    "method": "textDocument/publishDiagnostics",
                    "params": {"uri": uri, "diagnostics": _to_lsp_diagnostics(text, uri)},
                })
        elif method == "textDocument/didSave":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            text = self.docs.get(uri, "")
            replies.append({
                "jsonrpc": "2.0",
                "method": "textDocument/publishDiagnostics",
                "params": {"uri": uri, "diagnostics": _to_lsp_diagnostics(text, uri)},
            })
        elif method == "textDocument/hover":
            td = params.get("textDocument") or {}
            pos = params.get("position") or {}
            word = _word_at(self.docs.get(td.get("uri", ""), ""), int(pos.get("line", 0)), int(pos.get("character", 0)))
            res: Any = None
            if word in BUILTIN_SIGNATURES:
                res = {"contents": {"kind": "markdown", "value": f"```chisa\n{BUILTIN_SIGNATURES[word]}\n```"}}
            elif word in TYPE_NAMES:
                res = {"contents": {"kind": "markdown", "value": f"Chisa type `{word}`"}}
            elif word in KEYWORDS:
                res = {"contents": {"kind": "markdown", "value": f"Chisa keyword `{word}`"}}
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": res})
        elif method == "textDocument/completion":
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": _completion_items()})
        elif method == "textDocument/formatting":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            src = self.docs.get(uri, "")
            try:
                formatted = format_source(src, uri)
                lines = src.splitlines()
                end_line = len(lines)
                edits = [{
                    "range": {
                        "start": {"line": 0, "character": 0},
                        "end": {"line": end_line, "character": len(lines[-1]) if lines else 0},
                    },
                    "newText": formatted,
                }]
            except Exception:
                edits = []
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": edits})
        elif method == "shutdown":
            self.shutdown_requested = True
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": None})
        elif msg_id is not None:
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": None})
        return replies


def run_stdio_lsp() -> int:
    srv = ChisaLspServer()
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        msg = _read_message(stdin)
        if msg is None:
            return 0
        if msg.get("method") == "exit":
            return 0 if srv.shutdown_requested else 1
        for reply in srv.handle(msg):
            _write_message(stdout, reply)
