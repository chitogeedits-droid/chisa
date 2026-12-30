"""Slotted Tensor and deterministic ML primitives with automatic NumPy acceleration."""

from __future__ import annotations

import json
import math
from pathlib import Path
import random
from typing import Any

try:
    import numpy as _np  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional accelerator
    _np = None

_PREFERRED_BACKEND = "auto"
_TORCH_CACHE: Any = False  # False = unchecked, None = unavailable, module = loaded


def _get_torch() -> Any:
    global _TORCH_CACHE
    if _TORCH_CACHE is False:
        try:
            import torch as _t  # type: ignore[import-not-found]
            _TORCH_CACHE = _t
        except Exception:
            _TORCH_CACHE = None
    return _TORCH_CACHE


def _use_numpy() -> bool:
    if _PREFERRED_BACKEND == "pure-python":
        return False
    return _np is not None


def _use_torch() -> Any:
    if _PREFERRED_BACKEND != "torch":
        return None
    return _get_torch()


def set_backend(name: str) -> str:
    """Switch active ML backend: 'auto', 'torch', 'numpy', or 'pure-python'."""
    global _PREFERRED_BACKEND
    key = str(name).strip().lower()
    if key not in ("auto", "torch", "numpy", "pure-python"):
        raise ValueError(f"Invalid ML backend {name!r}. Choose auto, torch, numpy, or pure-python.")
    if key == "torch" and _get_torch() is None:
        raise ValueError("PyTorch is not installed. Install with: pip install torch")
    if key == "numpy" and _np is None:
        raise ValueError("NumPy is not installed. Install with: pip install numpy")
    _PREFERRED_BACKEND = key
    return ml_backend()


def ml_backend() -> str:
    """Return active numeric backend: 'torch-cuda', 'torch-cpu', 'numpy', or 'pure-python'."""
    t = _use_torch()
    if t is not None:
        return "torch-cuda" if t.cuda.is_available() else "torch-cpu"
    return "numpy" if _use_numpy() else "pure-python"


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


def _to_np(t: Tensor) -> Any:
    return _np.asarray(t.data, dtype=_np.float64).reshape(t.shape)


def _from_np(arr: Any) -> Tensor:
    a = _np.asarray(arr, dtype=_np.float64)
    return Tensor(a.ravel().tolist(), tuple(int(d) for d in a.shape))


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
        if _use_numpy():
            if not bool(_np.all(_np.isfinite(_to_np(val)))):
                raise ValueError(f"Non-finite number detected in {label}.")
            return val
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
    if _use_numpy():
        return _from_np(_to_np(t).T)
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
    t = _use_torch()
    if t is not None:
        dev = "cuda" if t.cuda.is_available() else "cpu"
        ta = t.tensor(a.data, dtype=t.float32, device=dev).reshape(m, k1)
        tb = t.tensor(b.data, dtype=t.float32, device=dev).reshape(k2, n)
        tc = (ta @ tb).detach().cpu()
        return Tensor(tc.reshape(-1).tolist(), (m, n))
    if _use_numpy():
        return _from_np(_to_np(a) @ _to_np(b))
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
    if _use_numpy():
        return _from_np(_np.maximum(_to_np(t), 0.0))
    return Tensor([x if x > 0.0 else 0.0 for x in t.data], t.shape)


def sigmoid(val: Any) -> Any:
    def _sig(x: float) -> float:
        if x >= 0.0:
            z = math.exp(-min(x, 60.0))
            return 1.0 / (1.0 + z)
        z = math.exp(max(x, -60.0))
        return z / (1.0 + z)

    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return _sig(float(val))
    t = val if isinstance(val, Tensor) else make_tensor(val)
    if _use_numpy():
        arr = _np.clip(_to_np(t), -60.0, 60.0)
        return _from_np(1.0 / (1.0 + _np.exp(-arr)))
    return Tensor([_sig(x) for x in t.data], t.shape)


def softmax(val: Any) -> list[float]:
    xs = _as_flat_floats(val, "softmax")
    if not xs:
        return []
    if _use_numpy():
        arr = _np.asarray(xs, dtype=_np.float64)
        e = _np.exp(arr - _np.max(arr))
        return (e / _np.sum(e)).tolist()
    m = max(xs)
    exps = [math.exp(x - m) for x in xs]
    tot = sum(exps)
    return [e / tot for e in exps]


def dot(a: Any, b: Any) -> float:
    ad = _as_flat_floats(a, "dot")
    bd = _as_flat_floats(b, "dot")
    if len(ad) != len(bd):
        raise ValueError(f"dot() length mismatch: {len(ad)} vs {len(bd)}.")
    if _use_numpy():
        return float(_np.dot(_np.asarray(ad, dtype=_np.float64), _np.asarray(bd, dtype=_np.float64)))
    return sum(x * y for x, y in zip(ad, bd))


def norm(a: Any) -> float:
    ad = _as_flat_floats(a, "norm")
    if _use_numpy():
        return float(_np.linalg.norm(_np.asarray(ad, dtype=_np.float64)))
    return math.sqrt(sum(x * x for x in ad))


def l2_normalize(a: Any) -> list[float]:
    ad = _as_flat_floats(a, "l2_normalize")
    n = norm(ad)
    if n == 0.0:
        return [0.0 for _ in ad]
    return [x / n for x in ad]


def cosine_sim(a: Any, b: Any) -> float:
    ad = _as_flat_floats(a, "cosine_sim")
    bd = _as_flat_floats(b, "cosine_sim")
    if len(ad) != len(bd):
        raise ValueError(f"cosine_sim() length mismatch: {len(ad)} vs {len(bd)}.")
    if _use_numpy():
        va = _np.asarray(ad, dtype=_np.float64)
        vb = _np.asarray(bd, dtype=_np.float64)
        na = float(_np.linalg.norm(va))
        nb = float(_np.linalg.norm(vb))
        return 0.0 if (na == 0.0 or nb == 0.0) else float(_np.dot(va, vb) / (na * nb))
    na = math.sqrt(sum(x * x for x in ad))
    nb = math.sqrt(sum(y * y for y in bd))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(ad, bd)) / (na * nb)


def standardize(x_in: Any) -> dict[str, Any]:
    """Zero-mean unit-variance feature normalization for 2D tensors/lists."""
    x = x_in if isinstance(x_in, Tensor) else make_tensor(x_in)
    if len(x.shape) != 2:
        raise ValueError(f"standardize() expects a 2D tensor, got shape {list(x.shape)}.")
    r, c = x.shape
    if r == 0:
        return {"data": Tensor([], (0, c)), "mean": [0.0] * c, "std": [1.0] * c}
    if _use_numpy():
        arr = _to_np(x)
        mu = _np.mean(arr, axis=0)
        sd = _np.std(arr, axis=0)
        sd_safe = _np.where(sd == 0.0, 1.0, sd)
        return {"data": _from_np((arr - mu) / sd_safe), "mean": mu.tolist(), "std": sd_safe.tolist()}
    means = [sum(x.data[i * c + j] for i in range(r)) / r for j in range(c)]
    stds = []
    for j in range(c):
        var = sum((x.data[i * c + j] - means[j]) ** 2 for i in range(r)) / r
        s = math.sqrt(var)
        stds.append(1.0 if s == 0.0 else s)
    out = [(x.data[i * c + j] - means[j]) / stds[j] for i in range(r) for j in range(c)]
    return {"data": Tensor(out, (r, c)), "mean": means, "std": stds}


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
    if _use_numpy():
        diff = _np.asarray(pd, dtype=_np.float64) - _np.asarray(td, dtype=_np.float64)
        loss = float(_np.mean(diff * diff))
    else:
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
    """Train y = X @ W + b with analytic MSE gradients (NumPy vectorized when available)."""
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

    step = float(lr)
    ep = max(1, int(epochs))

    if _use_numpy():
        xa = _to_np(x)
        ya = _np.asarray(y.data, dtype=_np.float64).reshape(n_samples, n_out)
        wa = _np.zeros((n_feat, n_out), dtype=_np.float64)
        ba = _np.zeros((1, n_out), dtype=_np.float64)
        scale = 2.0 / (n_samples * n_out)
        loss = 0.0
        for _ in range(ep):
            err = (xa @ wa + ba) - ya
            loss = float(_np.mean(err * err))
            if not math.isfinite(loss):
                raise ValueError(f"Training diverged (non-finite loss: {loss}). Lower learning rate.")
            g = err * scale
            wa -= step * (xa.T @ g)
            ba -= step * _np.sum(g, axis=0, keepdims=True)
        w_out = wa[:, 0].tolist() if n_out == 1 else wa.tolist()
        b_out: Any = float(ba[0, 0]) if n_out == 1 else ba[0].tolist()
        return {"loss": round(loss, 8), "weights": w_out, "bias": b_out, "epochs": ep, "backend": "numpy"}

    w = [0.0] * (n_feat * n_out)
    b = [0.0] * n_out
    xd, yd = x.data, y.data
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
    b_out = b[0] if n_out == 1 else b
    return {"loss": round(loss, 8), "weights": w_out, "bias": b_out, "epochs": ep, "backend": "pure-python"}


def train_mlp(
    state: MlState,
    x_in: Any,
    y_in: Any,
    hidden: int = 8,
    lr: float = 0.05,
    epochs: int = 300,
) -> dict[str, Any]:
    """Deterministic 2-layer MLP (ReLU hidden + linear output) trained with analytic backprop."""
    x = x_in if isinstance(x_in, Tensor) else make_tensor(x_in)
    y = y_in if isinstance(y_in, Tensor) else make_tensor(y_in)
    if len(x.shape) != 2:
        raise ValueError(f"train_mlp() expects 2D X tensor (N, F), got {list(x.shape)}.")
    n_samples, n_feat = x.shape
    if n_samples == 0:
        raise ValueError("train_mlp() requires at least 1 sample.")
    if len(y.shape) == 1:
        if y.shape[0] != n_samples:
            raise ValueError(f"train_mlp() sample mismatch: X has {n_samples}, y has {y.shape[0]}.")
        n_out = 1
    elif len(y.shape) == 2:
        if y.shape[0] != n_samples:
            raise ValueError(f"train_mlp() sample mismatch: X has {n_samples}, y has {y.shape[0]}.")
        n_out = y.shape[1]
    else:
        raise ValueError("train_mlp() expects 1D or 2D y tensor.")

    h = max(1, int(hidden))
    step = float(lr)
    ep = max(1, int(epochs))
    rng = state.rng
    sc1 = math.sqrt(2.0 / max(1, n_feat))
    sc2 = math.sqrt(2.0 / max(1, h))
    w1_init = [[rng.gauss(0.0, sc1) for _ in range(h)] for _ in range(n_feat)]
    w2_init = [[rng.gauss(0.0, sc2) for _ in range(n_out)] for _ in range(h)]
    scale = 2.0 / (n_samples * n_out)

    if _use_numpy():
        xa = _to_np(x)
        ya = _np.asarray(y.data, dtype=_np.float64).reshape(n_samples, n_out)
        w1 = _np.asarray(w1_init, dtype=_np.float64)
        b1 = _np.zeros((1, h), dtype=_np.float64)
        w2 = _np.asarray(w2_init, dtype=_np.float64)
        b2 = _np.zeros((1, n_out), dtype=_np.float64)
        loss = 0.0
        for _ in range(ep):
            z1 = xa @ w1 + b1
            h1 = _np.maximum(z1, 0.0)
            out = h1 @ w2 + b2
            err = out - ya
            loss = float(_np.mean(err * err))
            if not math.isfinite(loss):
                raise ValueError(f"MLP training diverged (non-finite loss: {loss}). Lower learning rate.")
            do = err * scale
            dw2 = h1.T @ do
            db2 = _np.sum(do, axis=0, keepdims=True)
            dh = (do @ w2.T) * (z1 > 0.0)
            dw1 = xa.T @ dh
            db1 = _np.sum(dh, axis=0, keepdims=True)
            w2 -= step * dw2
            b2 -= step * db2
            w1 -= step * dw1
            b1 -= step * db1
        return {
            "loss": round(loss, 8),
            "w1": w1.tolist(),
            "b1": b1[0].tolist(),
            "w2": w2.tolist(),
            "b2": b2[0].tolist(),
            "hidden": h,
            "epochs": ep,
            "backend": "numpy",
        }

    # Pure-Python deterministic fallback
    w1 = [v for row in w1_init for v in row]
    b1 = [0.0] * h
    w2 = [v for row in w2_init for v in row]
    b2 = [0.0] * n_out
    xd, yd = x.data, y.data
    loss = 0.0
    for _ in range(ep):
        dw1 = [0.0] * (n_feat * h)
        db1 = [0.0] * h
        dw2 = [0.0] * (h * n_out)
        db2 = [0.0] * n_out
        sq_err = 0.0
        for i in range(n_samples):
            xb = i * n_feat
            yb = i * n_out
            z1 = [b1[j] + sum(xd[xb + f] * w1[f * h + j] for f in range(n_feat)) for j in range(h)]
            h1 = [z if z > 0.0 else 0.0 for z in z1]
            do = [0.0] * n_out
            for o in range(n_out):
                pred = b2[o] + sum(h1[j] * w2[j * n_out + o] for j in range(h))
                err = pred - yd[yb + o]
                sq_err += err * err
                g = err * scale
                do[o] = g
                db2[o] += g
                for j in range(h):
                    dw2[j * n_out + o] += g * h1[j]
            for j in range(h):
                if z1[j] > 0.0:
                    dh = sum(do[o] * w2[j * n_out + o] for o in range(n_out))
                    db1[j] += dh
                    for f in range(n_feat):
                        dw1[f * h + j] += dh * xd[xb + f]
        loss = sq_err / (n_samples * n_out)
        if not math.isfinite(loss):
            raise ValueError(f"MLP training diverged (non-finite loss: {loss}). Lower learning rate.")
        for idx in range(len(w1)):
            w1[idx] -= step * dw1[idx]
        for idx in range(h):
            b1[idx] -= step * db1[idx]
        for idx in range(len(w2)):
            w2[idx] -= step * dw2[idx]
        for idx in range(n_out):
            b2[idx] -= step * db2[idx]
    return {
        "loss": round(loss, 8),
        "w1": [w1[f * h : (f + 1) * h] for f in range(n_feat)],
        "b1": b1,
        "w2": [w2[j * n_out : (j + 1) * n_out] for j in range(h)],
        "b2": b2,
        "hidden": h,
        "epochs": ep,
        "backend": "pure-python",
    }


def predict_mlp(model: Any, x_in: Any) -> Any:
    """Run forward inference on a model dict returned by train_mlp()."""
    if not isinstance(model, dict) or not all(k in model for k in ("w1", "b1", "w2", "b2")):
        raise ValueError("predict_mlp() expects a model map from train_mlp().")
    x = x_in if isinstance(x_in, Tensor) else make_tensor(x_in)
    single = len(x.shape) == 1
    if single:
        rows = [x.data]
    elif len(x.shape) == 2:
        rows = x.to_list()
    else:
        raise ValueError("predict_mlp() expects a 1D sample or 2D batch.")

    w1 = model["w1"]
    b1 = model["b1"]
    w2 = model["w2"]
    b2 = model["b2"]
    if _use_numpy():
        xa = _np.asarray(rows, dtype=_np.float64)
        h1 = _np.maximum(xa @ _np.asarray(w1, dtype=_np.float64) + _np.asarray(b1, dtype=_np.float64), 0.0)
        out = h1 @ _np.asarray(w2, dtype=_np.float64) + _np.asarray(b2, dtype=_np.float64)
        if single:
            return float(out[0, 0]) if out.shape[1] == 1 else out[0].tolist()
        return out[:, 0].tolist() if out.shape[1] == 1 else out.tolist()

    h = len(b1)
    n_out = len(b2)
    preds: list[Any] = []
    for row in rows:
        h1 = [max(0.0, b1[j] + sum(row[f] * w1[f][j] for f in range(len(row)))) for j in range(h)]
        out_r = [b2[o] + sum(h1[j] * w2[j][o] for j in range(h)) for o in range(n_out)]
        preds.append(out_r[0] if n_out == 1 else out_r)
    return preds[0] if single else preds


def accuracy(pred: Any, target: Any) -> float:
    """Compute classification accuracy (binary threshold 0.5 for 0/1 targets, rounded match otherwise)."""
    pd = _as_flat_floats(pred, "accuracy pred")
    td = _as_flat_floats(target, "accuracy target")
    if len(pd) != len(td):
        raise ValueError(f"accuracy() length mismatch: {len(pd)} vs {len(td)}.")
    if not pd:
        return 0.0
    hits = sum(
        1 for p, t in zip(pd, td)
        if ((1 if p >= 0.5 else 0) == (1 if t >= 0.5 else 0) if t in (0.0, 1.0) else round(p) == round(t))
    )
    return hits / len(pd)


def save_model(model: Any, path: Any) -> str:
    """Save a trained Chisa model map as portable JSON weights."""
    fp = Path(str(path))
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(model, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return str(fp)


def load_model(path: Any) -> Any:
    """Load a portable JSON model map saved by save_model()."""
    return json.loads(Path(str(path)).read_text(encoding="utf-8"))


def train_test_split(state: MlState, x_in: Any, y_in: Any, test_ratio: float = 0.2) -> dict[str, Any]:
    """Deterministically split paired X and y datasets into train/test partitions."""
    x_rows = x_in.to_list() if isinstance(x_in, Tensor) else list(x_in)
    y_rows = y_in.to_list() if isinstance(y_in, Tensor) else list(y_in)
    if len(x_rows) != len(y_rows):
        raise ValueError(f"train_test_split() length mismatch: X={len(x_rows)}, y={len(y_rows)}.")
    n = len(x_rows)
    if n < 2:
        raise ValueError("train_test_split() requires at least 2 samples.")
    ratio = min(0.9, max(0.05, float(test_ratio)))
    idxs = list(range(n))
    state.rng.shuffle(idxs)
    n_test = max(1, int(round(n * ratio)))
    te_idx, tr_idx = idxs[:n_test], idxs[n_test:]
    return {
        "x_train": [x_rows[i] for i in tr_idx],
        "y_train": [y_rows[i] for i in tr_idx],
        "x_test": [x_rows[i] for i in te_idx],
        "y_test": [y_rows[i] for i in te_idx],
    }


def one_hot(labels: Any, num_classes: int) -> list[list[float]]:
    """Convert integer class indices into one-hot float vectors."""
    k = int(num_classes)
    if k <= 0:
        raise ValueError("one_hot() num_classes must be > 0.")
    out: list[list[float]] = []
    for lbl in labels:
        idx = int(lbl)
        if idx < 0 or idx >= k:
            raise ValueError(f"one_hot() label {idx} out of range [0, {k}).")
        row = [0.0] * k
        row[idx] = 1.0
        out.append(row)
    return out


def cross_entropy_loss(probs: Any, targets: Any) -> float:
    """Numerically clamped cross-entropy loss for probability distributions."""
    p_rows = probs.to_list() if isinstance(probs, Tensor) else list(probs)
    t_rows = targets.to_list() if isinstance(targets, Tensor) else list(targets)
    if p_rows and not isinstance(p_rows[0], list):
        p_rows = [p_rows]
    if t_rows and not isinstance(t_rows[0], list):
        t_rows = [t_rows]
    if len(p_rows) != len(t_rows):
        raise ValueError("cross_entropy_loss() batch size mismatch.")
    eps = 1e-12
    total = 0.0
    for pr, tr in zip(p_rows, t_rows):
        for p, t in zip(pr, tr):
            if float(t) != 0.0:
                total -= float(t) * math.log(max(eps, min(1.0, float(p))))
    return assert_finite(total / max(1, len(p_rows)), "cross_entropy_loss")


def train_mlp_adam(
    state: MlState,
    x_in: Any,
    y_in: Any,
    hidden: int = 16,
    lr: float = 0.01,
    epochs: int = 300,
) -> dict[str, Any]:
    """2-layer ReLU MLP trained with Adam optimizer (NumPy accelerated + pure-Python fallback)."""
    x = x_in if isinstance(x_in, Tensor) else make_tensor(x_in)
    y = y_in if isinstance(y_in, Tensor) else make_tensor(y_in)
    if len(x.shape) != 2:
        raise ValueError(f"train_mlp_adam() expects 2D X tensor (N, F), got {list(x.shape)}.")
    n_samples, n_feat = x.shape
    n_out = 1 if len(y.shape) == 1 else y.shape[1]
    if y.shape[0] != n_samples:
        raise ValueError(f"train_mlp_adam() sample mismatch: X={n_samples}, y={y.shape[0]}.")
    h = max(1, int(hidden))
    step = float(lr)
    ep = max(1, int(epochs))
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    rng = state.rng
    sc1 = math.sqrt(2.0 / max(1, n_feat))
    sc2 = math.sqrt(2.0 / max(1, h))
    w1_i = [[rng.gauss(0.0, sc1) for _ in range(h)] for _ in range(n_feat)]
    w2_i = [[rng.gauss(0.0, sc2) for _ in range(n_out)] for _ in range(h)]
    scale = 2.0 / (n_samples * n_out)

    if _use_numpy():
        xa = _to_np(x)
        ya = _np.asarray(y.data, dtype=_np.float64).reshape(n_samples, n_out)
        params = [
            _np.asarray(w1_i, dtype=_np.float64),
            _np.zeros((1, h), dtype=_np.float64),
            _np.asarray(w2_i, dtype=_np.float64),
            _np.zeros((1, n_out), dtype=_np.float64),
        ]
        m = [_np.zeros_like(p) for p in params]
        v = [_np.zeros_like(p) for p in params]
        loss = 0.0
        for t_step in range(1, ep + 1):
            w1, b1, w2, b2 = params
            z1 = xa @ w1 + b1
            h1 = _np.maximum(z1, 0.0)
            err = (h1 @ w2 + b2) - ya
            loss = float(_np.mean(err * err))
            if not math.isfinite(loss):
                raise ValueError(f"Adam training diverged (non-finite loss: {loss}).")
            do = err * scale
            dw2 = h1.T @ do
            db2 = _np.sum(do, axis=0, keepdims=True)
            dh = (do @ w2.T) * (z1 > 0.0)
            dw1 = xa.T @ dh
            db1 = _np.sum(dh, axis=0, keepdims=True)
            b1_corr = 1.0 - beta1 ** t_step
            b2_corr = 1.0 - beta2 ** t_step
            for idx, g in enumerate((dw1, db1, dw2, db2)):
                m[idx] = beta1 * m[idx] + (1.0 - beta1) * g
                v[idx] = beta2 * v[idx] + (1.0 - beta2) * (g * g)
                m_hat = m[idx] / b1_corr
                v_hat = v[idx] / b2_corr
                params[idx] -= step * m_hat / (_np.sqrt(v_hat) + eps)
        w1, b1, w2, b2 = params
        return {
            "loss": round(loss, 8),
            "w1": w1.tolist(),
            "b1": b1[0].tolist(),
            "w2": w2.tolist(),
            "b2": b2[0].tolist(),
            "hidden": h,
            "epochs": ep,
            "optimizer": "adam",
            "backend": "numpy",
        }

    # Pure-Python deterministic Adam fallback
    params_py = [
        [val for row in w1_i for val in row],
        [0.0] * h,
        [val for row in w2_i for val in row],
        [0.0] * n_out,
    ]
    m_py = [[0.0] * len(p) for p in params_py]
    v_py = [[0.0] * len(p) for p in params_py]
    xd, yd = x.data, y.data
    loss = 0.0
    for t_step in range(1, ep + 1):
        w1, b1, w2, b2 = params_py
        dw1 = [0.0] * (n_feat * h)
        db1 = [0.0] * h
        dw2 = [0.0] * (h * n_out)
        db2 = [0.0] * n_out
        sq = 0.0
        for i in range(n_samples):
            xb = i * n_feat
            yb = i * n_out
            z1 = [b1[j] + sum(xd[xb + f] * w1[f * h + j] for f in range(n_feat)) for j in range(h)]
            h1 = [z if z > 0.0 else 0.0 for z in z1]
            do = [0.0] * n_out
            for o in range(n_out):
                err = (b2[o] + sum(h1[j] * w2[j * n_out + o] for j in range(h))) - yd[yb + o]
                sq += err * err
                g = err * scale
                do[o] = g
                db2[o] += g
                for j in range(h):
                    dw2[j * n_out + o] += g * h1[j]
            for j in range(h):
                if z1[j] > 0.0:
                    dh = sum(do[o] * w2[j * n_out + o] for o in range(n_out))
                    db1[j] += dh
                    for f in range(n_feat):
                        dw1[f * h + j] += dh * xd[xb + f]
        loss = sq / (n_samples * n_out)
        if not math.isfinite(loss):
            raise ValueError(f"Adam training diverged (non-finite loss: {loss}).")
        b1_corr = 1.0 - beta1 ** t_step
        b2_corr = 1.0 - beta2 ** t_step
        for pidx, grad in enumerate((dw1, db1, dw2, db2)):
            mp, vp, pp = m_py[pidx], v_py[pidx], params_py[pidx]
            for j, g in enumerate(grad):
                mp[j] = beta1 * mp[j] + (1.0 - beta1) * g
                vp[j] = beta2 * vp[j] + (1.0 - beta2) * g * g
                pp[j] -= step * (mp[j] / b1_corr) / (math.sqrt(vp[j] / b2_corr) + eps)
    w1, b1, w2, b2 = params_py
    return {
        "loss": round(loss, 8),
        "w1": [w1[f * h : (f + 1) * h] for f in range(n_feat)],
        "b1": b1,
        "w2": [w2[j * n_out : (j + 1) * n_out] for j in range(h)],
        "b2": b2,
        "hidden": h,
        "epochs": ep,
        "optimizer": "adam",
        "backend": "pure-python",
    }
