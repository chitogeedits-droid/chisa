"""Extended standard library modules for Chisa (filesystem, datetime, HTTP, process, logging, SQLite, concurrency).

All host-sensitive operations enforce SecurityPolicy when running under Interpreter/sandbox.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.request

from .errors import ChisaRuntimeError
from .security import SecurityPolicy, resolve_checked_path, validate_http_url


def _num(x: Any) -> float:
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, (int, float)):
        return float(x)
    return float(str(x).strip())


def build_ext_builtins(
    *,
    policy: SecurityPolicy,
    call_fn: Callable[[Any, list[Any]], Any],
    base_dir_fn: Callable[[], Path | None],
    file_fn: Callable[[], str],
    write_fn: Callable[[str], None] | None = None,
) -> tuple[dict[str, Callable[..., Any]], dict[str, Any]]:
    """Build extended stdlib callables plus cleanup handles (SQLite/threads)."""
    emit = write_fn or (lambda s: sys.stderr.write(s))
    handles: dict[str, Any] = {"dbs": {}, "next_db": 1, "tasks": {}, "next_task": 1, "pool": None}

    def _p(raw: Any) -> Path:
        return resolve_checked_path(str(raw), policy, base_dir=base_dir_fn(), file=file_fn())

    def _list_dir(path: Any = ".") -> list[str]:
        fp = _p(path)
        return sorted(entry.name for entry in fp.iterdir())

    def _make_dir(path: Any) -> bool:
        fp = _p(path)
        fp.mkdir(parents=True, exist_ok=True)
        return True

    def _remove_file(path: Any) -> bool:
        fp = _p(path)
        if fp.is_file() or fp.is_symlink():
            fp.unlink()
            return True
        if fp.is_dir():
            shutil.rmtree(fp)
            return True
        return False

    def _is_file(path: Any) -> bool:
        return _p(path).is_file()

    def _is_dir(path: Any) -> bool:
        return _p(path).is_dir()

    def _path_join(*parts: Any) -> str:
        if not parts:
            return ""
        return str(Path(*[str(p) for p in parts])).replace("\\", "/")

    def _parse_iso(text: Any) -> float:
        s = str(text).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()

    def _http_request(method: Any, url: Any, body: Any = None, headers: Any = None, timeout: Any = 15) -> dict[str, Any]:
        u = validate_http_url(str(url), policy, file=file_fn())
        m = str(method).upper()
        if m not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"):
            raise ChisaRuntimeError(f"Unsupported HTTP method '{m}'.", code="E3013", file=file_fn())
        req_headers = {str(k): str(v) for k, v in headers.items()} if isinstance(headers, dict) else {}
        data_bytes: bytes | None = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data_bytes = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                req_headers.setdefault("Content-Type", "application/json")
            else:
                data_bytes = str(body).encode("utf-8")
        req = urllib.request.Request(u, data=data_bytes, headers=req_headers, method=m)
        t_out = min(60.0, max(0.1, _num(timeout)))
        try:
            with urllib.request.urlopen(req, timeout=t_out) as resp:
                raw = resp.read(policy.max_http_bytes + 1)
                if len(raw) > policy.max_http_bytes:
                    raise ChisaRuntimeError(
                        f"HTTP response exceeded max_http_bytes ({policy.max_http_bytes}).",
                        code="E3098",
                        file=file_fn(),
                    )
                return {
                    "status": int(resp.status),
                    "headers": {k.lower(): v for k, v in resp.headers.items()},
                    "body": raw.decode("utf-8", errors="replace"),
                }
        except urllib.error.HTTPError as exc:
            err_body = exc.read(min(policy.max_http_bytes, 65536)).decode("utf-8", errors="replace")
            return {"status": int(exc.code), "headers": {}, "body": err_body}

    def _http_post(url: Any, body: Any = "", headers: Any = None, timeout: Any = 15) -> str:
        return str(_http_request("POST", url, body, headers, timeout)["body"])

    def _log(level: str, msg: Any, fields: Any = None) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if isinstance(fields, dict):
            payload = {"ts": ts, "level": level, "msg": str(msg), **fields}
            emit(json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n")
        else:
            emit(f"[{ts}] {level.upper()}: {msg}\n")

    def _run_cmd(argv: Any, timeout: Any = 15) -> dict[str, Any]:
        if policy.sandbox or not policy.allow_process:
            raise ChisaRuntimeError(
                "Process execution ('run_cmd') is disabled by security policy.",
                code="E3011",
                file=file_fn(),
                hint="Pass allow_process=True (or --allow-process) only for trusted commands.",
            )
        if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
            raise ChisaRuntimeError(
                "run_cmd() requires a non-empty list of string arguments (shell=True is forbidden).",
                code="E3014",
                file=file_fn(),
            )
        res = subprocess.run(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=min(120.0, max(0.1, _num(timeout))),
        )
        return {"code": int(res.returncode), "stdout": res.stdout, "stderr": res.stderr}

    def _db_open(path: Any = ":memory:") -> int:
        raw = str(path)
        if raw == ":memory:":
            conn = sqlite3.connect(":memory:")
        else:
            fp = _p(raw)
            fp.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(fp))
        conn.row_factory = sqlite3.Row
        db_id = handles["next_db"]
        handles["next_db"] += 1
        handles["dbs"][db_id] = conn
        return db_id

    def _db_exec(db_id: Any, sql: Any, params: Any = None) -> int:
        conn = handles["dbs"].get(int(db_id))
        if conn is None:
            raise ChisaRuntimeError(f"Database handle {db_id} is closed or invalid.", code="E3015", file=file_fn())
        bind = tuple(params) if isinstance(params, list) else ()
        cur = conn.execute(str(sql), bind)
        conn.commit()
        return int(cur.rowcount if cur.rowcount is not None else 0)

    def _db_query(db_id: Any, sql: Any, params: Any = None) -> list[dict[str, Any]]:
        conn = handles["dbs"].get(int(db_id))
        if conn is None:
            raise ChisaRuntimeError(f"Database handle {db_id} is closed or invalid.", code="E3015", file=file_fn())
        bind = tuple(params) if isinstance(params, list) else ()
        cur = conn.execute(str(sql), bind)
        return [dict(row) for row in cur.fetchall()]

    def _db_close(db_id: Any) -> bool:
        conn = handles["dbs"].pop(int(db_id), None)
        if conn is None:
            return False
        conn.close()
        return True

    def _get_pool() -> ThreadPoolExecutor:
        if handles["pool"] is None:
            handles["pool"] = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chisa-task")
        return handles["pool"]

    def _spawn(fn: Any, args: Any = None) -> int:
        if policy.sandbox:
            raise ChisaRuntimeError("spawn() is disabled in sandbox mode.", code="E3011", file=file_fn())
        call_args = list(args) if isinstance(args, list) else []
        fut = _get_pool().submit(lambda: call_fn(fn, call_args))
        tid = handles["next_task"]
        handles["next_task"] += 1
        handles["tasks"][tid] = fut
        return tid

    def _await_task(tid: Any, timeout: Any = 30) -> Any:
        fut = handles["tasks"].pop(int(tid), None)
        if fut is None:
            raise ChisaRuntimeError(f"Task handle {tid} is invalid or already awaited.", code="E3016", file=file_fn())
        return fut.result(timeout=min(120.0, max(0.1, _num(timeout))))

    def _await_all(tids: Any, timeout: Any = 30) -> list[Any]:
        return [_await_task(t, timeout) for t in tids]

    builtins: dict[str, Callable[..., Any]] = {
        "list_dir": _list_dir,
        "make_dir": _make_dir,
        "remove_file": _remove_file,
        "is_file": _is_file,
        "is_dir": _is_dir,
        "path_join": _path_join,
        "path_dir": lambda p: str(Path(str(p)).parent).replace("\\", "/"),
        "path_base": lambda p: Path(str(p)).name,
        "path_ext": lambda p: Path(str(p)).suffix,
        "time_ms": lambda: int(time.time() * 1000),
        "parse_iso": _parse_iso,
        "http_request": _http_request,
        "http_post": _http_post,
        "log_info": lambda msg, fields=None: _log("info", msg, fields),
        "log_warn": lambda msg, fields=None: _log("warn", msg, fields),
        "log_error": lambda msg, fields=None: _log("error", msg, fields),
        "run_cmd": _run_cmd,
        "db_open": _db_open,
        "db_exec": _db_exec,
        "db_query": _db_query,
        "db_close": _db_close,
        "spawn": _spawn,
        "await_task": _await_task,
        "await_all": _await_all,
    }
    return builtins, handles


EXT_SIGNATURES: dict[str, str] = {
    "list_dir": 'list_dir(path = ".") -> list[str]',
    "make_dir": "make_dir(path) -> bool",
    "remove_file": "remove_file(path) -> bool",
    "is_file": "is_file(path) -> bool",
    "is_dir": "is_dir(path) -> bool",
    "path_join": "path_join(...parts) -> str",
    "path_dir": "path_dir(path) -> str",
    "path_base": "path_base(path) -> str",
    "path_ext": "path_ext(path) -> str",
    "time_ms": "time_ms() -> int",
    "parse_iso": "parse_iso(iso_str) -> float",
    "http_request": "http_request(method, url, body = null, headers = null, timeout = 15) -> map",
    "http_post": "http_post(url, body = \"\", headers = null, timeout = 15) -> str",
    "log_info": "log_info(msg, fields = null) -> null",
    "log_warn": "log_warn(msg, fields = null) -> null",
    "log_error": "log_error(msg, fields = null) -> null",
    "run_cmd": "run_cmd(argv, timeout = 15) -> map",
    "db_open": 'db_open(path = ":memory:") -> int',
    "db_exec": "db_exec(db_id, sql, params = null) -> int",
    "db_query": "db_query(db_id, sql, params = null) -> list[map]",
    "db_close": "db_close(db_id) -> bool",
    "spawn": "spawn(fn, args = null) -> int",
    "await_task": "await_task(task_id, timeout = 30) -> any",
    "await_all": "await_all(task_ids, timeout = 30) -> list",
}

EXT_ARITY: dict[str, tuple[int, int | None]] = {
    "list_dir": (0, 1),
    "make_dir": (1, 1),
    "remove_file": (1, 1),
    "is_file": (1, 1),
    "is_dir": (1, 1),
    "path_join": (1, None),
    "path_dir": (1, 1),
    "path_base": (1, 1),
    "path_ext": (1, 1),
    "time_ms": (0, 0),
    "parse_iso": (1, 1),
    "http_request": (2, 5),
    "http_post": (1, 4),
    "log_info": (1, 2),
    "log_warn": (1, 2),
    "log_error": (1, 2),
    "run_cmd": (1, 2),
    "db_open": (0, 1),
    "db_exec": (2, 3),
    "db_query": (2, 3),
    "db_close": (1, 1),
    "spawn": (1, 2),
    "await_task": (1, 2),
    "await_all": (1, 2),
}

EXT_SANDBOX_BLOCKED: frozenset[str] = frozenset({
    "list_dir",
    "make_dir",
    "remove_file",
    "is_file",
    "is_dir",
    "http_request",
    "http_post",
    "run_cmd",
    "db_open",
    "db_exec",
    "db_query",
    "db_close",
    "spawn",
    "await_task",
    "await_all",
})
