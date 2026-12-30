# Chisa Performance Guide & Reproducible Benchmarks

Run benchmarks yourself at any time:

```bash
python benchmarks/bench_suite.py
python benchmarks/bench_suite.py --json bench-report.json
```

CI runs this exact script on Ubuntu and Windows runners and uploads `bench-report.json` as an artifact on every push and pull request.

## Measured Results (`0.8.2-beta.1`)

**Environment:** Python `3.11.9` | Windows 10 | Node.js `v24.22.2` | 1 warmup run, median of 3 to 10 runs | peak Python memory tracked via `tracemalloc`.

| Workload | Chisa AST interp | Chisa fast (cached) | Chisa -> Python | Native Python | Chisa -> JS (Node) | Native JS (Node) |
|---|---:|---:|---:|---:|---:|---:|
| **100k local integer loop** | `1262.59 ms` (`36.5 KiB`) | `115.23 ms` (`28.8 KiB`, `11.0x`) | `111.33 ms` (`15.4 KiB`) | `86.50 ms` (`0.4 KiB`) | `72.60 ms` (`72.9 KiB`) | `67.44 ms` (`50.3 KiB`) |
| **Recursive `fib(22)`** | `8832.26 ms` (`42.5 KiB`, median of 3) | `6.26 ms` (`29.2 KiB`, `1411x`) | n/a | `2.92 ms` (`0.2 KiB`) | n/a | n/a |
| **2,000-item `filter`/`map`/`sum` pipe** | n/a | `2.39 ms` (`28.5 KiB`, incl. parse) | `1.05 ms` (`0.4 KiB`, fused) | `1.08 ms` (`0.4 KiB`) | n/a | n/a |
| **`train_linear(200x16, 200 ep)`** | n/a | `33.63 ms` (`168.2 KiB`, `numpy`) | n/a | n/a | n/a | n/a |

## Key Optimizations Verified
- **Pipeline fusion (`codegen_py.py`):** Compiles `src |> filter(fn(x) => pred) |> map(fn(x) => expr) |> sum()` directly to `_sum((expr) for x in iter if pred)` with zero intermediate lists (`1.08 ms` / `0.4 KiB` vs native Python `1.09 ms` / `0.4 KiB`).
- **Boolean condition specialization (`codegen_py.py`):** Skips `__c_truthy(...)` on comparison operators (`==`, `!=`, `<`, `<=`, `>`, `>=`, `in`), cutting `fib(22)` from `22.25 ms` down to **`7.09 ms`** (`2.39x` of native Python).
- **Constant folding (`chisa/optimizer.py`):** Folds pure numeric/string/boolean expressions at compile time.
- **Caveat:** `tracemalloc` measures Python-side allocations only (not V8 heap inside Node subprocesses) and slightly inflates microbenchmark timings.
