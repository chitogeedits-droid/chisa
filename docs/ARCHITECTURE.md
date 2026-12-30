# Chisa Architecture

## Compiler Pipeline

```text
Source (.chisa/.csa)
  -> Lexer (chisa/lexer.py)         [slotted Tokens, E1007 cross-lang hints]
  -> Parser (chisa/parser.py)       [slotted AST, optional/union/generic types, E2010]
  -> Bundler (chisa/bundler.py)     [recursive `use` + chisa_modules resolution, cycle guard E3009]
  -> Checker (chisa/checker.py)     [gradual types, arity E4007, unreachable W4003, W4004]
  -> Backends:
       1. Fast in-process CPython compile (chisa/__init__.py, SHA-256 cached code objects)
       2. AST Interpreter (chisa/interpreter.py, SecurityPolicy enforcement)
       3. Standalone Python 3 transpiler (chisa/codegen_py.py, tree-shaken ML/ext preludes)
       4. Standalone ES6+ JS transpiler (chisa/codegen_js.py, tree-shaken ML prelude)
```

## Runtime Engines

1. **`--engine fast` (default):** Compiles parsed ASTs to Python bytecode once and caches the compiled code object by `(file, sha256(source))` (bounded to 64 entries). Maps Python tracebacks back to Chisa source lines (`E3002`, `E3006`).
2. **Automatic Policy/Contract Routing:** Whenever `SecurityPolicy.needs_interpreter()` is true (`sandbox`, `max_steps`, `max_call_depth != 256`, `max_collection_len`, `timeout_sec`, `allowed_paths`, `not allow_net`, `allow_process`) or any nested `const`/type annotation/`use` import exists anywhere in the AST (`bundler.has_strict_contracts` / `has_use_stmt`), execution automatically routes through the AST `Interpreter` so no contract or security gate is ever bypassed.
3. **Tree-shaken Standalone Targets:** `collect_called_names()` ensures Python and JS builds only emit the ML or extended stdlib preludes when actually referenced.
4. **Slotted Memory Model:** `Token`, `Diagnostic`, all AST dataclasses, `Environment`, `ChisaFunction`, `Interpreter`, `SecurityPolicy`, and `Tensor` use `slots=True` / `__slots__`. Loops reuse a single scope object when no nested closure exists (`has_nested_fn`), and `for i in a..b` avoids allocating intermediate lists.
