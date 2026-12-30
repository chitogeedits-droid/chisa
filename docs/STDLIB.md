# Chisa Standard Library Reference (v0.6.0-alpha.1)

Run `chisa spec --json` for the live machine-readable catalog with exact arities and return types.

## Module Overview

| Area | Functions | Python / Interp | Standalone JS |
|---|---|---|---|
| I/O & Process | `say`, `print`, `input`, `env`, `args`, `exit` | Full | Node for `env`/`args`/`exit`; browser console fallback |
| Filesystem & Paths | `read_file`, `write_file`, `exists`, `list_dir`, `make_dir`, `remove_file`, `is_file`, `is_dir`, `path_join`, `path_dir`, `path_base`, `path_ext` | Full (checked by `allowed_paths`) | Node FS + pure-JS path helpers |
| JSON & Types | `to_json`, `from_json`, `type`, `str`, `num`, `int`, `float`, `bool` | Full | Full |
| Collections | `len`, `push`, `pop`, `keys`, `values`, `has`, `range`, `map`, `filter`, `reduce`, `sort`, `reverse`, `slice`, `contains`, `enumerate`, `zip`, `unique`, `flatten`, `get`, `merge` | Full | Full |
| Strings & Regex | `upper`, `lower`, `trim`, `split`, `join`, `replace`, `starts_with`, `ends_with`, `regex_match`, `regex_find`, `regex_replace` | Full | Full |
| Math & Date/Time | `sum`, `min`, `max`, `abs`, `floor`, `ceil`, `round`, `sqrt`, `clamp`, `now`, `sleep`, `iso_time`, `parse_iso`, `time_ms` | Full | Full |
| Logging | `log_info`, `log_warn`, `log_error` (optional structured JSON fields map) | Full (stderr) | Full (stderr/console) |
| HTTP Networking | `http_get`, `http_post`, `http_request` (scheme/timeout/max-byte guarded) | Full (`urllib`) | Throws clear runtime error (sync JS limitation) |
| Subprocess | `run_cmd(argv, timeout)` (list-only args, `shell=False` always, requires `allow_process=True`) | Opt-in only | Throws clear runtime error |
| SQLite Database | `db_open`, `db_exec`, `db_query`, `db_close` (parameterized `?` bindings, checked paths) | Full (`sqlite3`) | Throws clear runtime error |
| Concurrency | `spawn`, `await_task`, `await_all` (4-worker thread pool) | Full | Throws clear runtime error |
| AI / ML & Tensors | `ml_backend`, `set_backend`, `seed`, `shuffle`, `batch`, `tensor`, `zeros`, `ones`, `randn`, `shape`, `check_shape`, `assert_finite`, `transpose`, `matmul`, `t_add`, `t_sub`, `t_mul`, `relu`, `sigmoid`, `softmax`, `dot`, `norm`, `l2_normalize`, `cosine_sim`, `standardize`, `mean`, `argmax`, `mse_loss`, `accuracy`, `train_linear`, `train_mlp`, `predict_mlp`, `save_model`, `load_model` | Full (NumPy / optional PyTorch `matmul` / pure-Python) | Full JS Float64 parity (Node for `save_model`/`load_model`) |

All host-sensitive functions enforce `SecurityPolicy` and raise `E3011` in `--safe` mode.
