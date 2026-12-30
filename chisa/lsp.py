"""Zero-dependency stdio JSON-RPC 2.0 Language Server (LSP) for Chisa."""

from __future__ import annotations

import json
import re
import sys
from typing import Any

from . import ast_nodes as A
from .checker import check_source
from .formatter import format_source
from .parser import parse_source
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


def _collect_symbols(source: str, uri: str) -> list[dict[str, Any]]:
    """Extract top-level and nested function/binding definitions for outline and go-to-definition."""
    symbols: list[dict[str, Any]] = []
    try:
        prog = parse_source(source, uri)
    except Exception:
        return symbols

    def _walk(stmts: list[A.Node]) -> None:
        for s in stmts:
            if isinstance(s, A.FnDecl):
                symbols.append({"name": s.name, "kind": 12, "line": max(0, s.line - 1), "col": max(0, s.col - 1)})
                _walk(s.body)
            elif isinstance(s, A.StructDecl):
                symbols.append({"name": s.name, "kind": 23, "line": max(0, s.line - 1), "col": max(0, s.col - 1)})
                _walk(s.methods)
            elif isinstance(s, A.LetStmt):
                symbols.append({"name": s.name, "kind": 14 if s.is_const else 13, "line": max(0, s.line - 1), "col": max(0, s.col - 1)})
            elif isinstance(s, A.IfStmt):
                for br in s.branches:
                    _walk(br.body)
                _walk(s.else_body)
            elif isinstance(s, (A.ForStmt, A.WhileStmt)):
                _walk(s.body)
            elif isinstance(s, A.TryStmt):
                _walk(s.body)
                _walk(s.catch_body)

    _walk(prog.body)
    return symbols


def _to_lsp_diagnostics(source: str, uri: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    lines = source.splitlines()
    for d in check_source(source, uri):
        ln = max(0, d.line - 1)
        cl = max(0, d.col - 1)
        end_cl = cl + 1
        if 0 <= ln < len(lines):
            m = _IDENT_RE.match(lines[ln][cl:])
            if m:
                end_cl = cl + len(m.group(0))
        msg = f"{d.message} ({d.hint})" if d.hint else d.message
        out.append({
            "range": {
                "start": {"line": ln, "character": cl},
                "end": {"line": ln, "character": end_cl},
            },
            "severity": 1 if d.severity == "error" else 2,
            "code": d.code,
            "source": "chisa",
            "message": msg,
        })
    return out


def _completion_items(source: str, uri: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for sym in _collect_symbols(source, uri):
        items.append({"label": sym["name"], "kind": 3 if sym["kind"] == 12 else 6, "detail": "local symbol"})
    for name, sig in sorted(BUILTIN_SIGNATURES.items()):
        items.append({"label": name, "kind": 3, "detail": sig})
    for kw in sorted(KEYWORDS):
        items.append({"label": kw, "kind": 14, "detail": "keyword"})
    for tp in sorted(TYPE_NAMES):
        items.append({"label": tp, "kind": 25, "detail": "type"})
    return items


class ChisaLspServer:
    """LSP server: diagnostics, hover, completion, go-to-definition, documentSymbol, rename, formatting."""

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
                        "definitionProvider": True,
                        "documentSymbolProvider": True,
                        "renameProvider": True,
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
            uri = td.get("uri", "")
            src = self.docs.get(uri, "")
            word = _word_at(src, int(pos.get("line", 0)), int(pos.get("character", 0)))
            res: Any = None
            if word in BUILTIN_SIGNATURES:
                res = {"contents": {"kind": "markdown", "value": f"```chisa\n{BUILTIN_SIGNATURES[word]}\n```"}}
            elif word in TYPE_NAMES:
                res = {"contents": {"kind": "markdown", "value": f"Chisa type `{word}`"}}
            elif word in KEYWORDS:
                res = {"contents": {"kind": "markdown", "value": f"Chisa keyword `{word}`"}}
            else:
                match = next((s for s in _collect_symbols(src, uri) if s["name"] == word), None)
                if match:
                    lbl = "fn" if match["kind"] == 12 else ("const" if match["kind"] == 14 else "let")
                    res = {"contents": {"kind": "markdown", "value": f"Chisa `{lbl} {word}` (line {match['line'] + 1})"}}
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": res})
        elif method == "textDocument/definition":
            td = params.get("textDocument") or {}
            pos = params.get("position") or {}
            uri = td.get("uri", "")
            src = self.docs.get(uri, "")
            word = _word_at(src, int(pos.get("line", 0)), int(pos.get("character", 0)))
            match = next((s for s in _collect_symbols(src, uri) if s["name"] == word), None)
            res = None
            if match:
                res = {
                    "uri": uri,
                    "range": {
                        "start": {"line": match["line"], "character": match["col"]},
                        "end": {"line": match["line"], "character": match["col"] + len(word)},
                    },
                }
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": res})
        elif method == "textDocument/documentSymbol":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            src = self.docs.get(uri, "")
            out = [
                {
                    "name": s["name"],
                    "kind": s["kind"],
                    "location": {
                        "uri": uri,
                        "range": {
                            "start": {"line": s["line"], "character": s["col"]},
                            "end": {"line": s["line"], "character": s["col"] + len(s["name"])},
                        },
                    },
                }
                for s in _collect_symbols(src, uri)
            ]
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": out})
        elif method == "textDocument/rename":
            td = params.get("textDocument") or {}
            pos = params.get("position") or {}
            new_name = str(params.get("newName", "")).strip()
            uri = td.get("uri", "")
            src = self.docs.get(uri, "")
            word = _word_at(src, int(pos.get("line", 0)), int(pos.get("character", 0)))
            edits: list[dict[str, Any]] = []
            if word and new_name and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", new_name) and new_name not in KEYWORDS:
                pat = re.compile(rf"\b{re.escape(word)}\b")
                for ln_idx, line in enumerate(src.splitlines()):
                    code_part = line.split("#", 1)[0]
                    for m in pat.finditer(code_part):
                        edits.append({
                            "range": {
                                "start": {"line": ln_idx, "character": m.start()},
                                "end": {"line": ln_idx, "character": m.end()},
                            },
                            "newText": new_name,
                        })
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": {"changes": {uri: edits}} if edits else None})
        elif method == "textDocument/completion":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            replies.append({"jsonrpc": "2.0", "id": msg_id, "result": _completion_items(self.docs.get(uri, ""), uri)})
        elif method == "textDocument/formatting":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            src = self.docs.get(uri, "")
            try:
                formatted = format_source(src, uri)
                lines = src.splitlines()
                edits = [{
                    "range": {
                        "start": {"line": 0, "character": 0},
                        "end": {"line": len(lines), "character": len(lines[-1]) if lines else 0},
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
