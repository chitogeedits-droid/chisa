"""Shared standard library implementations and metadata for Chisa."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable

from . import ml as _ml


def chisa_format(val: Any) -> str:
    """Format any Chisa value identically across interpreter, Python, and JS targets."""
    if val is None:
        return "null"
    if isinstance(val, _ml.Tensor):
        return chisa_format(val.to_list())
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, float):
        if math.isfinite(val) and val.is_integer() and abs(val) < 1e15:
            return str(int(val))
        return repr(val)
    if isinstance(val, int):
        return str(val)
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        return "[" + ", ".join(chisa_format(x) if not isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in val) + "]"
    if isinstance(val, dict):
        pairs = []
        for k, v in val.items():
            vs = json.dumps(v, ensure_ascii=False) if isinstance(v, str) else chisa_format(v)
            pairs.append(f"{json.dumps(str(k), ensure_ascii=False)}: {vs}")
        return "{" + ", ".join(pairs) + "}"
    if callable(val) or getattr(val, "_is_chisa_fn", False):
        return "<fn>"
    return str(val)


def chisa_is_truthy(val: Any) -> bool:
    if val is None or val is False:
        return False
    if isinstance(val, (int, float)) and val == 0:
        return False
    if isinstance(val, (str, list, dict)) and len(val) == 0:
        return False
    return True


def chisa_type(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "str"
    if isinstance(val, list):
        return "list"
    if isinstance(val, dict):
        return "map"
    if isinstance(val, _ml.Tensor):
        return "tensor"
    if callable(val) or getattr(val, "_is_chisa_fn", False):
        return "fn"
    return type(val).__name__


def matches_type_ann(val: Any, ann: str) -> bool:
    if ann == "any":
        return True
    if ann == "num":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if ann == "int":
        return isinstance(val, int) and not isinstance(val, bool)
    if ann == "float":
        return isinstance(val, float) or (isinstance(val, int) and not isinstance(val, bool))
    return chisa_type(val) == ann


def _num(x: Any) -> int | float:
    if isinstance(x, bool):
        return 1 if x else 0
    if isinstance(x, (int, float)):
        return x
    s = str(x).strip()
    try:
        v = float(s) if any(c in s for c in (".", "e", "E")) else int(s)
        return v
    except ValueError as exc:
        raise ValueError(f"Cannot convert {x!r} to num.") from exc


def _range(*args: Any) -> list[int]:
    if len(args) == 1:
        start, end, step = 0, int(args[0]), 1
    elif len(args) == 2:
        start, end, step = int(args[0]), int(args[1]), 1
    elif len(args) == 3:
        start, end, step = int(args[0]), int(args[1]), int(args[2])
    else:
        raise ValueError("range() expects 1, 2, or 3 arguments.")
    if step == 0:
        raise ValueError("range() step cannot be 0.")
    return list(range(start, end, step))


# Catalog used by checker, spec generator, and docs.
BUILTIN_SIGNATURES: dict[str, str] = {
    "say": "say(...values) -> null",
    "print": "print(...values) -> null",
    "input": "input(prompt = \"\") -> str",
    "env": "env(name, default = \"\") -> str",
    "args": "args() -> list",
    "exit": "exit(code = 0) -> null",
    "type": "type(value) -> str",
    "str": "str(value) -> str",
    "num": "num(value) -> num",
    "int": "int(value) -> int",
    "float": "float(value) -> float",
    "bool": "bool(value) -> bool",
    "len": "len(value) -> int",
    "push": "push(list, value) -> list",
    "pop": "pop(list) -> any",
    "keys": "keys(map) -> list",
    "values": "values(map) -> list",
    "has": "has(col, key) -> bool",
    "range": "range(end | start, end [, step]) -> list",
    "map": "map(list, fn) -> list",
    "filter": "filter(list, fn) -> list",
    "reduce": "reduce(list, fn, initial) -> any",
    "sort": "sort(list) -> list",
    "reverse": "reverse(list | str) -> list | str",
    "sum": "sum(list) -> num",
    "min": "min(...values | list) -> any",
    "max": "max(...values | list) -> any",
    "upper": "upper(str) -> str",
    "lower": "lower(str) -> str",
    "trim": "trim(str) -> str",
    "split": "split(str, sep = \" \") -> list",
    "join": "join(list, sep = \"\") -> str",
    "replace": "replace(str, old, new) -> str",
    "contains": "contains(str | list, item) -> bool",
    "starts_with": "starts_with(str, prefix) -> bool",
    "ends_with": "ends_with(str, suffix) -> bool",
    "slice": "slice(str | list, start, end = null) -> str | list",
    "to_json": "to_json(value) -> str",
    "from_json": "from_json(str) -> any",
    "read_file": "read_file(path) -> str",
    "write_file": "write_file(path, text) -> null",
    "exists": "exists(path) -> bool",
    "abs": "abs(num) -> num",
    "floor": "floor(num) -> int",
    "ceil": "ceil(num) -> int",
    "round": "round(num, digits = 0) -> num",
    "sqrt": "sqrt(num) -> float",
    "now": "now() -> float",
    "sleep": "sleep(seconds) -> null",
    # Deterministic AI / ML / Tensor primitives (zero dependencies)
    "seed": "seed(n) -> null",
    "shuffle": "shuffle(list) -> list",
    "batch": "batch(list, size) -> list",
    "tensor": "tensor(list) -> tensor",
    "zeros": "zeros(shape | rows, cols) -> tensor",
    "ones": "ones(shape | rows, cols) -> tensor",
    "randn": "randn(shape, scale = 0.1) -> tensor",
    "shape": "shape(tensor | list) -> list",
    "check_shape": "check_shape(tensor | list, expected_shape) -> tensor",
    "assert_finite": "assert_finite(value, label = \"value\") -> value",
    "transpose": "transpose(tensor2d) -> tensor",
    "matmul": "matmul(a, b) -> tensor",
    "t_add": "t_add(a, b) -> tensor",
    "t_sub": "t_sub(a, b) -> tensor",
    "t_mul": "t_mul(a, b) -> tensor",
    "relu": "relu(tensor | list) -> tensor",
    "sigmoid": "sigmoid(tensor | list | num) -> tensor | float",
    "softmax": "softmax(tensor | list) -> list",
    "dot": "dot(a, b) -> float",
    "norm": "norm(a) -> float",
    "cosine_sim": "cosine_sim(a, b) -> float",
    "mean": "mean(tensor | list) -> float",
    "argmax": "argmax(tensor | list) -> int",
    "mse_loss": "mse_loss(pred, target) -> float",
    "train_linear": "train_linear(X, y, lr = 0.05, epochs = 200) -> map",
}

BUILTIN_ARITY: dict[str, tuple[int, int | None]] = {
    "say": (0, None),
    "print": (0, None),
    "input": (0, 1),
    "env": (1, 2),
    "args": (0, 0),
    "exit": (0, 1),
    "type": (1, 1),
    "str": (1, 1),
    "num": (1, 1),
    "int": (1, 1),
    "float": (1, 1),
    "bool": (1, 1),
    "len": (1, 1),
    "push": (2, 2),
    "pop": (1, 1),
    "keys": (1, 1),
    "values": (1, 1),
    "has": (2, 2),
    "range": (1, 3),
    "map": (2, 2),
    "filter": (2, 2),
    "reduce": (2, 3),
    "sort": (1, 1),
    "reverse": (1, 1),
    "sum": (1, 1),
    "min": (1, None),
    "max": (1, None),
    "upper": (1, 1),
    "lower": (1, 1),
    "trim": (1, 1),
    "split": (1, 2),
    "join": (1, 2),
    "replace": (3, 3),
    "contains": (2, 2),
    "starts_with": (2, 2),
    "ends_with": (2, 2),
    "slice": (2, 3),
    "to_json": (1, 1),
    "from_json": (1, 1),
    "read_file": (1, 1),
    "write_file": (2, 2),
    "exists": (1, 1),
    "abs": (1, 1),
    "floor": (1, 1),
    "ceil": (1, 1),
    "round": (1, 2),
    "sqrt": (1, 1),
    "now": (0, 0),
    "sleep": (1, 1),
    "seed": (1, 1),
    "shuffle": (1, 1),
    "batch": (2, 2),
    "tensor": (1, 1),
    "zeros": (1, 4),
    "ones": (1, 4),
    "randn": (1, 2),
    "shape": (1, 1),
    "check_shape": (2, 2),
    "assert_finite": (1, 2),
    "transpose": (1, 1),
    "matmul": (2, 2),
    "t_add": (2, 2),
    "t_sub": (2, 2),
    "t_mul": (2, 2),
    "relu": (1, 1),
    "sigmoid": (1, 1),
    "softmax": (1, 1),
    "dot": (2, 2),
    "norm": (1, 1),
    "cosine_sim": (2, 2),
    "mean": (1, 1),
    "argmax": (1, 1),
    "mse_loss": (2, 2),
    "train_linear": (2, 4),
}

SANDBOX_BLOCKED: frozenset[str] = frozenset({
    "read_file",
    "write_file",
    "exists",
    "env",
    "exit",
    "input",
    "sleep",
})


def build_builtins(
    *,
    write_fn: Callable[[str], None] | None = None,
    call_fn: Callable[[Any, list[Any]], Any],
    cli_args: list[str] | None = None,
) -> dict[str, Callable[..., Any]]:
    emit = write_fn or (lambda s: sys.stdout.write(s))
    argv = list(cli_args or [])
    ml_state = _ml.MlState(42)

    def _say(*vals: Any) -> None:
        emit(" ".join(chisa_format(v) for v in vals) + "\n")

    def _map(items: Any, fn: Any) -> list[Any]:
        return [call_fn(fn, [x]) for x in items]

    def _filter(items: Any, fn: Any) -> list[Any]:
        return [x for x in items if chisa_is_truthy(call_fn(fn, [x]))]

    def _reduce(items: Any, fn: Any, init: Any = None) -> Any:
        acc = init
        it = iter(items)
        if acc is None and len(items) > 0:
            acc = next(it)
        for x in it:
            acc = call_fn(fn, [acc, x])
        return acc

    def _min(*vals: Any) -> Any:
        if len(vals) == 1 and isinstance(vals[0], list):
            return min(vals[0])
        return min(vals)

    def _max(*vals: Any) -> Any:
        if len(vals) == 1 and isinstance(vals[0], list):
            return max(vals[0])
        return max(vals)

    def _push(lst: Any, val: Any) -> list[Any]:
        if not isinstance(lst, list):
            raise TypeError("push() expects a list as the first argument.")
        lst.append(val)
        return lst

    def _pop(lst: Any) -> Any:
        if not isinstance(lst, list):
            raise TypeError("pop() expects a list.")
        return lst.pop()

    def _has(col: Any, key: Any) -> bool:
        if isinstance(col, dict):
            return str(key) in col or key in col
        return key in col

    def _split(s: Any, sep: Any = " ") -> list[str]:
        return str(s).split(str(sep)) if str(sep) != "" else list(str(s))

    def _join(items: Any, sep: Any = "") -> str:
        return str(sep).join(chisa_format(x) for x in items)

    def _slice(obj: Any, start: Any, end: Any = None) -> Any:
        s = int(start)
        e = None if end is None else int(end)
        return obj[s:e]

    def _reverse(obj: Any) -> Any:
        return obj[::-1] if isinstance(obj, str) else list(reversed(obj))

    def _round(x: Any, digits: Any = 0) -> int | float:
        d = int(digits)
        return round(_num(x)) if d == 0 else round(float(_num(x)), d)

    def _write_file(path: Any, text: Any) -> None:
        p = Path(str(path))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(text), encoding="utf-8")

    def _exit(code: Any = 0) -> None:
        raise SystemExit(int(code))

    return {
        "say": _say,
        "print": _say,
        "input": lambda prompt="": input(str(prompt)),
        "env": lambda name, default="": os.environ.get(str(name), str(default)),
        "args": lambda: list(argv),
        "exit": _exit,
        "type": chisa_type,
        "str": chisa_format,
        "num": _num,
        "int": lambda x: int(_num(x)),
        "float": lambda x: float(_num(x)),
        "bool": chisa_is_truthy,
        "len": lambda x: len(x),
        "push": _push,
        "pop": _pop,
        "keys": lambda m: list(m.keys()),
        "values": lambda m: list(m.values()),
        "has": _has,
        "range": _range,
        "map": _map,
        "filter": _filter,
        "reduce": _reduce,
        "sort": lambda xs: sorted(xs),
        "reverse": _reverse,
        "sum": lambda xs: sum(xs),
        "min": _min,
        "max": _max,
        "upper": lambda s: str(s).upper(),
        "lower": lambda s: str(s).lower(),
        "trim": lambda s: str(s).strip(),
        "split": _split,
        "join": _join,
        "replace": lambda s, old, new: str(s).replace(str(old), str(new)),
        "contains": lambda col, item: item in col,
        "starts_with": lambda s, p: str(s).startswith(str(p)),
        "ends_with": lambda s, p: str(s).endswith(str(p)),
        "slice": _slice,
        "to_json": lambda x: json.dumps(x, separators=(",", ":"), ensure_ascii=False),
        "from_json": lambda s: json.loads(str(s)),
        "read_file": lambda path: Path(str(path)).read_text(encoding="utf-8"),
        "write_file": _write_file,
        "exists": lambda path: Path(str(path)).exists(),
        "abs": lambda x: abs(_num(x)),
        "floor": lambda x: math.floor(_num(x)),
        "ceil": lambda x: math.ceil(_num(x)),
        "round": _round,
        "sqrt": lambda x: math.sqrt(_num(x)),
        "now": lambda: time.time(),
        "sleep": lambda s: time.sleep(float(_num(s))),
        "seed": lambda n: ml_state.set_seed(int(n)),
        "shuffle": lambda xs: _ml.shuffle_items(ml_state, xs),
        "batch": _ml.batch_items,
        "tensor": _ml.make_tensor,
        "zeros": _ml.zeros,
        "ones": _ml.ones,
        "randn": lambda shp, scale=0.1: _ml.randn(ml_state, shp, float(scale)),
        "shape": _ml.get_shape,
        "check_shape": _ml.check_shape,
        "assert_finite": _ml.assert_finite,
        "transpose": _ml.transpose,
        "matmul": _ml.matmul,
        "t_add": _ml.t_add,
        "t_sub": _ml.t_sub,
        "t_mul": _ml.t_mul,
        "relu": _ml.relu,
        "sigmoid": _ml.sigmoid,
        "softmax": _ml.softmax,
        "dot": _ml.dot,
        "norm": _ml.norm,
        "cosine_sim": _ml.cosine_sim,
        "mean": _ml.mean,
        "argmax": _ml.argmax,
        "mse_loss": _ml.mse_loss,
        "train_linear": _ml.train_linear,
    }
