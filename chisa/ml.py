"""Zero-dependency, slotted Tensor and deterministic ML primitives for Chisa."""

from __future__ import annotations

import math
import random
from typing import Any


class Tensor:
    """Compact row-major float tensor with strict shape tracking and __slots__."""

    __slots__ = ("data", "shape")

    def __init__(self, data: list[float], shape: tuple[int, ...]) -> None:
        self.data = data
        self.shape = shape

    def size(self) -> int:
        return len(self.data)

    def to_list(self) -> Any:
        if len(self.shape) == 1:
            return list(self.data)
        if len(self.shape) == 2:
            r, c = self.shape
            return [self.data[i * c : (i + 1) * c] for i in range(r)]
        return list(self.data)

    def __repr__(self) -> str:
        return f"Tensor(shape={list(self.shape)}, data={self.data[:6]}{'...' if len(self.data) > 6 else ''})"


class MlState:
    """Per-interpreter deterministic PRNG state."""

    __slots__ = ("rng",)

    def __init__(self, seed: int = 42) -> None:
        self.rng = random.Random(int(seed))

    def set_seed(self, seed: int) -> None:
        self.rng.seed(int(seed))


def _as_flat_floats(val: Any, label: str = "input") -> list[float]:
    if isinstance(val, Tensor):
        return val.data
    if isinstance(val, list):
        if not val:
            return []
        if isinstance(val[0], list):
            out: list[float] = []
            for row in val:
                out.extend(float(x) for x in row)
            return out
        return [float(x) for x in val]
    raise TypeError(f"Expected list or tensor for {label}, got {type(val).__name__}.")


def make_tensor(val: Any) -> Tensor:
    if isinstance(val, Tensor):
        return Tensor(list(val.data), val.shape)
    if not isinstance(val, list):
        raise TypeError("tensor() expects a 1D or 2D list.")
    if not val:
        return Tensor([], (0,))
    if isinstance(val[0], list):
        rows = len(val)
        cols = len(val[0])
        flat: list[float] = []
        for i, row in enumerate(val):
            if not isinstance(row, list) or len(row) != cols:
                raise ValueError(f"Ragged 2D tensor at row {i}: expected length {cols}.")
            flat.extend(float(x) for x in row)
        return Tensor(flat, (rows, cols))
    return Tensor([float(x) for x in val], (len(val),))


def _parse_shape(args: tuple[Any, ...]) -> tuple[int, ...]:
    if len(args) == 1 and isinstance(args[0], list):
        shp = tuple(int(x) for x in args[0])
    else:
        shp = tuple(int(x) for x in args)
    if not shp or any(d < 0 for d in shp):
        raise ValueError(f"Invalid tensor shape: {list(shp)}")
    return shp


def _shape_size(shp: tuple[int, ...]) -> int:
    sz = 1
    for d in shp:
        sz *= d
    return sz


def zeros(*args: Any) -> Tensor:
    shp = _parse_shape(args)
    return Tensor([0.0] * _shape_size(shp), shp)


def ones(*args: Any) -> Tensor:
    shp = _parse_shape(args)
    return Tensor([1.0] * _shape_size(shp), shp)


def randn(state: MlState, shape_arg: Any, scale: float = 0.1) -> Tensor:
    shp = _parse_shape((shape_arg,) if isinstance(shape_arg, list) else tuple(shape_arg) if isinstance(shape_arg, tuple) else (shape_arg,))
    sc = float(scale)
    rng = state.rng
    return Tensor([rng.gauss(0.0, sc) for _ in range(_shape_size(shp))], shp)


def get_shape(val: Any) -> list[int]:
    t = val if isinstance(val, Tensor) else make_tensor(val)
    return list(t.shape)


def check_shape(val: Any, expected: Any) -> Tensor:
    t = val if isinstance(val, Tensor) else make_tensor(val)
    exp = [int(x) for x in expected] if isinstance(expected, list) else [int(expected)]
    if list(t.shape) != exp:
        raise ValueError(f"Shape mismatch: expected {exp}, got {list(t.shape)}.")
    return t


def assert_finite(val: Any, label: str = "value") -> Any:
    if isinstance(val, Tensor):
        for i, x in enumerate(val.data):
            if not math.isfinite(x):
                raise ValueError(f"Non-finite number ({x}) detected in {label} at index {i}.")
        return val
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if not math.isfinite(val):
            raise ValueError(f"Non-finite number ({val}) detected in {label}.")
        return val
    if isinstance(val, list):
        for i, x in enumerate(val):
            assert_finite(x, f"{label}[{i}]")
        return val
    return val


def transpose(val: Any) -> Tensor:
    t = val if isinstance(val, Tensor) else make_tensor(val)
    if len(t.shape) != 2:
        raise ValueError(f"transpose() expects a 2D tensor, got shape {list(t.shape)}.")
    r, c = t.shape
    src = t.data
    out = [0.0] * (r * c)
    for i in range(r):
        base = i * c
        for j in range(c):
            out[j * r + i] = src[base + j]
    return Tensor(out, (c, r))


def matmul(a_in: Any, b_in: Any) -> Tensor:
    a = a_in if isinstance(a_in, Tensor) else make_tensor(a_in)
    b = b_in if isinstance(b_in, Tensor) else make_tensor(b_in)
    if len(a.shape) != 2 or len(b.shape) != 2:
        raise ValueError(f"matmul() expects 2D tensors, got {list(a.shape)} and {list(b.shape)}.")
    m, k1 = a.shape
    k2, n = b.shape
    if k1 != k2:
        raise ValueError(f"matmul() shape mismatch: ({m}, {k1}) @ ({k2}, {n}).")
    ad, bd = a.data, b.data
    out = [0.0] * (m * n)
    for i in range(m):
        ab = i * k1
        ob = i * n
        for p in range(k1):
            av = ad[ab + p]
            if av == 0.0:
                continue
            bb = p * n
            for j in range(n):
                out[ob + j] += av * bd[bb + j]
    return Tensor(out, (m, n))


def _elem_op(a_in: Any, b_in: Any, op: str) -> Tensor:
    if isinstance(b_in, (int, float)) and not isinstance(b_in, bool):
        a = a_in if isinstance(a_in, Tensor) else make_tensor(a_in)
        s = float(b_in)
        if op == "+":
            return Tensor([x + s for x in a.data], a.shape)
        if op == "-":
            return Tensor([x - s for x in a.data], a.shape)
        return Tensor([x * s for x in a.data], a.shape)
    a = a_in if isinstance(a_in, Tensor) else make_tensor(a_in)
    b = b_in if isinstance(b_in, Tensor) else make_tensor(b_in)
    if a.shape != b.shape:
        # Row-bias broadcast: (rows, cols) op (1, cols) or (cols,)
        if len(a.shape) == 2 and (b.shape == (a.shape[1],) or b.shape == (1, a.shape[1])):
            r, c = a.shape
            ad, bd = a.data, b.data
            if op == "+":
                return Tensor([ad[i * c + j] + bd[j] for i in range(r) for j in range(c)], a.shape)
            if op == "-":
                return Tensor([ad[i * c + j] - bd[j] for i in range(r) for j in range(c)], a.shape)
            return Tensor([ad[i * c + j] * bd[j] for i in range(r) for j in range(c)], a.shape)
        raise ValueError(f"Elementwise '{op}' shape mismatch: {list(a.shape)} vs {list(b.shape)}.")
    if op == "+":
        return Tensor([x + y for x, y in zip(a.data, b.data)], a.shape)
    if op == "-":
        return Tensor([x - y for x, y in zip(a.data, b.data)], a.shape)
    return Tensor([x * y for x, y in zip(a.data, b.data)], a.shape)


def t_add(a: Any, b: Any) -> Tensor:
    return _elem_op(a, b, "+")


def t_sub(a: Any, b: Any) -> Tensor:
    return _elem_op(a, b, "-")


def t_mul(a: Any, b: Any) -> Tensor:
    return _elem_op(a, b, "*")


def relu(val: Any) -> Tensor:
    t = val if isinstance(val, Tensor) else make_tensor(val)
    return Tensor([x if x > 0.0 else 0.0 for x in t.data], t.shape)


def sigmoid(val: Any) -> Tensor:
    def _sig(x: float) -> float:
        if x >= 0.0:
            z = math.exp(-min(x, 60.0))
            return 1.0 / (1.0 + z)
        z = math.exp(max(x, -60.0))
        return z / (1.0 + z)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return _sig(float(val))  # type: ignore[return-value]
    t = val if isinstance(val, Tensor) else make_tensor(val)
    return Tensor([_sig(x) for x in t.data], t.shape)


def softmax(val: Any) -> list[float]:
    xs = _as_flat_floats(val, "softmax")
    if not xs:
        return []
    m = max(xs)
    exps = [math.exp(x - m) for x in xs]
    tot = sum(exps)
    return [e / tot for e in exps]


def dot(a: Any, b: Any) -> float:
    ad = _as_flat_floats(a, "dot")
    bd = _as_flat_floats(b, "dot")
    if len(ad) != len(bd):
        raise ValueError(f"dot() length mismatch: {len(ad)} vs {len(bd)}.")
    return sum(x * y for x, y in zip(ad, bd))


def norm(a: Any) -> float:
    ad = _as_flat_floats(a, "norm")
    return math.sqrt(sum(x * x for x in ad))


def cosine_sim(a: Any, b: Any) -> float:
    ad = _as_flat_floats(a, "cosine_sim")
    bd = _as_flat_floats(b, "cosine_sim")
    if len(ad) != len(bd):
        raise ValueError(f"cosine_sim() length mismatch: {len(ad)} vs {len(bd)}.")
    na = math.sqrt(sum(x * x for x in ad))
    nb = math.sqrt(sum(y * y for y in bd))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(ad, bd)) / (na * nb)


def mean(val: Any) -> float:
    xs = _as_flat_floats(val, "mean")
    if not xs:
        raise ValueError("mean() expects a non-empty list or tensor.")
    return sum(xs) / len(xs)


def argmax(val: Any) -> int:
    xs = _as_flat_floats(val, "argmax")
    if not xs:
        raise ValueError("argmax() expects a non-empty list or tensor.")
    best_i = 0
    best_v = xs[0]
    for i in range(1, len(xs)):
        if xs[i] > best_v:
            best_v = xs[i]
            best_i = i
    return best_i


def mse_loss(pred: Any, target: Any) -> float:
    pd = _as_flat_floats(pred, "mse_loss pred")
    td = _as_flat_floats(target, "mse_loss target")
    if len(pd) != len(td):
        raise ValueError(f"mse_loss() length mismatch: {len(pd)} vs {len(td)}.")
    if not pd:
        return 0.0
    loss = sum((p - t) ** 2 for p, t in zip(pd, td)) / len(pd)
    return assert_finite(loss, "mse_loss")


def batch_items(items: Any, size: Any) -> list[list[Any]]:
    bs = int(size)
    if bs <= 0:
        raise ValueError("batch() size must be > 0.")
    lst = items if isinstance(items, list) else list(items)
    return [lst[i : i + bs] for i in range(0, len(lst), bs)]


def shuffle_items(state: MlState, items: Any) -> list[Any]:
    out = list(items)
    state.rng.shuffle(out)
    return out


def train_linear(x_in: Any, y_in: Any, lr: float = 0.05, epochs: int = 200) -> dict[str, Any]:
    """Train y = X @ W + b with analytic MSE gradients, strict shape & NaN checks."""
    x = x_in if isinstance(x_in, Tensor) else make_tensor(x_in)
    y = y_in if isinstance(y_in, Tensor) else make_tensor(y_in)
    if len(x.shape) != 2:
        raise ValueError(f"train_linear() expects 2D X tensor (N, F), got {list(x.shape)}.")
    n_samples, n_feat = x.shape
    if len(y.shape) == 1:
        if y.shape[0] != n_samples:
            raise ValueError(f"train_linear() sample mismatch: X has {n_samples}, y has {y.shape[0]}.")
        n_out = 1
    elif len(y.shape) == 2:
        if y.shape[0] != n_samples:
            raise ValueError(f"train_linear() sample mismatch: X has {n_samples}, y has {y.shape[0]}.")
        n_out = y.shape[1]
    else:
        raise ValueError("train_linear() expects 1D or 2D y tensor.")
    if n_samples == 0:
        raise ValueError("train_linear() requires at least 1 sample.")

    w = [0.0] * (n_feat * n_out)
    b = [0.0] * n_out
    xd, yd = x.data, y.data
    step = float(lr)
    ep = max(1, int(epochs))
    scale = 2.0 / (n_samples * n_out)
    loss = 0.0

    for _ in range(ep):
        dw = [0.0] * (n_feat * n_out)
        db = [0.0] * n_out
        sq_err = 0.0
        for i in range(n_samples):
            xb = i * n_feat
            yb = i * n_out
            for o in range(n_out):
                pred = b[o]
                for f in range(n_feat):
                    pred += xd[xb + f] * w[f * n_out + o]
                err = pred - yd[yb + o]
                sq_err += err * err
                g = err * scale
                db[o] += g
                for f in range(n_feat):
                    dw[f * n_out + o] += g * xd[xb + f]
        loss = sq_err / (n_samples * n_out)
        if not math.isfinite(loss):
            raise ValueError(f"Training diverged (non-finite loss: {loss}). Lower learning rate.")
        for idx in range(len(w)):
            w[idx] -= step * dw[idx]
        for idx in range(n_out):
            b[idx] -= step * db[idx]

    w_out = [w[f] for f in range(n_feat)] if n_out == 1 else [w[f * n_out : (f + 1) * n_out] for f in range(n_feat)]
    b_out: Any = b[0] if n_out == 1 else b
    return {
        "loss": round(loss, 8),
        "weights": w_out,
        "bias": b_out,
        "epochs": ep,
    }
