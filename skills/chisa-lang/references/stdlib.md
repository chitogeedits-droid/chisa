# Chisa Standard Library & ML Reference (v0.8.0-beta.1)

Exact signatures and arities enforced by `chisa check` (`E4007`). Run `chisa spec --json` for the live generated copy.

## I/O, Environment & Process

| Function | Signature | Arity (min, max) | Sandbox |
|---|---|---|---|
| `say` | `say(...values) -> null` | `(0, any)` | allowed |
| `print` | `print(...values) -> null` | `(0, any)` | allowed |
| `input` | `input(prompt = "") -> str` | `(0, 1)` | **blocked** |
| `env` | `env(name, default = "") -> str` | `(1, 2)` | **blocked** |
| `args` | `args() -> list` | `(0, 0)` | allowed |
| `exit` | `exit(code = 0) -> null` | `(0, 1)` | **blocked** |
| `read_file` | `read_file(path) -> str` | `(1, 1)` | **blocked** |
| `write_file` | `write_file(path, text) -> null` | `(2, 2)` | **blocked** |
| `exists` | `exists(path) -> bool` | `(1, 1)` | **blocked** |
| `list_dir` | `list_dir(path = ".") -> list[str]` | `(0, 1)` | **blocked** |
| `make_dir` | `make_dir(path) -> bool` | `(1, 1)` | **blocked** |
| `remove_file` | `remove_file(path) -> bool` | `(1, 1)` | **blocked** |
| `is_file` | `is_file(path) -> bool` | `(1, 1)` | **blocked** |
| `is_dir` | `is_dir(path) -> bool` | `(1, 1)` | **blocked** |
| `path_join` | `path_join(...parts) -> str` | `(1, any)` | allowed |
| `path_dir` | `path_dir(path) -> str` | `(1, 1)` | allowed |
| `path_base` | `path_base(path) -> str` | `(1, 1)` | allowed |
| `path_ext` | `path_ext(path) -> str` | `(1, 1)` | allowed |
| `now` | `now() -> float` | `(0, 0)` | allowed |
| `sleep` | `sleep(seconds) -> null` | `(1, 1)` | **blocked** |
| `iso_time` | `iso_time(epoch = null) -> str` | `(0, 1)` | allowed |
| `time_ms` | `time_ms() -> int` | `(0, 0)` | allowed |
| `parse_iso` | `parse_iso(iso_str) -> float` | `(1, 1)` | allowed |
| `http_get` | `http_get(url, timeout = 15) -> str` | `(1, 2)` | **blocked** |
| `http_post` | `http_post(url, body = "", headers = null, timeout = 15) -> str` | `(1, 4)` | **blocked** |
| `http_request` | `http_request(method, url, body = null, headers = null, timeout = 15) -> map` | `(2, 5)` | **blocked** |
| `log_info` | `log_info(msg, fields = null) -> null` | `(1, 2)` | allowed |
| `log_warn` | `log_warn(msg, fields = null) -> null` | `(1, 2)` | allowed |
| `log_error` | `log_error(msg, fields = null) -> null` | `(1, 2)` | allowed |
| `run_cmd` | `run_cmd(argv, timeout = 15) -> map` | `(1, 2)` | **blocked** (opt-in) |
| `db_open` | `db_open(path = ":memory:") -> int` | `(0, 1)` | **blocked** |
| `db_exec` | `db_exec(db_id, sql, params = null) -> int` | `(2, 3)` | **blocked** |
| `db_query` | `db_query(db_id, sql, params = null) -> list[map]` | `(2, 3)` | **blocked** |
| `db_close` | `db_close(db_id) -> bool` | `(1, 1)` | **blocked** |
| `spawn` | `spawn(fn, args = null) -> int` | `(1, 2)` | **blocked** |
| `await_task` | `await_task(task_id, timeout = 30) -> any` | `(1, 2)` | **blocked** |
| `await_all` | `await_all(task_ids, timeout = 30) -> list` | `(1, 2)` | **blocked** |

## Types & Conversions

| Function | Signature | Arity (min, max) |
|---|---|---|
| `type` | `type(value) -> str` | `(1, 1)` |
| `str` | `str(value) -> str` | `(1, 1)` |
| `num` | `num(value) -> num` | `(1, 1)` |
| `int` | `int(value) -> int` | `(1, 1)` |
| `float` | `float(value) -> float` | `(1, 1)` |
| `bool` | `bool(value) -> bool` | `(1, 1)` |
| `to_json` | `to_json(value) -> str` | `(1, 1)` |
| `from_json` | `from_json(str) -> any` | `(1, 1)` |

## Collections & Higher-Order Helpers

| Function | Signature | Arity (min, max) |
|---|---|---|
| `len` | `len(value) -> int` | `(1, 1)` |
| `push` | `push(list, value) -> list` | `(2, 2)` |
| `pop` | `pop(list) -> any` | `(1, 1)` |
| `keys` | `keys(map) -> list` | `(1, 1)` |
| `values` | `values(map) -> list` | `(1, 1)` |
| `has` | `has(col, key) -> bool` | `(2, 2)` |
| `range` | `range(end \| start, end [, step]) -> list` | `(1, 3)` |
| `map` | `map(list, fn) -> list` | `(2, 2)` |
| `filter` | `filter(list, fn) -> list` | `(2, 2)` |
| `reduce` | `reduce(list, fn, initial) -> any` | `(2, 3)` |
| `sort` | `sort(list) -> list` | `(1, 1)` |
| `reverse` | `reverse(list \| str) -> list \| str` | `(1, 1)` |
| `slice` | `slice(str \| list, start, end = null) -> str \| list` | `(2, 3)` |
| `contains` | `contains(str \| list, item) -> bool` | `(2, 2)` |

## Strings

| Function | Signature | Arity (min, max) |
|---|---|---|
| `upper` | `upper(str) -> str` | `(1, 1)` |
| `lower` | `lower(str) -> str` | `(1, 1)` |
| `trim` | `trim(str) -> str` | `(1, 1)` |
| `split` | `split(str, sep = " ") -> list` | `(1, 2)` |
| `join` | `join(list, sep = "") -> str` | `(1, 2)` |
| `replace` | `replace(str, old, new) -> str` | `(3, 3)` |
| `starts_with` | `starts_with(str, prefix) -> bool` | `(2, 2)` |
| `ends_with` | `ends_with(str, suffix) -> bool` | `(2, 2)` |
| `regex_match` | `regex_match(pattern, text) -> bool` | `(2, 2)` |
| `regex_find` | `regex_find(pattern, text) -> list` | `(2, 2)` |
| `regex_replace` | `regex_replace(pattern, repl, text) -> str` | `(3, 3)` |

## Math & Utilities

| Function | Signature | Arity (min, max) |
|---|---|---|
| `sum` | `sum(list) -> num` | `(1, 1)` |
| `min` | `min(...values \| list) -> any` | `(1, any)` |
| `max` | `max(...values \| list) -> any` | `(1, any)` |
| `abs` | `abs(num) -> num` | `(1, 1)` |
| `floor` | `floor(num) -> int` | `(1, 1)` |
| `ceil` | `ceil(num) -> int` | `(1, 1)` |
| `round` | `round(num, digits = 0) -> num` | `(1, 2)` |
| `sqrt` | `sqrt(num) -> float` | `(1, 1)` |
| `clamp` | `clamp(x, lo, hi) -> num` | `(3, 3)` |
| `enumerate` | `enumerate(list) -> list` | `(1, 1)` |
| `zip` | `zip(a, b) -> list` | `(2, 2)` |
| `unique` | `unique(list) -> list` | `(1, 1)` |
| `flatten` | `flatten(list) -> list` | `(1, 1)` |
| `get` | `get(map, key, default = null) -> any` | `(2, 3)` |
| `merge` | `merge(map_a, map_b) -> map` | `(2, 2)` |

## Deterministic AI / ML & Tensor Primitives (NumPy-Accelerated + Zero-Dep Fallback)

| Function | Signature | Arity (min, max) | Notes |
|---|---|---|---|
| `ml_backend` | `ml_backend() -> str` | `(0, 0)` | Returns `"torch-cuda"`, `"torch-cpu"`, `"numpy"`, or `"pure-python"`. |
| `set_backend` | `set_backend(name) -> str` | `(1, 1)` | Switches backend: `"auto"`, `"torch"`, `"numpy"`, or `"pure-python"`. |
| `seed` | `seed(n) -> null` | `(1, 1)` | Resets per-runtime PRNG (`default: 42`). |
| `shuffle` | `shuffle(list) -> list` | `(1, 1)` | Returns shuffled copy using PRNG. |
| `batch` | `batch(list, size) -> list` | `(2, 2)` | Splits list into chunks of `size > 0`. |
| `tensor` | `tensor(list) -> tensor` | `(1, 1)` | Slotted 1D or rectangular 2D float tensor. |
| `zeros` | `zeros(shape \| rows, cols) -> tensor` | `(1, 4)` | Shape list `[r, c]` or explicit dims. |
| `ones` | `ones(shape \| rows, cols) -> tensor` | `(1, 4)` | Shape list `[r, c]` or explicit dims. |
| `randn` | `randn(shape, scale = 0.1) -> tensor` | `(1, 2)` | Gaussian samples from seeded PRNG. |
| `shape` | `shape(tensor \| list) -> list` | `(1, 1)` | Returns dimension list. |
| `check_shape` | `check_shape(tensor \| list, expected_shape) -> tensor` | `(2, 2)` | Raises `ValueError` on mismatch; chainable via `\|>`. |
| `assert_finite` | `assert_finite(value, label = "value") -> value` | `(1, 2)` | Rejects `NaN`/`Inf` in numbers, lists, or tensors. |
| `transpose` | `transpose(tensor2d) -> tensor` | `(1, 1)` | 2D matrix transpose. |
| `matmul` | `matmul(a, b) -> tensor` | `(2, 2)` | 2D matrix multiplication `(m, k) @ (k, n)`. |
| `t_add` | `t_add(a, b) -> tensor` | `(2, 2)` | Elementwise add with scalar or row-bias broadcast. |
| `t_sub` | `t_sub(a, b) -> tensor` | `(2, 2)` | Elementwise subtract with scalar or row-bias broadcast. |
| `t_mul` | `t_mul(a, b) -> tensor` | `(2, 2)` | Elementwise multiply with scalar or row-bias broadcast. |
| `relu` | `relu(tensor \| list) -> tensor` | `(1, 1)` | Elementwise `max(0, x)`. |
| `sigmoid` | `sigmoid(tensor \| list \| num) -> tensor \| float` | `(1, 1)` | Clamped numerically stable sigmoid. |
| `softmax` | `softmax(tensor \| list) -> list` | `(1, 1)` | Max-shifted numerically stable softmax. |
| `dot` | `dot(a, b) -> float` | `(2, 2)` | Flat vector dot product (length checked). |
| `norm` | `norm(a) -> float` | `(1, 1)` | Euclidean L2 norm. |
| `l2_normalize` | `l2_normalize(a) -> list` | `(1, 1)` | Unit-length vector normalization. |
| `cosine_sim` | `cosine_sim(a, b) -> float` | `(2, 2)` | Cosine similarity (`0.0` for zero vectors). |
| `standardize` | `standardize(tensor2d) -> map` | `(1, 1)` | Zero-mean unit-variance scaling (`{data, mean, std}`). |
| `mean` | `mean(tensor \| list) -> float` | `(1, 1)` | Arithmetic mean. |
| `argmax` | `argmax(tensor \| list) -> int` | `(1, 1)` | Index of maximum element. |
| `mse_loss` | `mse_loss(pred, target) -> float` | `(2, 2)` | Finite-checked mean squared error. |
| `accuracy` | `accuracy(pred, target) -> float` | `(2, 2)` | Classification accuracy (0.5 threshold on binary targets). |
| `train_linear` | `train_linear(X, y, lr = 0.05, epochs = 200) -> map` | `(2, 4)` | Analytic MSE gradient descent; returns `{loss, weights, bias, epochs, backend}`. |
| `train_mlp` | `train_mlp(X, y, hidden = 8, lr = 0.05, epochs = 300) -> map` | `(2, 5)` | Deterministic 2-layer ReLU MLP with analytic backprop. |
| `train_mlp_adam` | `train_mlp_adam(X, y, hidden = 16, lr = 0.01, epochs = 300) -> map` | `(2, 5)` | 2-layer ReLU MLP with Adam optimizer (Python + JS). |
| `train_test_split` | `train_test_split(X, y, test_ratio = 0.2) -> map` | `(2, 3)` | Seeded train/test dataset split. |
| `one_hot` | `one_hot(labels, num_classes) -> list[list[float]]` | `(2, 2)` | Integer class index to one-hot float vectors. |
| `cross_entropy_loss` | `cross_entropy_loss(probs, targets) -> float` | `(2, 2)` | Clamped finite-checked cross-entropy loss. |
| `predict_mlp` | `predict_mlp(model, x) -> float \| list` | `(2, 2)` | Forward inference on a model map from `train_mlp`. |
| `save_model` | `save_model(model, path) -> str` | `(2, 2)` | Save model map as portable JSON (**blocked** in sandbox). |
| `load_model` | `load_model(path) -> map` | `(1, 1)` | Load portable JSON model map (**blocked** in sandbox). |

## Sandbox Blocked Functions

In `--safe` / `sandbox=True` mode, calling any of these raises `E3011`:
`await_all`, `await_task`, `db_close`, `db_exec`, `db_open`, `db_query`, `env`, `exists`, `exit`, `http_get`, `http_post`, `http_request`, `input`, `is_dir`, `is_file`, `list_dir`, `load_model`, `make_dir`, `read_file`, `remove_file`, `run_cmd`, `save_model`, `sleep`, `spawn`, `write_file`.
