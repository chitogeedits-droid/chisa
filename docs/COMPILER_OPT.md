# Chisa Compiler Optimization Pass

Implemented in `chisa/optimizer.py` and executed before fast-path CPython compilation, standalone Python codegen, and standalone JS codegen.

## Current Optimizations

1. **Constant Folding:** Evaluates pure numeric expressions (`2 + 3 * 4 -> 14`), string literal concatenation (`"a" + "b" -> "ab"`), comparisons (`1 < 2 -> true`), and unary negation/logic (`not false -> true`) at compile time while preserving exact division-to-int semantics (`6 / 2 -> 3`).
2. **Safe Numeric `+` Specialization (`codegen_py.py`):** Emits raw Python `+` when both operands are proven numeric (numeric literals or `-`/`*`/`%`/`**` expressions), keeping `__c_add` whenever string concatenation is possible (for example `"count: " + 5 -> "count: 5"`).
3. **Tree-Shaken Standalone Preludes:** Emits ML and extended stdlib preludes in Python/JS builds only when referenced.
4. **Bounded SHA-256 Compiled-Code Cache:** Caches up to 64 compiled CPython code objects keyed by `(file, sha256(source))`.
5. **Loop Scope Reuse & `O(1)` Range Loops:** Reuses loop scopes when no nested closure exists and iterates `for i in a..b` without list allocation.
