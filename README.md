# Chisa `0.8.1-beta.1`

**Chisa** (`.chisa` / `.csa`, `0.8.1-beta.1`) is a zero-dependency, AI-friendly programming language designed to be unambiguous for both humans and coding agents. Every block closes with `end` (no whitespace traps), scripts execute through an in-process compiled fast path (`11.0x` faster than the AST interpreter on loops, `1209x` on `fib(22)`), or transpile cleanly to standalone Python 3 and ES6+ JavaScript (fused `filter`/`map`/`sum` pipelines match native Python at `1.08 ms` / `0.4 KiB` vs `1.09 ms` / `0.4 KiB`).

> **Release status:** `0.8.1-beta.1` (Beta). Feature-complete core language, tested LSP + VS Code `.vsix` extension, starter package registry (`registry_seed/`), self-hostable registry server, automated security audit suite, and CI-reproduced benchmarks. See [ROADMAP.md](ROADMAP.md) for remaining gates before `1.0.0` (independent third-party security audit, public hosted registry, and external community adoption).

## Highlights

- **Unambiguous syntax + `struct` methods:** `keyword ... end` blocks, `let`/`const`, `struct` with default fields and `self` methods (full parity across Interpreter, Fast, Python, and JS), `|>` pipelines, `"{expr}"` interpolation, `match`, ranges, closures, and `try`/`catch`/`throw`.
- **Gradual type system (`chisa/types.py`):** Optional (`T?`), union (`A | B`), and generic (`list[T]`, `map[K, V]`) annotations checked both statically (`E4008`, `W4004`) and at runtime (`E3004`).
- **Four execution modes:** Cached fast compiled CPython (`--engine fast`, default), policy-enforced AST interpreter (`--engine interp`), standalone Python 3 (`--target python`), and standalone ES6+ JavaScript (`--target js`) with recursive `use` bundling.
- **Expanded standard library:** Filesystem/paths, JSON, regex, datetime, structured logging, HTTP (`http_get`/`http_post`/`http_request`), parameterized SQLite (`db_*`), thread concurrency (`spawn`/`await_task`/`await_all`), opt-in list-argv `run_cmd`, and ML/tensor primitives (NumPy-accelerated, optional PyTorch `matmul`, pure-Python and JS parity).
- **Compiler optimizer (`chisa/optimizer.py`):** Compile-time constant folding, safe numeric `+` specialization, loop scope reuse, `O(1)` range loops, tree-shaken standalone preludes, and SHA-256 compiled-code caching.
- **ML & AI primitives:** Slotted tensors, NumPy acceleration, optional PyTorch `matmul`, `train_linear`, `train_mlp`, `train_mlp_adam` (Adam optimizer), `train_test_split`, `one_hot`, `cross_entropy_loss`, `standardize`, `accuracy`, `save_model`/`load_model`, and full Python/JS parity.
- **Package ecosystem (`chisa pkg` + `registry_seed/`):** Starter registry with 3 real packages (`strkit`, `statkit`, `envkit`), SemVer solver, conflict detection, SHA-256 `chisa.lock`, reproducible `.chpkg.tar.gz` (50 MiB bomb-guarded), self-hostable HTTP registry (`chisa pkg serve` + `Dockerfile`), advisory sync (`scripts/sync_advisories.py`), and HMAC-SHA256 / Ed25519 signing.
- **Security (`SecurityPolicy` + audit suite):** Sandbox (`--safe`), wall-clock timeouts (`E3096`), `allowed_paths` traversal/symlink rejection (`E3012`), `use` gating (`E3011`), network caps (`E3013`), `shell=False` opt-in `run_cmd` (`E3014`), and automated self-audit (`tests/test_security_audit.py`, [SECURITY_AUDIT_REPORT.md](docs/SECURITY_AUDIT_REPORT.md)).
- **VS Code extension & LSP:** Packaged `.vsix` extension (`scripts/build_vsix.py`, `editors/vscode/`) backed by tested end-to-end stdio LSP (`diagnostics`, `hover`, `completion`, `definition`, `documentSymbol`, `rename`, `formatting`), plus `chisa lint`, comment-preserving `chisa fmt`, enhanced REPL, and Agent Skill (`skills/chisa-lang/`).

## Quickstart

Requires Python 3.10+ (zero mandatory dependencies).

```bash
git clone https://github.com/chitogeedits-droid/chisa.git
cd chisa
pip install -e .

# Optional ML acceleration
pip install -e ".[ml]"   # NumPy
pip install -e ".[gpu]"  # NumPy + PyTorch CUDA/CPU matmul
```

```bash
chisa run examples/hello.chisa
chisa lint examples/pipeline.chisa
chisa fmt --check examples/pipeline.chisa
chisa run --safe --timeout 2 examples/pipeline.chisa
chisa build examples/pipeline.chisa --target python -o pipeline.py
chisa build examples/pipeline.chisa --target js -o pipeline.js
chisa run examples/train_ai.chisa
chisa pkg init --name myapp
chisa lsp
```

## Example

```chisa
const SCALE: int = 2
let scores: list[num] = [1, 2, 3, 4, 5]

fn summarize(values: list[num]) -> map
  let clean = values
    |> filter(fn(x) => x % 2 == 0)
    |> map(fn(x) => x * SCALE)
  return { count: len(clean), total: sum(clean) }
end

say(to_json(summarize(scores)))
```

## Documentation

Full 20-topic index: [docs/INDEX.md](docs/INDEX.md)

- [Getting Started](docs/GETTING_STARTED.md) | [Language Spec](docs/SPEC.md) | [Type System](docs/TYPE_SYSTEM.md)
- [Standard Library](docs/STDLIB.md) | [Package Manager](docs/PACKAGE_MANAGER.md) | [Architecture](docs/ARCHITECTURE.md)
- [Tutorial](docs/TUTORIAL.md) | [Compiler Optimizer](docs/COMPILER_OPT.md) | [Security Audit Report](docs/SECURITY_AUDIT_REPORT.md)
- [Interop & API](docs/INTEROP.md) | [Performance](docs/PERFORMANCE.md) | [Security Model](docs/SECURITY_MODEL.md) | [Registry Server](docs/REGISTRY.md)
- [Migration Guide](docs/MIGRATION.md) | [AI Guide](docs/AI_GUIDE.md) | [Roadmap](ROADMAP.md) | [Changelog](CHANGELOG.md)

## Agent Skill

Install `skills/chisa-lang` into a project's `.agents/skills/` folder:

```bash
mkdir -p .agents/skills && cp -r skills/chisa-lang .agents/skills/chisa-lang
```

```powershell
New-Item -ItemType Directory -Force .agents\skills | Out-Null
Copy-Item -Recurse -Force skills\chisa-lang .agents\skills\chisa-lang
```

## Testing & Benchmarks

```bash
python -m unittest discover -s tests -v
python benchmarks/bench_suite.py
```

## Contributing & Security

- [CONTRIBUTING.md](CONTRIBUTING.md)
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- [SECURITY.md](SECURITY.md)

## License

[MIT](LICENSE)
