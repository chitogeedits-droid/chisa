---
name: chisa-lang
description: Write, check, format, run, transpile, embed, and train deterministic ML models with the Chisa programming language (.chisa / .csa). Use whenever working on Chisa files, invoking the chisa CLI, embedding Chisa inside Python, targeting standalone Python or JavaScript output, or converting scripts to Chisa.
---

# Chisa Language Skill (`chisa-lang`)

Chisa (`.chisa` / `.csa`, v0.7.0-alpha.1) is a zero-dependency programming language built to be unambiguous for both humans and AI agents. Every block ends with `end` (no indentation traps), scripts support `struct` with `self` methods, run via cached CPython compilation (`--engine fast`, default), bundle `use` modules and `chisa_modules/` packages into standalone Python 3 or ES6+ JavaScript (including `--async-js` native `fetch()`), enforce gradual types (`T?`/`A | B`/`list[T]`/`map[K, V]`) and `SecurityPolicy`, ship `chisa pkg` (with self-hostable registry server + HMAC/Ed25519 signing), and include `chisa lsp` + VS Code `.vsix` packaging.

Repository: `https://github.com/chitogeedits-droid/chisa`

## Install / Setup

Requires Python 3.10+ (no external packages).

```bash
git clone https://github.com/chitogeedits-droid/chisa.git
cd chisa
pip install -e .
chisa --version
```

## Mandatory AI Workflow

Always follow this loop when generating or editing Chisa code:

1. **Discover exact live spec (when unsure of signatures or limits):**
   ```bash
   chisa spec --json
   ```
2. **Write the `.chisa` file** using the rules and syntax below.
3. **Validate statically (treat warnings as errors):**
   ```bash
   chisa check script.chisa --strict --json
   ```
   Fix every reported diagnostic using its `code`, `hint`, and `suggestion` fields. Re-run until exit code is `0` (`[]` JSON output).
4. **Normalize formatting:**
   ```bash
   chisa fmt -w script.chisa
   # or verify only in CI:
   chisa fmt --check script.chisa
   ```
5. **Execute or build:**
   ```bash
   chisa run --safe script.chisa          # sandboxed (untrusted or AI-generated code)
   chisa run script.chisa                 # default fast native compiled mode
   chisa run --engine interp script.chisa # direct AST interpreter
   chisa build script.chisa --target python -o out.py
   chisa build script.chisa --target js -o out.js
   ```

For stdin checks without writing temp files:

```bash
chisa check - --strict --json < script.chisa
chisa eval 'say(2 + 2)' --safe --json-errors
```

## Core Syntax Rules

1. Close every block (`fn`, `if`, `for`, `while`, `try`, `match`) with `end`. Indentation is cosmetic.
2. Declare bindings with `let` (mutable) or `const` (immutable). Assignment to an undeclared name fails (`E4002` / `E3002`).
3. Use `and`, `or`, `not` for logic.
4. Use `#` for single-line comments.
5. Use `else if` for chained branches.
6. Interpolate expressions inside quotes with `"{expr}"`; escape literal braces with `\{` and `\}`.
7. Use `fn(x) => expr` for single-expression lambdas and `fn(x) ... end` for multi-line lambdas.
8. Pipe values left-to-right with `|>`; multi-line pipelines work cleanly across newlines.
9. Ranges are `a..b` (exclusive) and `a..=b` (inclusive). `for i in a..b` uses `O(1)` memory.
10. Print with `say(...)` (alias: `print(...)`).
11. Valid optional type annotations: `any`, `num`, `int`, `float`, `str`, `bool`, `list`, `map`, `tensor`, `fn`, `null`, plus `T?`, `A | B`, `list[T]`, `map[K, V]`.

## Cross-Language Mistakes to Avoid

| Do NOT write | Write in Chisa | Diagnostic |
|---|---|---|
| `&&` / `\|\|` / `!` | `and` / `or` / `not` | `E1007` |
| `===` / `!==` | `==` / `!=` | `E1007` |
| `// comment` | `# comment` | `E1007` |
| `def f()` / `function f()` / `func f()` | `fn f()` | `E2010` |
| `elif` / `elsif` | `else if` | `E2010` |
| `var x = 1` | `let x = 1` | `E2010` |
| `None` / `undefined` / `nil` | `null` | `W4002` |
| `True` / `False` | `true` / `false` | `W4002` |
| `console.log(x)` | `say(x)` | `W4002` |
| `length(x)` | `len(x)` | `W4002` |

## Minimal Grammar

```text
program    := stmt*
let_stmt   := ("let" | "const") IDENT (":" TYPE)? "=" expr
fn_decl    := "fn" IDENT "(" params ")" ("->" TYPE)? ("=>" expr | stmt* "end")
if_stmt    := "if" expr stmt* ("else if" expr stmt*)* ("else" stmt*)? "end"
for_stmt   := "for" IDENT "in" expr stmt* "end"
while_stmt := "while" expr stmt* "end"
try_stmt   := "try" stmt* "catch" IDENT? stmt* "end"
match_expr := "match" expr ("case" (expr | "_") ("=>" expr | stmt*))+ "end"
pipe_expr  := expr "|>" call_or_fn
interp_str := "text {expr} text"
```

## Copy-Paste Patterns

### Functions, Pipelines, Match, and Errors

```chisa
# Bindings and optional gradual types
const SCALE: int = 2
let nums: list = [1, 2, 3, 4, 5]

fn summarize(values: list) -> map
  let evens = values
    |> filter(fn(x) => x % 2 == 0)
    |> map(fn(x) => x * SCALE)
  return { count: len(evens), total: sum(evens) }
end

fn label_status(code: int) -> str
  return match code
    case 200 => "OK"
    case 404 => "Not Found"
    case _ => "Status {code}"
  end
end

try
  let report = summarize(nums)
  if report.count == 0
    throw "no even numbers"
  end
  say(label_status(200), to_json(report))
catch err
  say("error:", err)
end
```

### Deterministic AI / ML Training and Inference

Chisa includes slotted float tensors with automatic NumPy acceleration (`ml_backend()` returns `"numpy"`, `"torch-cuda"`, `"torch-cpu"`, or `"pure-python"`; switch with `set_backend(...)`) and numeric guards. Call `seed(n)` before randomized steps, assert tensor shapes with `check_shape`, guard outputs with `assert_finite`, evaluate with `accuracy`, and persist portable JSON weights with `save_model` / `load_model`. Use `train_linear` for linear regression or `train_mlp` / `predict_mlp` for nonlinear 2-layer neural networks.

```chisa
seed(42)

# Learn y = 2*x1 + 3*x2 + 1
let X = tensor([[1, 0], [0, 1], [1, 1], [2, 1], [1, 2], [3, 2]]) |> check_shape([6, 2])
let y = tensor([3, 4, 6, 8, 9, 13]) |> check_shape([6])

let model = train_linear(X, y, 0.08, 400)
assert_finite(model.loss, "training loss")

let pred = dot([4, 1], model.weights) + model.bias
say("loss:", round(model.loss, 6), "pred:", round(pred, 2))

# Numerically stable embedding ranking
let scores = [
  cosine_sim([1, 2, 0], [1, 2, 0]),
  cosine_sim([1, 2, 0], [0, 0, 1]),
  cosine_sim([1, 2, 0], [2, 3, 0]),
]
let probs = softmax(scores)
say("top:", argmax(probs), "p:", round(max(probs), 3))
```

### Embedding Inside Python

Use `sandbox=True` with explicit caps whenever running generated or untrusted scripts:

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
assert result == 42
```

Other Python helpers: `chisa.check(src)`, `chisa.format_code(src)`, `chisa.compile_python(src)`, `chisa.compile_js(src)`, `chisa.parse_ast(src)`, `chisa.get_spec()`.

## Choosing an Execution Engine or Target

| Mode | When to use | Notes |
|---|---|---|
| `chisa run file.chisa` (`--engine fast`, default) | Fastest local execution | Compiles in-process to native CPython bytecode. |
| `chisa run --safe file.chisa` | Untrusted or AI-generated code | Forces AST interpreter with `max_steps=100000`, `max_call_depth=128`, `max_collection_len=50000`, and blocks host I/O (`E3011`). |
| `chisa run --engine interp file.chisa` | Strict runtime checks or `use` modules | Automatic fallback also triggers for `const`/type annotations, `use` imports, and custom resource caps. |
| `chisa build file.chisa --target python` | Standalone Python 3 deployment | Emits self-contained `.py` with zero Chisa dependency. |
| `chisa build file.chisa --target js` | Node, Bun, Deno, browser, edge | Emits ES6+ `.js`. File/env/args APIs work under Node and stay unavailable in browsers. |

Note: `use "./module"` and bare `use "pkg_name"` (`chisa_modules/`) bundle automatically into standalone `--target python` and `--target js` builds with cycle detection (`E3009`). In `--safe` mode, `use`, filesystem, HTTP, SQLite, `run_cmd`, `save_model`/`load_model`, and `spawn` are blocked (`E3011`). Run `chisa lsp` for editor support and `chisa pkg` for SHA-256 lockfile package management.

## Diagnostic Codes and Fixes

| Code | Meaning | Fix |
|---|---|---|
| `E1007` | Cross-language operator or comment (`&&`, `\|\|`, `!`, `===`, `!==`, `//`) | Apply `suggestion` (`and`, `or`, `not`, `==`, `!=`, `#`). |
| `E2010` | Cross-language keyword (`def`, `function`, `func`, `elif`, `elsif`, `var`) | Replace with `fn`, `else if`, or `let`. |
| `E3002` | Undefined variable at runtime | Check spelling (`suggestion`) or declare with `let name = ...`. |
| `E3003` | Reassigning a `const` at runtime | Change declaration to `let`. |
| `E3004` | Runtime type annotation mismatch | Match value type or widen annotation (e.g. `num`, `any`). |
| `E3011` | Host I/O blocked in sandbox mode | Remove I/O call or run without `--safe` / `sandbox=True`. |
| `E3097` | Call depth limit exceeded | Add or fix recursive base case. |
| `E3098` | Collection or range length limit exceeded | Shrink literal/range or raise `max_collection_len`. |
| `E3099` | Step limit exceeded | Remove infinite loop or raise `max_steps`. |
| `E4002` | Static assignment to undefined variable | Declare with `let` before assigning or fix typo. |
| `E4003` | Static reassignment to `const` | Change `const` to `let`. |
| `E4004` | Duplicate function parameter | Rename duplicate parameter. |
| `E4005` | `return` outside function | Move inside `fn ... end`. |
| `E4006` | `break` / `continue` outside loop | Move inside `for` / `while`. |
| `E4007` | Wrong argument count (arity error) | Match signature printed in `hint` or check `references/stdlib.md`. |
| `E4008` | Static type mismatch against annotation | Match the annotated variable, parameter, or return type. |
| `W4001` | Unknown type annotation | Use one of the 11 valid types listed above. |
| `W4002` | Potentially undefined identifier | Fix typo / cross-language name or declare with `let`. |
| `W4003` | Unreachable code after `return`/`break`/`continue`/`throw` | Remove dead statements. |
| `W4004` | Typed function may exit without returning a value | Add `return` on every branch. |

## Reference

- Full built-in function catalog, exact arities, ML/tensor signatures, and sandbox blocklist: [references/stdlib.md](references/stdlib.md)
- Live machine-readable spec: `chisa spec --json`
