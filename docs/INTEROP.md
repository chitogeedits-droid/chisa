# Interoperability & API Reference

## Python Interoperability

Embed Chisa scripts in any Python 3.10+ application:

```python
import chisa

result = chisa.run(
    'say("hi", user); return bonus |> boost()',
    env={"user": "alpha_user", "bonus": 21},
    functions={"boost": lambda x: x * 2},
    policy=chisa.SecurityPolicy.for_sandbox(max_steps=10_000, timeout_sec=2.0),
)
```

Transpile to standalone Python 3:

```bash
chisa build app.chisa --target python -o app.py
python app.py
```

`use` imports (both relative and `chisa_modules/` packages) are bundled automatically into `app.py`.

## JavaScript Interoperability

Transpile to self-contained ES6+ JavaScript (runs in Node.js, Bun, Deno, browsers, and edge workers):

```bash
chisa build app.chisa --target js -o app.js
node app.js
```

Cross-runtime notes:
- Core language features, pipelines, `match`, closures, JSON, regex, math, path helpers, logging, and ML/MLP training (`train_linear`, `train_mlp`, `predict_mlp`, `standardize`, `accuracy`, `softmax`, `cosine_sim`) run identically in Node.js and Python.
- Filesystem (`read_file`, `write_file`, `exists`, `list_dir`, `make_dir`, `remove_file`, `save_model`, `load_model`), `env`, `args`, and `exit` require Node.js APIs.
- `http_*`, `run_cmd`, `db_*`, and `spawn`/`await_*` throw clear runtime errors in JS targets (use Python/interpreter runtimes or wrap native JS `fetch`/APIs).

## Python API Reference

| Symbol | Signature | Description |
|---|---|---|
| `chisa.run` | `run(source, *, file, env, functions, write_fn, cli_args, max_steps, max_call_depth, max_collection_len, timeout_sec, allowed_paths, allow_net, allow_process, sandbox, policy, engine)` | Execute Chisa code and return trailing expression or `return` value |
| `chisa.eval_code` | `eval_code(source, **kwargs)` | Alias for `run` |
| `chisa.compile_python` | `compile_python(source, file="<stdin>") -> str` | Bundle & transpile to standalone Python 3 |
| `chisa.compile_js` | `compile_js(source, file="<stdin>") -> str` | Bundle & transpile to standalone ES6+ JavaScript |
| `chisa.check` | `check(source, file="<stdin>") -> list[Diagnostic]` | Parse & statically type-check |
| `chisa.format_code` | `format_code(source, file="<stdin>") -> str` | Format to canonical Chisa style |
| `chisa.parse_ast` | `parse_ast(source, file="<stdin>") -> dict` | Serialize parsed AST to JSON-compatible dict |
| `chisa.get_spec` | `get_spec() -> dict` | Machine-readable language specification |
| `chisa.ml_backend` | `ml_backend() -> str` | Active ML backend (`torch-cuda`, `torch-cpu`, `numpy`, `pure-python`) |
| `chisa.SecurityPolicy` | dataclass | Capability and resource-limit policy |
| `chisa.Interpreter` | class | Stateful AST interpreter with `.run()`, `.set_var()`, `.define_fn()`, `.close()` |
| `chisa.bundle_program` | `bundle_program(prog, file="<stdin>") -> Program` | Recursively inline `use` imports |
