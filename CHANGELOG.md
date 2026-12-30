# Changelog

All notable changes to Chisa follow [Semantic Versioning](https://semver.org/). Alpha releases (`-alpha.N`) are kept separate from stable `1.0.0`.

## [0.8.2-beta.1] - 2026-12-30

### Fixed
- **Correctness regression in pipeline fusion (`chisa/codegen_py.py`, `chisa/__init__.py`):** `collect_shadowed_names()` now detects any redefined `sum`, `map`, or `filter` (top-level `fn`/`let`/`const`/`struct`, function/method parameters, `for` variables, `catch` variables, `use` aliases, wildcard `use`, and host `env`/`functions` keys) and disables generator fusion when shadowed, restoring 100% parity across Interpreter, Fast Compiled, Python 3, and Node.js.
- Keyed `_COMPILE_CACHE` by shadowed builtin names so host-injected `sum`/`map`/`filter` cannot reuse a fused cached code object.
- Added regression test `test_pipeline_fusion_respects_shadowed_builtins` covering all 4 engines + host overrides.
- Changed `fib(22)` AST interpreter benchmark in `benchmarks/bench_suite.py` from `runs=1` to `runs=3` so every reported speedup uses a multi-run median.

## [0.8.1-beta.1] - 2026-12-30

### Fixed
- Formatted all shipped `examples/*.chisa` canonically so `python -m chisa fmt --check examples/*.chisa` passes 6/6, and enforced it in CI.
- Restored `fib(22)` AST interpreter timing inside `benchmarks/bench_suite.py` so every speedup claim in docs is directly reproduced by running the script.

### Performance
- Added zero-allocation `filter`/`map`/`sum` generator fusion in `codegen_py.py` (`1.08 ms` / `0.4 KiB` vs native Python `1.09 ms` / `0.4 KiB`).
- Skipped redundant `__c_truthy(...)` wrappers on comparison operators inside `IfStmt` and fused `filter` conditions, cutting `fib(22)` from `22.25 ms` down to `7.09 ms` (`1209x` faster than AST interp, `2.39x` of native Python).

## [0.8.0-beta.1] - 2026-12-30

### Changed
- Promoted package classifier in `pyproject.toml` from `3 - Alpha` to `4 - Beta` (`0.8.0b1`).
- Published official GitHub prerelease assets (`.vsix`, reproducible archives, `bench-report.json`, `SHA256SUMS.txt`).

### Added
- AST optimization pass (`chisa/optimizer.py`): constant folding and safe proven-numeric `+` specialization (`docs/COMPILER_OPT.md`).
- ML upgrades across Python & JS: `train_mlp_adam` (Adam optimizer), `train_test_split`, `one_hot`, and `cross_entropy_loss`.
- Starter registry (`registry_seed/`) with 3 tested packages (`strkit`, `statkit`, `envkit`) plus `scripts/build_registry_seed.py` and `scripts/sync_advisories.py`.
- 50 MiB tar decompression-bomb guard in `chisa/pkg.py`.
- Automated security self-audit suite (`tests/test_security_audit.py`) and `docs/SECURITY_AUDIT_REPORT.md`.
- End-to-end stdio LSP subprocess integration test, complete VS Code Marketplace metadata (`editors/vscode/`), `docs/TUTORIAL.md`, and CI `--json` benchmark artifact uploads.

## [0.7.0-alpha.1] - 2026-12-30

### Added
- Self-hostable HTTP package registry server (`chisa/registry_server.py`, `chisa pkg serve`, `Dockerfile`) with Bearer auth, immutable version enforcement (`409`), safe archive path validation, `/api/publish`, and `/api/advisory`.
- Cryptographic package signing (`chisa pkg keygen|sign|verify-sig`, `publish_remote`): zero-dep HMAC-SHA256 + optional asymmetric Ed25519 via `cryptography`.
- `struct` declarations with typed default fields and `self` methods (full parity across Interpreter, Fast Compiled, Python 3, and ES6+ JS) + `examples/structs_and_methods.chisa`.
- Comment-preserving formatter pass in `chisa/formatter.py` keeping standalone and trailing `#` comments cleanly and idempotently.
- Async native `fetch()` JS output (`chisa build --target js --async-js`, `transpile_js(..., async_mode=True)`).
- Zero-dependency VS Code `.vsix` builder (`scripts/build_vsix.py`), `editors/vscode/README.md`, and `.github/workflows/release.yml` tag release automation.
- Documentation for self-hosting & signing in `docs/REGISTRY.md`.

## [0.6.0-alpha.1] - 2026-12-30

### Security
- Closed sandbox escape where `use` imports bypassed `--safe` and `allowed_paths` (`E3011` / `E3012`).
- Added `chisa.security.SecurityPolicy` with `timeout_sec` (`E3096`), `allowed_paths` traversal/symlink guards (`E3012`), `allow_net` / scheme & size limits (`E3013`, `max_http_bytes`), `max_file_bytes`, and opt-in `allow_process` with `shell=False` list-only `run_cmd` (`E3014`).
- Package extraction rejects absolute paths, `..` traversal, symlinks, hardlinks, device nodes, and lifecycle install scripts.

### Added
- Gradual type system module (`chisa/types.py`): optional (`T?`), union (`A | B`), and generic container (`list[T]`, `map[K, V]`) parsing, static checking, and runtime validation.
- Extended standard library (`chisa/stdlib_ext.py`): filesystem helpers (`list_dir`, `make_dir`, `remove_file`, `is_file`, `is_dir`, `path_join`, `path_dir`, `path_base`, `path_ext`), datetime (`time_ms`, `parse_iso`), HTTP (`http_request`, `http_post`), structured logging (`log_info`, `log_warn`, `log_error`), list-argv `run_cmd`, parameterized SQLite (`db_open`, `db_exec`, `db_query`, `db_close`), and thread-pool concurrency (`spawn`, `await_task`, `await_all`).
- Zero-dependency package manager (`chisa/pkg.py`, `chisa pkg ...`): SemVer solver, conflict detection, canonical SHA-256 `chisa.lock`, reproducible `.chpkg.tar.gz` packer, local/HTTPS registry index client, advisory audit, and `chisa_modules/` import resolution.
- Full LSP upgrades (`textDocument/definition`, `textDocument/documentSymbol`, `textDocument/rename`, identifier-span diagnostic ranges) and VS Code LSP client (`editors/vscode/extension.js` + snippets).
- CLI commands `chisa lint`, `chisa pkg`, security flags (`--timeout`, `--allow-path`, `--no-net`, `--allow-process`), and REPL commands (`:help`, `:clear`, `:ast`, `:check`, `:py`, `:js`).
- Reproducible multi-runtime benchmark suite (`benchmarks/bench_suite.py`) comparing Chisa interp, fast compiled, Python target, JS target, native Python, and native JS.
- Full 20-topic documentation suite (`docs/`), governance files (`CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `ROADMAP.md`), issue/PR templates, and expanded test suite (`tests/test_v6_production.py`).

### Fixed
- `bundler.py`: Full recursive AST child traversal fixing missed nested `const`/type contracts (e.g., inside `BinaryExpr`, `InterpString`, `ThrowStmt`) and nested `use` bundling inside `if`/`fn`/`for`/`while`/`try`.
- `codegen_py.py`: Fixed `RangeExpr` using `_list(_range(_int(...)))` instead of shadowable `list`/`range`/`int`, added `_ChTensor` formatting in `__c_fmt`, prevented closure-wrapper transform from breaking `break`/`continue`/`return` inside loops, and improved inner-function line mapping.
- `formatter.py`: Propagated `depth` into nested expressions (`match`, `fn`, literals).
- `__init__.py`: Added bounded SHA-256 compiled-code cache (`_COMPILE_CACHE_MAX = 64`) and guaranteed cleanup of SQLite/thread handles.

## [0.5.0] - 2026-12-30
- Added stdio LSP server (`chisa lsp`), VS Code grammar scaffold, PyTorch optional GPU backend (`set_backend`), `accuracy`, `save_model`, `load_model`, and full standalone Python/JS ML/MLP parity.

## [0.4.0] - 2026-12-30
- Added nested fast-path contract checks, line mapping, static type checking (`E4008`, `W4004`), standalone `use` bundling, optional NumPy ML backend, `train_mlp`/`predict_mlp`/`standardize`, and regex/datetime/HTTP/collection helpers.

## [0.3.0] - 2026-12-30
- Switched default execution to in-process native CPython compilation (`--engine fast`, 9.9x faster than AST interpreter) and added deterministic ML tensor core.

## [0.2.0] - 2026-12-30
- Added slotted AST/tokens/scopes, O(1) range loops, cross-language diagnostic suggestions, `--strict`, `fmt --check`, and `--safe` sandbox.

## [0.1.0] - 2026-12-30
- Initial open-source release with interpreter, Python 3 transpiler, ES6+ JS transpiler, checker, formatter, AST JSON, and spec JSON.
