# Chisa `0.7.0-alpha.1`

**Chisa** (`.chisa` / `.csa`, `0.6.0-alpha.1`) is a zero-dependency, AI-friendly programming language designed to be unambiguous for both humans and coding agents. Every block closes with `end` (no whitespace traps), scripts execute through an in-process compiled fast path (`9.6x` faster than the AST interpreter on loops, `400x` on `fib(22)`), or transpile cleanly to standalone Python 3 and ES6+ JavaScript (within `1.03x`-`1.17x` of native loop speed).

> **Release status:** `0.7.0-alpha.1` (alpha). Great for scripting, automation, config/rules engines, educational ML, and embedded Python tooling. See [ROADMAP.md](ROADMAP.md) for remaining items before `1.0.0`.

## Highlights

- **Unambiguous syntax + `struct` methods:** `keyword ... end` blocks, `let`/`const`, `struct` with default fields and `self` methods (full parity across Interpreter, Fast, Python, and JS), `|>` pipelines, `"{expr}"` interpolation, `match`, ranges, closures, and `try`/`catch`/`throw`.
- **Gradual type system (`chisa/types.py`):** Optional (`T?`), union (`A | B`), and generic (`list[T]`, `map[K, V]`) annotations checked both statically (`E4008`, `W4004`) and at runtime (`E3004`).
- **Four execution modes:** Cached fast compiled CPython (`--engine fast`, default), policy-enforced AST interpreter (`--engine interp`), standalone Python 3 (`--target python`), and standalone ES6+ JavaScript (`--target js`) with recursive `use` bundling.
- **Expanded standard library:** Filesystem/paths, JSON, regex, datetime, structured logging, HTTP (`http_get`/`http_post`/`http_request`), parameterized SQLite (`db_*`), thread concurrency (`spawn`/`await_task`/`await_all`), opt-in list-argv `run_cmd`, and ML/tensor primitives (NumPy-accelerated, optional PyTorch `matmul`, pure-Python and JS parity).
- **Package manager + self-hosted registry (`chisa pkg`):** SemVer resolver with conflict detection, canonical SHA-256 `chisa.lock`, reproducible `.chpkg.tar.gz` packer, runnable HTTP registry server (`chisa pkg serve` + `Dockerfile`), HMAC-SHA256 and optional Ed25519 signing (`keygen`/`sign`/`verify-sig`), safe tar extraction, forbidden lifecycle scripts, and advisory auditing.
- **Explicit security policy (`SecurityPolicy`):** Sandbox mode (`--safe`), wall-clock timeouts (`E3096`), `allowed_paths` traversal/symlink rejection (`E3012`), `use` import gating in sandbox (`E3011`), network caps (`E3013`), and `shell=False` opt-in subprocesses (`E3014`). See [SECURITY.md](SECURITY.md) for honest CPython threat-model limits.
- **Developer tooling & LSP:** `chisa lsp` (diagnostics, hover, completion, go-to-definition, documentSymbol, rename, formatting), VS Code extension (`editors/vscode/`), `chisa lint`, `chisa fmt --check`, `chisa ast`, `chisa spec --json`, enhanced REPL, and Agent Skill (`skills/chisa-lang/`).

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
