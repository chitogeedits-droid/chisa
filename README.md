# Chisa

Chisa (`.chisa` / `.csa`) is a small, zero-dependency programming language built to be unambiguous for both humans and AI tools, and portable across runtimes. Write one script and run it directly, embed it inside Python, or transpile it to standalone Python 3 or ES6+ JavaScript (Node, Bun, Deno, browsers, and edge workers).

## Why Chisa

- **No whitespace traps:** Every block closes cleanly with `end`. Indentation never changes program meaning when code is pasted across chats, notebooks, JSON payloads, or LLM prompts.
- **Readable pipelines:** Native `|>` pipe operator, string interpolation `"{name}"`, `match` expressions, ranges (`0..10`, `0..=10`), and first-class closures.
- **Optional gradual types:** Annotate variables and functions (`let count: num = 0`, `fn add(a: num, b: num) -> num`) when clarity helps, or omit types for quick scripts.
- **Runs anywhere:** Execute with the built-in interpreter or emit self-contained Python or JavaScript with zero external dependencies.
- **Fast native execution (`--engine fast`, default):** Compiles Chisa straight to native CPython bytecode in-process (zero subprocess overhead; measured **9.9x / 891% faster** than the AST interpreter on a 100k loop, and **~20x faster** when compiled to Node.js), with full nested AST contract detection (`const`, type annotations, `use` imports) and line-mapped runtime errors (`E3002`, `E3006`).
- **Auto-accelerated AI/ML core (optional NumPy, zero-dep fallback):** Slotted float tensors plus `ml_backend`, `train_linear`, `train_mlp`, `predict_mlp`, `standardize`, `l2_normalize`, `matmul`, `softmax`, `cosine_sim`, `check_shape`, and `assert_finite`. Automatically accelerates via NumPy when installed (`pip install ".[ml]"`) and falls back seamlessly to pure Python.
- **Standalone module bundling:** `use "./module"` and `use "./module" as m` work in `chisa run` AND bundle directly into standalone `--target python` and `--target js` builds with cycle detection (`E3009`).
- **Static gradual type checking:** `chisa check --strict` infers literal/operator/function types, rejects annotation mismatches (`E4008`), and warns on typed functions missing a return path (`W4004`).
- **Everyday core stdlib:** Regex (`regex_match`, `regex_find`, `regex_replace`), `iso_time`, `clamp`, `enumerate`, `zip`, `unique`, `flatten`, `get`, `merge`, and sandbox-gated `http_get`.
- **Memory efficient:** Slotted tokens, AST nodes, scopes, tensors, and runtime objects; lazy `const` tracking; loop scope reuse; and `O(1)` memory range loops across the VM, interpreter, Python, and JavaScript.
- **AI-reliable:** Built-in `chisa spec --json` (including arity, common mistakes, and diagnostic codes), `chisa ast --json`, `chisa check --strict --json` (arity checking, unreachable code, typo suggestions, and exact cross-language fix hints for `&&`, `//`, `def`, `elif`, `None`, etc.), `chisa fmt --check`, and `chisa run --safe` sandboxing.

## Quickstart

Requires Python 3.10+. No external packages are needed.

```bash
git clone https://github.com/chitogeedits-droid/chisa.git
cd chisa
pip install -e .
```

Run directly with the interpreter:

```bash
chisa run examples/hello.chisa
chisa examples/pipeline.chisa
chisa eval 'say("2 + 2 =", 2 + 2)'
chisa
```

Compile to standalone Python or JavaScript:

```bash
chisa build examples/pipeline.chisa --target python -o pipeline.py
python pipeline.py

chisa build examples/pipeline.chisa --target js -o pipeline.js
node pipeline.js
```

Check, format, inspect AST, or dump the full machine-readable spec:

```bash
chisa run examples/train_ai.chisa
chisa check examples/structs_and_match.chisa --strict --json
chisa fmt --check examples/pipeline.chisa
chisa run --safe examples/pipeline.chisa
chisa run --engine interp examples/hello.chisa
chisa ast examples/hello.chisa
chisa spec --json
python benchmarks/memory_bench.py
```

## Language Tour

```chisa
# Bindings (mutable and constant, optional types)
let name: str = "Chisa"
const VERSION = "0.1.0"

# Functions (block or arrow, default parameters)
fn greet(who, prefix = "Hello") => "{prefix}, {who}!"
say(greet(name))

# Pipelines and arrow closures
let total = 1..=10
  |> filter(fn(x) => x % 2 == 0)
  |> map(fn(x) => x * x)
  |> sum()
say("even squares sum:", total)

# Maps and match expressions
let resp = { status: 200, ok: true }
let label = match resp.status
  case 200 => "OK"
  case 404 => "Not Found"
  case _ => "Other"
end
say("status:", label)

# Loops and error handling
try
  if not resp.ok
    throw "request failed"
  end
catch err
  say("caught:", err)
end
```

## Embedding Inside Python

Chisa blends into existing Python apps with a tiny API and an optional execution step cap for running untrusted snippets:

```python
import chisa

def double_host(x):
    return x * 2

result = chisa.run(
    'say("hi", user); return bonus |> double()',
    env={"user": "alpha_user", "bonus": 21},
    functions={"double": double_host},
    max_steps=10_000,
    max_call_depth=128,
    max_collection_len=50_000,
    sandbox=True,
)
print(result)  # 42
```

See [examples/embed_python.py](examples/embed_python.py) for a full example.

## Cross-Runtime Parity

All core language features and standard library functions share matching semantics across the interpreter, generated Python, and generated JavaScript (for example, `6 / 2` formats as `3`, `null` and `true`/`false` format consistently, and empty lists/maps are falsy). The test suite in `tests/test_chisa.py` runs programs across all three backends and asserts identical output.

## Limitations in v0.5.0

- `http_get` works in `chisa run` (when not `--safe`) and standalone Python builds; sync JS runtimes raise a clear error.
- Built-in LSP (`chisa lsp`) provides diagnostics, hover, completions, and formatting; VS Code extension scaffold lives in `editors/vscode/`.
- Full ML/MLP training (`train_mlp`, `predict_mlp`, `standardize`, `matmul`, `transpose`, `relu`, `sigmoid`, `mse_loss`, `accuracy`, `save_model`, `load_model`) runs identically in interpreter, fast compiled, standalone Python (NumPy + optional PyTorch GPU via `set_backend("torch")`), and standalone Node.js builds.
- JavaScript `read_file`, `write_file`, `exists`, `env`, `args`, `save_model`, and `load_model` use Node APIs when running under Node and remain unavailable in browser environments.

## Agent Skill

Drop-in Agent Skill for teaching coding agents and humans to write, verify, format, embed, and run Chisa reliably:

- [skills/chisa-lang/SKILL.md](skills/chisa-lang/SKILL.md): concise rules, cross-language mistake table, AI `spec -> check --strict -> fmt -> run` loop, copy-paste patterns, ML recipes, and diagnostic fixes
- [skills/chisa-lang/references/stdlib.md](skills/chisa-lang/references/stdlib.md): exact built-in signatures, arities, ML/tensor primitives, and sandbox blocklist

Install into a project's `.agents/skills/` folder:

```bash
# macOS / Linux
mkdir -p .agents/skills && cp -r skills/chisa-lang .agents/skills/chisa-lang
```

```powershell
# Windows PowerShell
New-Item -ItemType Directory -Force .agents\skills | Out-Null
Copy-Item -Recurse -Force skills\chisa-lang .agents\skills\chisa-lang
```

## Docs

- [docs/SPEC.md](docs/SPEC.md): grammar, types, operators, and standard library catalog
- [docs/AI_GUIDE.md](docs/AI_GUIDE.md): compact prompt reference for AI agents writing Chisa

## Testing

```bash
python -m unittest discover -s tests -v
```

If `node` is installed on `PATH`, transpiled JavaScript parity tests run automatically.

## License

[MIT](LICENSE)
