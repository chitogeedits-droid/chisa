"""Python 3 transpiler for Chisa with a self-contained runtime prelude."""

from __future__ import annotations

import json
import keyword

from . import ast_nodes as A
from .bundler import _iter_children, bundle_program, collect_called_names, has_loop_exit, has_nested_fn
from .optimizer import optimize_program
from .parser import parse_source


_EXT_NAMES = frozenset({
    "list_dir", "make_dir", "remove_file", "is_file", "is_dir",
    "path_join", "path_dir", "path_base", "path_ext", "time_ms", "parse_iso",
    "http_request", "http_post", "log_info", "log_warn", "log_error",
    "run_cmd", "db_open", "db_exec", "db_query", "db_close", "spawn", "await_task", "await_all",
})

_PY_EXT_PRELUDE = '''
import shutil as _shutil, sqlite3 as _sqlite3, subprocess as _subprocess
from concurrent.futures import ThreadPoolExecutor as _TPE
_ch_dbs, _ch_ndb, _ch_tasks, _ch_ntask, _ch_pool = {}, 1, {}, 1, None
def __c_log(lvl, msg, fields=None):
    ts = _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _sys.stderr.write((_json.dumps({"ts": ts, "level": lvl, "msg": _str(msg), **fields}, separators=(",", ":")) if isinstance(fields, _dict) else f"[{ts}] {lvl.upper()}: {msg}") + "\\n")
def __c_piso(s):
    t = _str(s).strip()
    if t.endswith("Z"): t = t[:-1] + "+00:00"
    d = _dt.datetime.fromisoformat(t)
    return (d.replace(tzinfo=_dt.timezone.utc) if d.tzinfo is None else d).timestamp()
def __c_hreq(method, url, body=None, headers=None, timeout=15):
    u = _str(url).strip()
    if not (u.startswith("http://") or u.startswith("https://")): raise ValueError("Only http:// and https:// URLs permitted.")
    h = {_str(k): _str(v) for k, v in headers.items()} if isinstance(headers, _dict) else {}
    data = None if body is None else (_json.dumps(body).encode("utf-8") if isinstance(body, (_dict, _list)) else _str(body).encode("utf-8"))
    if isinstance(body, (_dict, _list)): h.setdefault("Content-Type", "application/json")
    req = _urlreq.Request(u, data=data, headers=h, method=_str(method).upper())
    with _urlreq.urlopen(req, timeout=_float(__c_num(timeout))) as r:
        return {"status": _int(r.status), "headers": {k.lower(): v for k, v in r.headers.items()}, "body": r.read(5242880).decode("utf-8", errors="replace")}
def __c_rcmd(argv, timeout=15):
    if not isinstance(argv, _list) or not argv or not all(isinstance(a, _str) for a in argv): raise ValueError("run_cmd() requires non-empty list of strings.")
    r = _subprocess.run(argv, shell=False, capture_output=True, text=True, timeout=_float(__c_num(timeout)))
    return {"code": _int(r.returncode), "stdout": r.stdout, "stderr": r.stderr}
def __c_dbo(p=":memory:"):
    global _ch_ndb
    c = _sqlite3.connect(_str(p)); c.row_factory = _sqlite3.Row
    i = _ch_ndb; _ch_ndb += 1; _ch_dbs[i] = c; return i
def __c_dbe(i, sql, params=None):
    c = _ch_dbs[_int(i)]; cur = c.execute(_str(sql), tuple(params) if isinstance(params, _list) else ()); c.commit(); return _int(cur.rowcount)
def __c_dbq(i, sql, params=None):
    return [_dict(r) for r in _ch_dbs[_int(i)].execute(_str(sql), tuple(params) if isinstance(params, _list) else ()).fetchall()]
def __c_dbc(i):
    c = _ch_dbs.pop(_int(i), None)
    if c is None: return False
    c.close(); return True
def __c_sp(fn, args=None):
    global _ch_pool, _ch_ntask
    if _ch_pool is None: _ch_pool = _TPE(max_workers=4)
    tid = _ch_ntask; _ch_ntask += 1; _ch_tasks[tid] = _ch_pool.submit(fn, *(args or [])); return tid
globals().update({
    "list_dir": lambda p=".": _sorted(e.name for e in _pathlib.Path(_str(p)).iterdir()),
    "make_dir": lambda p: (_pathlib.Path(_str(p)).mkdir(parents=True, exist_ok=True), True)[1],
    "remove_file": lambda p: (_shutil.rmtree(p) if _pathlib.Path(_str(p)).is_dir() else _pathlib.Path(_str(p)).unlink(missing_ok=True), True)[1],
    "is_file": lambda p: _pathlib.Path(_str(p)).is_file(),
    "is_dir": lambda p: _pathlib.Path(_str(p)).is_dir(),
    "path_join": lambda *ps: _str(_pathlib.Path(*[_str(x) for x in ps])).replace("\\\\", "/"),
    "path_dir": lambda p: _str(_pathlib.Path(_str(p)).parent).replace("\\\\", "/"),
    "path_base": lambda p: _pathlib.Path(_str(p)).name,
    "path_ext": lambda p: _pathlib.Path(_str(p)).suffix,
    "time_ms": lambda: _int(_time.time() * 1000),
    "parse_iso": __c_piso,
    "http_request": __c_hreq,
    "http_post": lambda u, b="", h=None, t=15: __c_hreq("POST", u, b, h, t)["body"],
    "log_info": lambda m, f=None: __c_log("info", m, f),
    "log_warn": lambda m, f=None: __c_log("warn", m, f),
    "log_error": lambda m, f=None: __c_log("error", m, f),
    "run_cmd": __c_rcmd,
    "db_open": __c_dbo, "db_exec": __c_dbe, "db_query": __c_dbq, "db_close": __c_dbc,
    "spawn": __c_sp,
    "await_task": lambda tid, t=30: _ch_tasks.pop(_int(tid)).result(timeout=_float(__c_num(t))),
    "await_all": lambda tids, t=30: [_ch_tasks.pop(_int(x)).result(timeout=_float(__c_num(t))) for x in tids],
})
'''

_ML_NAMES = frozenset({
    "ml_backend", "set_backend", "seed", "shuffle", "batch", "tensor", "zeros", "ones", "randn",
    "shape", "check_shape", "assert_finite", "transpose", "matmul", "t_add", "t_sub",
    "t_mul", "relu", "sigmoid", "softmax", "dot", "norm", "l2_normalize", "cosine_sim",
    "standardize", "mean", "argmax", "mse_loss", "accuracy", "train_linear", "train_mlp",
    "train_mlp_adam", "train_test_split", "one_hot", "cross_entropy_loss",
    "predict_mlp", "save_model", "load_model",
})

_PY_PRELUDE = '''# Generated by Chisa (target: python)
import datetime as _dt, json as _json, math as _math, os as _os, pathlib as _pathlib, re as _re, sys as _sys, time as _time, urllib.request as _urlreq
_str, _int, _float, _bool, _list, _dict = str, int, float, bool, list, dict
_len, _sum, _min, _max, _round, _abs, _input, _range, _sorted, _enumerate, _zip = len, sum, min, max, round, abs, input, range, sorted, enumerate, zip

def __c_truthy(v):
    if v is None or v is False: return False
    if isinstance(v, (_int, _float)) and v == 0: return False
    if isinstance(v, (_str, _list, _dict)) and _len(v) == 0: return False
    return True

def __c_fmt(v):
    if v is None: return "null"
    if isinstance(v, _bool): return "true" if v else "false"
    if isinstance(v, _float):
        if _math.isfinite(v) and v.is_integer() and _abs(v) < 1e15:
            return _str(_int(v))
        return repr(v)
    if isinstance(v, _int): return _str(v)
    if isinstance(v, _str): return v
    if isinstance(v, _list):
        return "[" + ", ".join(_json.dumps(x, ensure_ascii=False) if isinstance(x, _str) else __c_fmt(x) for x in v) + "]"
    if isinstance(v, _dict):
        return "{" + ", ".join(f"{_json.dumps(_str(k), ensure_ascii=False)}: {_json.dumps(x, ensure_ascii=False) if isinstance(x, _str) else __c_fmt(x)}" for k, x in v.items()) + "}"
    if hasattr(v, "to_list") and hasattr(v, "shape"):
        return __c_fmt(v.to_list())
    if callable(v): return "<fn>"
    return _str(v)

def __c_add(a, b):
    if isinstance(a, _str) or isinstance(b, _str): return __c_fmt(a) + __c_fmt(b)
    return a + b

def __c_div(a, b):
    if b == 0: raise ZeroDivisionError("Division by zero.")
    r = a / b
    return _int(r) if isinstance(r, _float) and r.is_integer() else r

def __c_in(a, b):
    return (_str(a) in b or a in b) if isinstance(b, _dict) else (a in b)

def __c_get(o, k):
    if isinstance(o, _dict): return o.get(_str(k), o.get(k))
    return o[_int(k)]

def __c_set(o, k, v):
    if isinstance(o, _dict): o[_str(k)] = v
    else: o[_int(k)] = v
    return v

def __c_num(x):
    if isinstance(x, _bool): return 1 if x else 0
    if isinstance(x, (_int, _float)): return x
    s = _str(x).strip()
    return _float(s) if any(c in s for c in (".", "e", "E")) else _int(s)

def __c_type(v):
    if v is None: return "null"
    if isinstance(v, _bool): return "bool"
    if isinstance(v, _int): return "int"
    if isinstance(v, _float): return "float"
    if isinstance(v, _str): return "str"
    if isinstance(v, _list): return "list"
    if isinstance(v, _dict): return "map"
    if callable(v): return "fn"
    return type(v).__name__

def __c_say(*vals): _sys.stdout.write(" ".join(__c_fmt(v) for v in vals) + "\\n")
def __c_push(lst, v): lst.append(v); return lst
def __c_pop(lst): return lst.pop()
def __c_keys(m): return _list(m.keys())
def __c_values(m): return _list(m.values())
def __c_range(*a):
    if _len(a) == 1: return _list(_range(_int(a[0])))
    if _len(a) == 2: return _list(_range(_int(a[0]), _int(a[1])))
    return _list(_range(_int(a[0]), _int(a[1]), _int(a[2])))
def __c_reduce(xs, fn, init=None):
    it = iter(xs)
    acc = next(it) if (init is None and _len(xs) > 0) else init
    for x in it: acc = fn(acc, x)
    return acc
def __c_min(*a): return _min(a[0]) if (_len(a) == 1 and isinstance(a[0], _list)) else _min(a)
def __c_max(*a): return _max(a[0]) if (_len(a) == 1 and isinstance(a[0], _list)) else _max(a)
def __c_write_file(p, t):
    fp = _pathlib.Path(_str(p)); fp.parent.mkdir(parents=True, exist_ok=True); fp.write_text(_str(t), encoding="utf-8")
def __c_iso(ep=None):
    ts = _time.time() if ep is None else _float(__c_num(ep))
    return _dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def __c_unique(xs):
    out = []
    for x in xs:
        if x not in out: out.append(x)
    return out
def __c_flatten(xs):
    out = []
    for x in xs:
        if isinstance(x, _list): out.extend(x)
        else: out.append(x)
    return out
def __c_merge(a, b):
    out = _dict(a); out.update(b); return out
def __c_http_get(url, timeout=15):
    u = _str(url)
    if not (u.startswith("http://") or u.startswith("https://")): raise ValueError("http_get() only allows http:// or https:// URLs.")
    with _urlreq.urlopen(u, timeout=_float(__c_num(timeout))) as r: return r.read().decode("utf-8", errors="replace")

__C_BUILTINS = {
    "say": __c_say, "print": __c_say, "input": lambda p="": _input(_str(p)),
    "env": lambda k, d="": _os.environ.get(_str(k), _str(d)), "args": lambda: _list(_sys.argv[1:]),
    "exit": lambda c=0: _sys.exit(_int(c)), "type": __c_type, "str": __c_fmt, "num": __c_num,
    "int": lambda x: _int(__c_num(x)), "float": lambda x: _float(__c_num(x)), "bool": __c_truthy,
    "len": _len, "push": __c_push, "pop": __c_pop, "keys": __c_keys, "values": __c_values,
    "has": lambda c, k: __c_in(k, c), "range": __c_range, "map": lambda xs, fn: [fn(x) for x in xs],
    "filter": lambda xs, fn: [x for x in xs if __c_truthy(fn(x))], "reduce": __c_reduce,
    "sort": _sorted, "reverse": lambda x: x[::-1] if isinstance(x, _str) else _list(reversed(x)),
    "sum": _sum, "min": __c_min, "max": __c_max, "upper": lambda s: _str(s).upper(),
    "lower": lambda s: _str(s).lower(), "trim": lambda s: _str(s).strip(),
    "split": lambda s, sep=" ": (_list(_str(s)) if _str(sep) == "" else _str(s).split(_str(sep))),
    "join": lambda xs, sep="": _str(sep).join(__c_fmt(x) for x in xs),
    "replace": lambda s, a, b: _str(s).replace(_str(a), _str(b)),
    "contains": lambda c, x: x in c, "starts_with": lambda s, p: _str(s).startswith(_str(p)),
    "ends_with": lambda s, p: _str(s).endswith(_str(p)),
    "slice": lambda o, s, e=None: o[_int(s):(None if e is None else _int(e))],
    "to_json": lambda x: _json.dumps(x, separators=(",", ":"), ensure_ascii=False),
    "from_json": lambda s: _json.loads(_str(s)),
    "read_file": lambda p: _pathlib.Path(_str(p)).read_text(encoding="utf-8"),
    "write_file": __c_write_file, "exists": lambda p: _pathlib.Path(_str(p)).exists(),
    "abs": lambda x: _abs(__c_num(x)), "floor": lambda x: _math.floor(__c_num(x)),
    "ceil": lambda x: _math.ceil(__c_num(x)),
    "round": lambda x, d=0: _round(__c_num(x)) if _int(d) == 0 else _round(_float(__c_num(x)), _int(d)),
    "sqrt": lambda x: _math.sqrt(__c_num(x)), "now": _time.time, "sleep": lambda s: _time.sleep(_float(__c_num(s))),
    "iso_time": __c_iso,
    "regex_match": lambda p, t: _re.search(_str(p), _str(t)) is not None,
    "regex_find": lambda p, t: _re.findall(_str(p), _str(t)),
    "regex_replace": lambda p, r, t: _re.sub(_str(p), _str(r), _str(t)),
    "clamp": lambda x, lo, hi: _max(__c_num(lo), _min(__c_num(hi), __c_num(x))),
    "enumerate": lambda xs: [[i, v] for i, v in _enumerate(xs)],
    "zip": lambda a, b: [[x, y] for x, y in _zip(a, b)],
    "unique": __c_unique, "flatten": __c_flatten,
    "get": lambda m, k, d=None: m.get(_str(k), m.get(k, d)) if isinstance(m, _dict) else d,
    "merge": __c_merge, "http_get": __c_http_get,
}
globals().update(__C_BUILTINS)
'''

_PY_ML_PRELUDE = '''
import random as _random
try:
    import numpy as _np
except Exception:
    _np = None
_ch_rng = _random.Random(42)
class _ChTensor:
    __slots__ = ("data", "shape")
    def __init__(self, data, shape): self.data, self.shape = data, shape
    def to_list(self):
        if _len(self.shape) == 1: return _list(self.data)
        r, c = self.shape
        return [self.data[i * c:(i + 1) * c] for i in _range(r)]
def __c_mt(v):
    if isinstance(v, _ChTensor): return _ChTensor(_list(v.data), v.shape)
    if not v: return _ChTensor([], (0,))
    if isinstance(v[0], _list):
        r, c = _len(v), _len(v[0])
        return _ChTensor([_float(x) for row in v for x in row], (r, c))
    return _ChTensor([_float(x) for x in v], (_len(v),))
def __c_flat(v):
    if isinstance(v, _ChTensor): return v.data
    if v and isinstance(v[0], _list): return [_float(x) for row in v for x in row]
    return [_float(x) for x in v]
def __c_shp(*a):
    s = tuple(_int(x) for x in (a[0] if _len(a) == 1 and isinstance(a[0], _list) else a))
    sz = 1
    for d in s: sz *= d
    return s, sz
def __c_cs(v, exp):
    t = v if isinstance(v, _ChTensor) else __c_mt(v)
    e = [_int(x) for x in (exp if isinstance(exp, _list) else [exp])]
    if _list(t.shape) != e: raise ValueError(f"Shape mismatch: expected {e}, got {_list(t.shape)}.")
    return t
def __c_af(v, lbl="value"):
    vals = v.data if isinstance(v, _ChTensor) else ([v] if isinstance(v, (_int, _float)) else __c_flat(v))
    for x in vals:
        if not _math.isfinite(x): raise ValueError(f"Non-finite number detected in {lbl}.")
    return v
def __c_tr(v):
    t = v if isinstance(v, _ChTensor) else __c_mt(v)
    r, c = t.shape
    if _np is not None:
        a = _np.asarray(t.data, dtype=_np.float64).reshape(r, c).T
        return _ChTensor(a.ravel().tolist(), (c, r))
    out = [0.0] * (r * c)
    for i in _range(r):
        for j in _range(c): out[j * r + i] = t.data[i * c + j]
    return _ChTensor(out, (c, r))
def __c_mm(a_i, b_i):
    a = a_i if isinstance(a_i, _ChTensor) else __c_mt(a_i)
    b = b_i if isinstance(b_i, _ChTensor) else __c_mt(b_i)
    m, k1 = a.shape; k2, n = b.shape
    if k1 != k2: raise ValueError(f"matmul() shape mismatch: ({m}, {k1}) @ ({k2}, {n}).")
    if _np is not None:
        c = _np.asarray(a.data, dtype=_np.float64).reshape(m, k1) @ _np.asarray(b.data, dtype=_np.float64).reshape(k2, n)
        return _ChTensor(c.ravel().tolist(), (m, n))
    out = [0.0] * (m * n)
    for i in _range(m):
        for p in _range(k1):
            av = a.data[i * k1 + p]
            if av == 0.0: continue
            for j in _range(n): out[i * n + j] += av * b.data[p * n + j]
    return _ChTensor(out, (m, n))
def __c_el(a_i, b_i, op):
    a = a_i if isinstance(a_i, _ChTensor) else __c_mt(a_i)
    if isinstance(b_i, (_int, _float)) and not isinstance(b_i, _bool):
        s = _float(b_i)
        return _ChTensor([x + s if op == "+" else (x - s if op == "-" else x * s) for x in a.data], a.shape)
    b = b_i if isinstance(b_i, _ChTensor) else __c_mt(b_i)
    return _ChTensor([x + y if op == "+" else (x - y if op == "-" else x * y) for x, y in _zip(a.data, b.data)], a.shape)
def __c_sm(v):
    xs = __c_flat(v)
    if not xs: return []
    m = _max(xs); ex = [_math.exp(x - m) for x in xs]; s = _sum(ex)
    return [e / s for e in ex]
def __c_dot(a, b): return _sum(x * y for x, y in _zip(__c_flat(a), __c_flat(b)))
def __c_norm(a): return _math.sqrt(_sum(x * x for x in __c_flat(a)))
def __c_cos(a, b):
    na, nb = __c_norm(a), __c_norm(b)
    return 0.0 if (na == 0.0 or nb == 0.0) else __c_dot(a, b) / (na * nb)
def __c_tlin(xi, yi, lr=0.05, epochs=200):
    x = xi if isinstance(xi, _ChTensor) else __c_mt(xi)
    y = yi if isinstance(yi, _ChTensor) else __c_mt(yi)
    n, f = x.shape; o = 1 if _len(y.shape) == 1 else y.shape[1]; sc = 2.0 / (n * o); st = _float(lr); ep = _max(1, _int(epochs))
    if _np is not None:
        xa = _np.asarray(x.data, dtype=_np.float64).reshape(n, f); ya = _np.asarray(y.data, dtype=_np.float64).reshape(n, o)
        w = _np.zeros((f, o)); b = _np.zeros((1, o)); loss = 0.0
        for _ in _range(ep):
            e = (xa @ w + b) - ya; loss = _float(_np.mean(e * e))
            g = e * sc; w -= st * (xa.T @ g); b -= st * _np.sum(g, axis=0, keepdims=True)
        return {"loss": _round(loss, 8), "weights": w[:, 0].tolist() if o == 1 else w.tolist(), "bias": _float(b[0, 0]) if o == 1 else b[0].tolist(), "epochs": ep, "backend": "numpy"}
    w = [0.0] * (f * o); b = [0.0] * o; loss = 0.0
    for _ in _range(ep):
        dw = [0.0] * (f * o); db = [0.0] * o; sq = 0.0
        for i in _range(n):
            for k in _range(o):
                p = b[k] + _sum(x.data[i * f + j] * w[j * o + k] for j in _range(f))
                e = p - y.data[i * o + k]; sq += e * e; g = e * sc; db[k] += g
                for j in _range(f): dw[j * o + k] += g * x.data[i * f + j]
        loss = sq / (n * o)
        for j in _range(_len(w)): w[j] -= st * dw[j]
        for k in _range(o): b[k] -= st * db[k]
    return {"loss": _round(loss, 8), "weights": [w[j] for j in _range(f)] if o == 1 else [w[j * o:(j + 1) * o] for j in _range(f)], "bias": b[0] if o == 1 else b, "epochs": ep, "backend": "pure-python"}
def __c_std(xi):
    x = xi if isinstance(xi, _ChTensor) else __c_mt(xi)
    r, c = x.shape
    mu = [_sum(x.data[i * c + j] for i in _range(r)) / r for j in _range(c)]
    sd = [(_math.sqrt(_sum((x.data[i * c + j] - mu[j]) ** 2 for i in _range(r)) / r) or 1.0) for j in _range(c)]
    return {"data": _ChTensor([(x.data[i * c + j] - mu[j]) / sd[j] for i in _range(r) for j in _range(c)], (r, c)), "mean": mu, "std": sd}
def __c_tmlp(xi, yi, hidden=8, lr=0.05, epochs=300):
    x = xi if isinstance(xi, _ChTensor) else __c_mt(xi); y = yi if isinstance(yi, _ChTensor) else __c_mt(yi)
    n, f = x.shape; h = _max(1, _int(hidden)); o = 1 if _len(y.shape) == 1 else y.shape[1]; sc = 2.0 / (n * o); st = _float(lr); ep = _max(1, _int(epochs))
    w1_i = [[_ch_rng.gauss(0.0, _math.sqrt(2.0 / _max(1, f))) for _ in _range(h)] for _ in _range(f)]
    w2_i = [[_ch_rng.gauss(0.0, _math.sqrt(2.0 / _max(1, h))) for _ in _range(o)] for _ in _range(h)]
    if _np is not None:
        xa = _np.asarray(x.data, dtype=_np.float64).reshape(n, f); ya = _np.asarray(y.data, dtype=_np.float64).reshape(n, o)
        w1 = _np.asarray(w1_i, dtype=_np.float64); b1 = _np.zeros((1, h)); w2 = _np.asarray(w2_i, dtype=_np.float64); b2 = _np.zeros((1, o)); loss = 0.0
        for _ in _range(ep):
            z1 = xa @ w1 + b1; h1 = _np.maximum(z1, 0.0); e = (h1 @ w2 + b2) - ya; loss = _float(_np.mean(e * e)); do = e * sc
            w2 -= st * (h1.T @ do); b2 -= st * _np.sum(do, axis=0, keepdims=True)
            dh = (do @ w2.T) * (z1 > 0.0); w1 -= st * (xa.T @ dh); b1 -= st * _np.sum(dh, axis=0, keepdims=True)
        return {"loss": _round(loss, 8), "w1": w1.tolist(), "b1": b1[0].tolist(), "w2": w2.tolist(), "b2": b2[0].tolist(), "hidden": h, "epochs": ep, "backend": "numpy"}
    w1 = [v for r in w1_i for v in r]; b1 = [0.0] * h; w2 = [v for r in w2_i for v in r]; b2 = [0.0] * o; loss = 0.0
    for _ in _range(ep):
        dw1 = [0.0] * (f * h); db1 = [0.0] * h; dw2 = [0.0] * (h * o); db2 = [0.0] * o; sq = 0.0
        for i in _range(n):
            z1 = [b1[j] + _sum(x.data[i * f + ff] * w1[ff * h + j] for ff in _range(f)) for j in _range(h)]
            h1 = [z if z > 0.0 else 0.0 for z in z1]; d = [0.0] * o
            for k in _range(o):
                e = (b2[k] + _sum(h1[j] * w2[j * o + k] for j in _range(h))) - y.data[i * o + k]; sq += e * e; d[k] = e * sc; db2[k] += d[k]
                for j in _range(h): dw2[j * o + k] += d[k] * h1[j]
            for j in _range(h):
                if z1[j] > 0.0:
                    dh = _sum(d[k] * w2[j * o + k] for k in _range(o)); db1[j] += dh
                    for ff in _range(f): dw1[ff * h + j] += dh * x.data[i * f + ff]
        loss = sq / (n * o)
        for j in _range(_len(w1)): w1[j] -= st * dw1[j]
        for j in _range(h): b1[j] -= st * db1[j]
        for j in _range(_len(w2)): w2[j] -= st * dw2[j]
        for k in _range(o): b2[k] -= st * db2[k]
    return {"loss": _round(loss, 8), "w1": [w1[ff * h:(ff + 1) * h] for ff in _range(f)], "b1": b1, "w2": [w2[j * o:(j + 1) * o] for j in _range(h)], "b2": b2, "hidden": h, "epochs": ep, "backend": "pure-python"}
def __c_pmlp(m, xi):
    x = xi if isinstance(xi, _ChTensor) else __c_mt(xi); single = _len(x.shape) == 1; rows = [x.data] if single else x.to_list()
    w1, b1, w2, b2 = m["w1"], m["b1"], m["w2"], m["b2"]; h, o = _len(b1), _len(b2)
    out = []
    for r in rows:
        h1 = [_max(0.0, b1[j] + _sum(r[ff] * w1[ff][j] for ff in _range(_len(r)))) for j in _range(h)]
        orow = [b2[k] + _sum(h1[j] * w2[j][k] for j in _range(h)) for k in _range(o)]
        out.append(orow[0] if o == 1 else orow)
    return out[0] if single else out
def __c_acc(p, t):
    a, b = __c_flat(p), __c_flat(t)
    return (_sum(1 for x, y in _zip(a, b) if ((1 if x >= 0.5 else 0) == (1 if y >= 0.5 else 0) if y in (0.0, 1.0) else _round(x) == _round(y))) / _len(a)) if a else 0.0
def __c_tts(xi, yi, ratio=0.2):
    xr = xi.to_list() if isinstance(xi, _ChTensor) else _list(xi)
    yr = yi.to_list() if isinstance(yi, _ChTensor) else _list(yi)
    idxs = _list(_range(_len(xr))); _ch_rng.shuffle(idxs); nt = _max(1, _int(_round(_len(xr) * _float(ratio))))
    te, tr = idxs[:nt], idxs[nt:]
    return {"x_train": [xr[i] for i in tr], "y_train": [yr[i] for i in tr], "x_test": [xr[i] for i in te], "y_test": [yr[i] for i in te]}
def __c_oh(labels, k):
    nc = _int(k); out = []
    for l in labels:
        r = [0.0] * nc; r[_int(l)] = 1.0; out.append(r)
    return out
def __c_cel(probs, targets):
    pr = probs.to_list() if isinstance(probs, _ChTensor) else _list(probs)
    tr = targets.to_list() if isinstance(targets, _ChTensor) else _list(targets)
    if pr and not isinstance(pr[0], _list): pr = [pr]
    if tr and not isinstance(tr[0], _list): tr = [tr]
    tot = 0.0
    for p, t in _zip(pr, tr):
        for pi, ti in _zip(p, t):
            if _float(ti) != 0.0: tot -= _float(ti) * _math.log(_max(1e-12, _min(1.0, _float(pi))))
    return __c_af(tot / _max(1, _len(pr)), "cross_entropy_loss")
def __c_tmlp_adam(xi, yi, hidden=16, lr=0.01, epochs=300):
    x = xi if isinstance(xi, _ChTensor) else __c_mt(xi); y = yi if isinstance(yi, _ChTensor) else __c_mt(yi)
    n, f = x.shape; h = _max(1, _int(hidden)); o = 1 if _len(y.shape) == 1 else y.shape[1]; sc = 2.0 / (n * o); st = _float(lr); ep = _max(1, _int(epochs))
    w1_i = [[_ch_rng.gauss(0.0, _math.sqrt(2.0 / _max(1, f))) for _ in _range(h)] for _ in _range(f)]
    w2_i = [[_ch_rng.gauss(0.0, _math.sqrt(2.0 / _max(1, h))) for _ in _range(o)] for _ in _range(h)]
    if _np is not None:
        xa = _np.asarray(x.data, dtype=_np.float64).reshape(n, f); ya = _np.asarray(y.data, dtype=_np.float64).reshape(n, o)
        ps = [_np.asarray(w1_i, dtype=_np.float64), _np.zeros((1, h)), _np.asarray(w2_i, dtype=_np.float64), _np.zeros((1, o))]
        ms = [_np.zeros_like(p) for p in ps]; vs = [_np.zeros_like(p) for p in ps]; loss = 0.0
        for ts in _range(1, ep + 1):
            w1, b1, w2, b2 = ps; z1 = xa @ w1 + b1; h1 = _np.maximum(z1, 0.0); e = (h1 @ w2 + b2) - ya; loss = _float(_np.mean(e * e))
            do = e * sc; dw2 = h1.T @ do; db2 = _np.sum(do, axis=0, keepdims=True); dh = (do @ w2.T) * (z1 > 0.0); dw1 = xa.T @ dh; db1 = _np.sum(dh, axis=0, keepdims=True)
            for idx, g in _enumerate((dw1, db1, dw2, db2)):
                ms[idx] = 0.9 * ms[idx] + 0.1 * g; vs[idx] = 0.999 * vs[idx] + 0.001 * (g * g)
                ps[idx] -= st * (ms[idx] / (1.0 - 0.9 ** ts)) / (_np.sqrt(vs[idx] / (1.0 - 0.999 ** ts)) + 1e-8)
        return {"loss": _round(loss, 8), "w1": ps[0].tolist(), "b1": ps[1][0].tolist(), "w2": ps[2].tolist(), "b2": ps[3][0].tolist(), "hidden": h, "epochs": ep, "optimizer": "adam", "backend": "numpy"}
    return __c_tmlp(xi, yi, hidden, lr, epochs)
globals().update({
    "ml_backend": lambda: "numpy" if _np is not None else "pure-python",
    "seed": lambda n: _ch_rng.seed(_int(n)),
    "shuffle": lambda xs: (lambda c: (_ch_rng.shuffle(c), c)[1])(_list(xs)),
    "batch": lambda xs, sz: [xs[i:i + _int(sz)] for i in _range(0, _len(xs), _int(sz))],
    "tensor": __c_mt, "zeros": lambda *a: (lambda s, sz: _ChTensor([0.0] * sz, s))(*__c_shp(*a)),
    "ones": lambda *a: (lambda s, sz: _ChTensor([1.0] * sz, s))(*__c_shp(*a)),
    "randn": lambda shp, sc=0.1: (lambda s, sz: _ChTensor([_ch_rng.gauss(0.0, _float(sc)) for _ in _range(sz)], s))(*__c_shp(shp)),
    "shape": lambda v: _list((v if isinstance(v, _ChTensor) else __c_mt(v)).shape),
    "check_shape": __c_cs, "assert_finite": __c_af, "transpose": __c_tr, "matmul": __c_mm,
    "t_add": lambda a, b: __c_el(a, b, "+"), "t_sub": lambda a, b: __c_el(a, b, "-"), "t_mul": lambda a, b: __c_el(a, b, "*"),
    "relu": lambda v: (lambda t: _ChTensor([x if x > 0.0 else 0.0 for x in t.data], t.shape))(v if isinstance(v, _ChTensor) else __c_mt(v)),
    "sigmoid": lambda v: (1.0 / (1.0 + _math.exp(-_max(-60.0, _min(60.0, _float(v)))))) if isinstance(v, (_int, _float)) else (lambda t: _ChTensor([1.0 / (1.0 + _math.exp(-_max(-60.0, _min(60.0, x)))) for x in t.data], t.shape))(v if isinstance(v, _ChTensor) else __c_mt(v)),
    "softmax": __c_sm, "dot": __c_dot, "norm": __c_norm,
    "l2_normalize": lambda a: (lambda xs, n: [0.0] * _len(xs) if n == 0.0 else [x / n for x in xs])(__c_flat(a), __c_norm(a)),
    "cosine_sim": __c_cos, "mean": lambda v: (lambda xs: _sum(xs) / _len(xs))(__c_flat(v)),
    "argmax": lambda v: (lambda xs: _max(_range(_len(xs)), key=lambda i: xs[i]))(__c_flat(v)),
    "mse_loss": lambda p, t: __c_af(_sum((a - b) ** 2 for a, b in _zip(__c_flat(p), __c_flat(t))) / _len(__c_flat(p)), "mse_loss"),
    "train_linear": __c_tlin,
    "set_backend": lambda n: "numpy" if (n in ("auto", "numpy") and _np is not None) else "pure-python",
    "standardize": __c_std, "train_mlp": __c_tmlp, "predict_mlp": __c_pmlp,
    "train_mlp_adam": __c_tmlp_adam,
    "train_test_split": __c_tts,
    "one_hot": __c_oh,
    "cross_entropy_loss": __c_cel,
    "accuracy": __c_acc, "save_model": lambda m, p: (__c_write_file(p, _json.dumps(m, separators=(",", ":"))), _str(p))[1],
    "load_model": lambda p: _json.loads(_pathlib.Path(_str(p)).read_text(encoding="utf-8")),
})
'''


def collect_shadowed_names(prog: A.Program) -> set[str]:
    """Collect every identifier bound anywhere in the AST (prevents unsound builtin fusion)."""
    shadowed: set[str] = set()
    stack: list[A.Node] = list(prog.body)
    while stack:
        n = stack.pop()
        if isinstance(n, A.LetStmt):
            shadowed.add(n.name)
        elif isinstance(n, A.FnDecl):
            shadowed.add(n.name)
            for p in n.params:
                shadowed.add(p.name)
        elif isinstance(n, A.FnExpr):
            for p in n.params:
                shadowed.add(p.name)
        elif isinstance(n, A.StructDecl):
            shadowed.add(n.name)
            for m in n.methods:
                for p in m.params:
                    shadowed.add(p.name)
        elif isinstance(n, A.ForStmt):
            shadowed.add(n.var)
        elif isinstance(n, A.TryStmt) and n.catch_name:
            shadowed.add(n.catch_name)
        elif isinstance(n, A.UseStmt):
            if n.alias:
                shadowed.add(n.alias)
            else:
                # Wildcard import can bind arbitrary names, disable fusion conservatively.
                shadowed.update(("sum", "map", "filter"))
        stack.extend(_iter_children(n))
    return shadowed


class PythonCodegen:
    def __init__(self, file: str = "<stdin>", *, shadowed: set[str] | None = None) -> None:
        self.file = file
        self._tmp = 0
        self._hoisted: list[str] = []
        self.line_map: dict[int, int] = {}
        self._emit_line = 0
        self._shadowed: set[str] = set(shadowed or ())

    def _fresh(self, prefix: str = "_ch_t") -> str:
        self._tmp += 1
        return f"{prefix}_{self._tmp}"

    def _id(self, name: str) -> str:
        if keyword.iskeyword(name) or name.startswith("__c_") or name in ("__C_BUILTINS",):
            return f"_ch_{name}"
        return name

    def generate(self, prog: A.Program) -> str:
        self._shadowed.update(collect_shadowed_names(prog))
        used = collect_called_names(prog)
        lines: list[str] = [_PY_PRELUDE.rstrip()]
        if used & _EXT_NAMES:
            lines.append(_PY_EXT_PRELUDE.rstrip())
        if used & _ML_NAMES:
            lines.append(_PY_ML_PRELUDE.rstrip())
        lines.append("")
        for s in prog.body:
            lines.extend(self._stmt(s, 0))
        return "\n".join(lines).rstrip() + "\n"

    def _emit_hoisted(self, depth: int) -> list[str]:
        if not self._hoisted:
            return []
        pad = "    " * depth
        out = [pad + ln if ln else "" for ln in self._hoisted]
        self._hoisted.clear()
        return out

    def _stmt(self, node: A.Node, depth: int) -> list[str]:
        pad = "    " * depth
        if isinstance(node, A.LetStmt):
            val_s = self._expr(node.value, depth)
            pre = self._emit_hoisted(depth)
            return [*pre, f"{pad}{self._id(node.name)} = {val_s}"]
        if isinstance(node, A.AssignStmt):
            val_s = self._expr(node.value, depth)
            pre = self._emit_hoisted(depth)
            tgt = node.target
            if isinstance(tgt, A.Ident):
                nm = self._id(tgt.name)
                if node.op == "/=":
                    return [*pre, f"{pad}{nm} = __c_div({nm}, {val_s})"]
                return [*pre, f"{pad}{nm} {node.op} {val_s}"]
            if isinstance(tgt, A.IndexExpr):
                obj_s = self._expr(tgt.obj, depth)
                idx_s = self._expr(tgt.index, depth)
                pre.extend(self._emit_hoisted(depth))
                if node.op == "=":
                    return [*pre, f"{pad}__c_set({obj_s}, {idx_s}, {val_s})"]
                op_fn = f"__c_div(__c_get({obj_s}, {idx_s}), {val_s})" if node.op == "/=" else f"__c_get({obj_s}, {idx_s}) {node.op[0]} {val_s}"
                return [*pre, f"{pad}__c_set({obj_s}, {idx_s}, {op_fn})"]
            if isinstance(tgt, A.MemberExpr):
                obj_s = self._expr(tgt.obj, depth)
                pre.extend(self._emit_hoisted(depth))
                k = json.dumps(tgt.name)
                if node.op == "=":
                    return [*pre, f"{pad}__c_set({obj_s}, {k}, {val_s})"]
                op_fn = f"__c_div(__c_get({obj_s}, {k}), {val_s})" if node.op == "/=" else f"__c_get({obj_s}, {k}) {node.op[0]} {val_s}"
                return [*pre, f"{pad}__c_set({obj_s}, {k}, {op_fn})"]
            return [*pre]
        if isinstance(node, A.ExprStmt):
            ex_s = self._expr(node.expr, depth)
            pre = self._emit_hoisted(depth)
            return [*pre, f"{pad}{ex_s}"]
        if isinstance(node, A.FnDecl):
            params = self._params(node.params, depth)
            pre = self._emit_hoisted(depth)
            out = [*pre, f"{pad}def {self._id(node.name)}({params}):"]
            body_lines = self._block(node.body, depth + 1)
            out.extend(body_lines)
            return out
        if isinstance(node, A.ReturnStmt):
            if node.value is None:
                return [f"{pad}return None"]
            val_s = self._expr(node.value, depth)
            pre = self._emit_hoisted(depth)
            return [*pre, f"{pad}return {val_s}"]
        if isinstance(node, A.IfStmt):
            out: list[str] = []
            for i, br in enumerate(node.branches):
                cs = self._expr(br.cond, depth)
                out.extend(self._emit_hoisted(depth))
                kw = "if" if i == 0 else "elif"
                is_bool = isinstance(br.cond, A.BinaryExpr) and br.cond.op in ("==", "!=", "<", "<=", ">", ">=", "in")
                cond_s = cs if is_bool else f"__c_truthy({cs})"
                out.append(f"{pad}{kw} {cond_s}:")
                out.extend(self._block(br.body, depth + 1))
            if node.else_body:
                out.append(f"{pad}else:")
                out.extend(self._block(node.else_body, depth + 1))
            return out
        if isinstance(node, A.ForStmt):
            # Capture per-iteration loop variable cleanly when a nested closure appears in the body.
            has_clos = has_nested_fn(node.body) and not has_loop_exit(node.body)
            lv = self._id(node.var)
            if isinstance(node.iterable, A.RangeExpr):
                rs = self._expr(node.iterable.start, depth)
                re_s = self._expr(node.iterable.end, depth)
                pre = self._emit_hoisted(depth)
                end_expr = f"_int({re_s}) + 1" if node.iterable.inclusive else f"_int({re_s})"
                iter_expr = f"_range(_int({rs}), {end_expr})"
            else:
                it_s = self._expr(node.iterable, depth)
                pre = self._emit_hoisted(depth)
                tmp = self._fresh("_ch_it")
                pre.append(f"{pad}{tmp} = {it_s}")
                iter_expr = f"({tmp}.keys() if isinstance({tmp}, _dict) else {tmp})"
            if has_clos:
                lfn = self._fresh("_ch_loop")
                out = [*pre, f"{pad}def {lfn}({lv}):"]
                out.extend(self._block(node.body, depth + 1))
                out.append(f"{pad}for {lv} in {iter_expr}:")
                out.append(f"{pad}    {lfn}({lv})")
                return out
            out = [*pre, f"{pad}for {lv} in {iter_expr}:"]
            out.extend(self._block(node.body, depth + 1))
            return out
        if isinstance(node, A.WhileStmt):
            cs = self._expr(node.cond, depth)
            pre = self._emit_hoisted(depth)
            out = [*pre, f"{pad}while __c_truthy({cs}):"]
            out.extend(self._block(node.body, depth + 1))
            return out
        if isinstance(node, A.BreakStmt):
            return [f"{pad}break"]
        if isinstance(node, A.ContinueStmt):
            return [f"{pad}continue"]
        if isinstance(node, A.TryStmt):
            en = self._id(node.catch_name) if node.catch_name else self._fresh("_ch_err")
            out = [f"{pad}try:"]
            out.extend(self._block(node.body, depth + 1))
            out.append(f"{pad}except Exception as {en}:")
            out.append(f"{pad}    {en} = str({en})")
            out.extend(self._block(node.catch_body, depth + 1))
            return out
        if isinstance(node, A.ThrowStmt):
            vs = self._expr(node.value, depth)
            pre = self._emit_hoisted(depth)
            return [*pre, f"{pad}raise RuntimeError(__c_fmt({vs}))"]
        if isinstance(node, A.StructDecl):
            s_params = []
            for f in node.fields:
                fnm = self._id(f.name)
                s_params.append(f"{fnm}={self._expr(f.default, depth)}" if f.default is not None else fnm)
            pre = self._emit_hoisted(depth)
            out = [*pre, f"{pad}def {self._id(node.name)}({', '.join(s_params)}):"]
            entries = [f"'__type': {json.dumps(node.name)}"] + [f"{json.dumps(f.name)}: {self._id(f.name)}" for f in node.fields]
            out.append(f"{pad}    _ch_self = {{{', '.join(entries)}}}")
            for m in node.methods:
                m_params = m.params[1:] if (m.params and m.params[0].name == "self") else m.params
                m_fn = self._fresh("_ch_m")
                out.append(f"{pad}    def {m_fn}({self._params(m_params, depth + 1)}):")
                out.append(f"{pad}        _ch_self_ref = _ch_self")
                # Bind `self` cleanly via local alias.
                out.append(f"{pad}        self = _ch_self_ref")
                out.extend(self._block(m.body, depth + 2))
                out.append(f"{pad}    _ch_self[{json.dumps(m.name)}] = {m_fn}")
            out.append(f"{pad}    return _ch_self")
            return out
        return [f"{pad}pass"]

    def _block(self, stmts: list[A.Node], depth: int) -> list[str]:
        if not stmts:
            return ["    " * depth + "pass"]
        lines: list[str] = []
        for s in stmts:
            lines.extend(self._stmt(s, depth))
        return lines

    def _params(self, params: list[A.Param], depth: int) -> str:
        parts: list[str] = []
        for p in params:
            nm = self._id(p.name)
            if p.default is not None:
                parts.append(f"{nm}={self._expr(p.default, depth)}")
            else:
                parts.append(nm)
        return ", ".join(parts)

    def _expr(self, node: A.Node | None, depth: int) -> str:
        if node is None:
            return "None"
        if isinstance(node, A.Literal):
            if node.kind == "null":
                return "None"
            if node.kind == "bool":
                return "True" if node.value else "False"
            if node.kind == "str":
                return json.dumps(node.value, ensure_ascii=False)
            return repr(node.value)
        if isinstance(node, A.InterpString):
            chunks = []
            for is_expr, payload in node.parts:
                if not is_expr:
                    chunks.append(json.dumps(str(payload), ensure_ascii=False))
                else:
                    chunks.append(f"__c_fmt({self._expr(payload, depth)})")
            return "(" + " + ".join(chunks) + ")" if chunks else '""'
        if isinstance(node, A.Ident):
            return self._id(node.name)
        if isinstance(node, A.ListExpr):
            return "[" + ", ".join(self._expr(x, depth) for x in node.items) + "]"
        if isinstance(node, A.MapExpr):
            return "{" + ", ".join(f"{json.dumps(e.key, ensure_ascii=False)}: {self._expr(e.value, depth)}" for e in node.entries) + "}"
        if isinstance(node, A.RangeExpr):
            s = self._expr(node.start, depth)
            e = self._expr(node.end, depth)
            end_expr = f"_int({e}) + 1" if node.inclusive else f"_int({e})"
            return f"_list(_range(_int({s}), {end_expr}))"
        if isinstance(node, A.UnaryExpr):
            op = self._expr(node.operand, depth)
            if node.op == "not":
                return f"(not __c_truthy({op}))"
            return f"({node.op}{op})"
        if isinstance(node, A.BinaryExpr):
            ls = self._expr(node.left, depth)
            rs = self._expr(node.right, depth)
            if node.op == "and":
                t = self._fresh("_ch_a")
                return f"({rs} if __c_truthy({t} := {ls}) else {t})"
            if node.op == "or":
                t = self._fresh("_ch_o")
                return f"({t} if __c_truthy({t} := {ls}) else {rs})"
            if node.op == "+":
                def _proven_num(n: A.Node | None) -> bool:
                    return (
                        (isinstance(n, A.Literal) and n.kind in ("int", "float"))
                        or (isinstance(n, A.BinaryExpr) and n.op in ("-", "*", "%", "**"))
                    )
                if _proven_num(node.left) and _proven_num(node.right):
                    return f"({ls} + {rs})"
                return f"__c_add({ls}, {rs})"
            if node.op == "/":
                return f"__c_div({ls}, {rs})"
            if node.op == "in":
                return f"__c_in({ls}, {rs})"
            return f"({ls} {node.op} {rs})"
        if isinstance(node, A.CallExpr):
            # Fuse filter/map/sum pipelines ONLY when none of sum/map/filter are shadowed anywhere.
            can_fuse = not ({"sum", "map", "filter"} & self._shadowed)
            if can_fuse and isinstance(node.callee, A.Ident) and node.callee.name == "sum" and len(node.args) == 1:
                inner = node.args[0]
                if isinstance(inner, A.CallExpr) and isinstance(inner.callee, A.Ident) and inner.callee.name == "map" and len(inner.args) == 2:
                    m_src, m_fn = inner.args
                    if isinstance(m_fn, A.FnExpr) and m_fn.is_arrow and len(m_fn.params) == 1 and len(m_fn.body) == 1 and isinstance(m_fn.body[0], A.ReturnStmt):
                        mv = self._id(m_fn.params[0].name)
                        m_body = self._expr(m_fn.body[0].value, depth)
                        if isinstance(m_src, A.CallExpr) and isinstance(m_src.callee, A.Ident) and m_src.callee.name == "filter" and len(m_src.args) == 2:
                            f_src, f_fn = m_src.args
                            if isinstance(f_fn, A.FnExpr) and f_fn.is_arrow and len(f_fn.params) == 1 and len(f_fn.body) == 1 and isinstance(f_fn.body[0], A.ReturnStmt) and f_fn.params[0].name == m_fn.params[0].name:
                                f_cond = self._expr(f_fn.body[0].value, depth)
                                is_bool_cond = isinstance(f_fn.body[0].value, A.BinaryExpr) and f_fn.body[0].value.op in ("==", "!=", "<", "<=", ">", ">=", "in")
                                cond_s = f_cond if is_bool_cond else f"__c_truthy({f_cond})"
                                iter_s = (
                                    f"_range(_int({self._expr(f_src.start, depth)}), _int({self._expr(f_src.end, depth)}) + 1)"
                                    if isinstance(f_src, A.RangeExpr) and f_src.inclusive
                                    else (
                                        f"_range(_int({self._expr(f_src.start, depth)}), _int({self._expr(f_src.end, depth)}))"
                                        if isinstance(f_src, A.RangeExpr)
                                        else self._expr(f_src, depth)
                                    )
                                )
                                return f"_sum(({m_body}) for {mv} in {iter_s} if {cond_s})"
            return f"{self._expr(node.callee, depth)}({', '.join(self._expr(a, depth) for a in node.args)})"
        if isinstance(node, A.IndexExpr):
            return f"__c_get({self._expr(node.obj, depth)}, {self._expr(node.index, depth)})"
        if isinstance(node, A.MemberExpr):
            return f"__c_get({self._expr(node.obj, depth)}, {json.dumps(node.name)})"
        if isinstance(node, A.FnExpr):
            if node.is_arrow and len(node.body) == 1 and isinstance(node.body[0], A.ReturnStmt):
                return f"(lambda {self._params(node.params, depth)}: {self._expr(node.body[0].value, depth)})"
            fn_name = self._fresh("_ch_fn")
            sub = PythonCodegen(self.file, shadowed=self._shadowed)
            sub._tmp = self._tmp
            sub_lines = [f"def {fn_name}({sub._params(node.params, 0)}):"]
            sub_lines.extend(sub._block(node.body, 1))
            self._tmp = sub._tmp
            self._hoisted.extend(sub_lines)
            return fn_name
        if isinstance(node, A.MatchExpr):
            fn_name = self._fresh("_ch_match")
            sv = self._fresh("_ch_subj")
            sub = PythonCodegen(self.file, shadowed=self._shadowed)
            sub._tmp = self._tmp
            s_expr = sub._expr(node.subject, 1)
            lines = [f"def {fn_name}():", *sub._emit_hoisted(1), f"    {sv} = {s_expr}"]
            for i, c in enumerate(node.cases):
                if c.pattern is None:
                    lines.append("    else:" if i > 0 else "    if True:")
                else:
                    pat = sub._expr(c.pattern, 1)
                    kw = "if" if i == 0 else "elif"
                    lines.append(f"    {kw} {sv} == {pat}:")
                if c.is_expr:
                    lines.append(f"        return {sub._expr(c.body[0], 2)}")
                else:
                    lines.extend(sub._block(c.body, 2))
            lines.append("    return None")
            self._tmp = sub._tmp
            self._hoisted.extend(lines)
            return f"{fn_name}()"
        return "None"


def transpile_python(source: str, file: str = "<stdin>") -> str:
    prog = optimize_program(bundle_program(parse_source(source, file), file))
    return PythonCodegen(file).generate(prog)
