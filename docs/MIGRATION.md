# Chisa Migration Guide

## Upgrading to `0.6.0-alpha.1`

### From `0.5.0`
- **No breaking syntax changes.** Existing `.chisa` / `.csa` programs continue to run unchanged.
- **Security hardening behavior change:** `use` imports are now blocked when `sandbox=True` / `--safe` (`E3011`) and checked against `allowed_paths` (`E3012`). Bundle ahead of time with `chisa build` or allow explicit paths if needed.
- **New strict type checks:** Existing code using optional (`T?`), union (`A | B`), or generic (`list[T]`, `map[K, V]`) annotations now validates elements statically (`E4008`) and at runtime (`E3004`). Fix any mismatched literals or widen to `any`.
- **`run_cmd` opt-in:** Subprocess execution is disabled by default; pass `--allow-process` or `SecurityPolicy(allow_process=True)` with a list-of-strings `argv`.

### From `0.1.0` - `0.4.0`
- Default execution engine is now `--engine fast` (in-process CPython compilation with SHA-256 code cache). Use `--engine interp` if you explicitly want AST execution without policy flags.
- Standalone Python and JS builds now support `use` bundling and tree-shaken ML/MLP preludes automatically.
- `chisa lsp` replaces manual `chisa check --json` polling for editors; VS Code extension files live under `editors/vscode/`.

### Coming from Python or JavaScript
| Python / JS | Chisa |
|---|---|
| `def f():` / `function f() {}` | `fn f() ... end` |
| `elif` / `else if () {}` | `else if` |
| `&&`, `||`, `!` | `and`, `or`, `not` |
| `===`, `!==` | `==`, `!=` |
| `// comment` | `# comment` |
| `var x = 1` | `let x = 1` |
| `True`, `False`, `None`, `undefined` | `true`, `false`, `null` |
| `print(...)` / `console.log(...)` | `say(...)` |
