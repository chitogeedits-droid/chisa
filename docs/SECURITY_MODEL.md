# Chisa Security Model

## Capability Policy (`chisa.security.SecurityPolicy`)

```python
from pathlib import Path
import chisa

policy = chisa.SecurityPolicy(
    sandbox=False,
    max_steps=50_000,
    max_call_depth=128,
    max_collection_len=20_000,
    timeout_sec=2.0,
    allowed_paths=(Path("./data"),),
    allow_net=False,
    allow_process=False,
)
result = chisa.run(user_code, policy=policy)
```

Preset for untrusted or AI-generated scripts:

```python
policy = chisa.SecurityPolicy.for_sandbox(max_steps=100_000, timeout_sec=5.0)
```

CLI flags: `--safe`, `--max-steps`, `--max-collection-len`, `--timeout`, `--allow-path DIR` (repeatable), `--no-net`, `--allow-process`.

## Security Controls

- **Sandbox blocklist (`E3011`):** Disables filesystem I/O, `use` module imports, `env`, `input`, `exit`, `sleep`, HTTP calls, `run_cmd`, SQLite handles, `save_model`/`load_model`, and `spawn`.
- **Path traversal & symlink defense (`E3012`):** `resolve_checked_path()` rejects null bytes and uses `Path.resolve()` + `relative_to()` against `allowed_paths`. Applies to `read_file`, `write_file`, `exists`, `list_dir`, `make_dir`, `remove_file`, `is_file`, `is_dir`, `save_model`, `load_model`, `db_open` (non-`:memory:`), and `use` imports.
- **Process safety (`E3014`):** `run_cmd()` is disabled by default (`allow_process=False`), requires a list of strings, never uses `shell=True`, and enforces a timeout cap.
- **Network safety (`E3013`):** HTTP calls allow only `http://` and `https://`, cap timeout at 60s, and cap response size via `max_http_bytes` (default 5 MiB).
- **Resource caps:** `max_steps` (`E3099`), `max_call_depth` (`E3097`), `max_collection_len` (`E3098`), `timeout_sec` (`E3096`), and `max_file_bytes` (default 16 MiB).

## Honest Threat-Model Boundaries

Chisa's sandbox enforces policy inside the Chisa interpreter and standard library. It is **not** an OS-level security boundary against:
- Malicious Python callables injected via `chisa.run(..., functions={...})`
- CPython interpreter vulnerabilities or native C extensions (NumPy/PyTorch/SQLite)
- Host-level memory spikes caused by a single huge operation before the next `_tick()` check (e.g. `2 ** 10000000` or huge string multiplication)

For hostile multi-tenant workloads, execute Chisa in a separate OS container, microVM, or resource-limited subprocess (`rlimit`/`cgroups`/seccomp).
