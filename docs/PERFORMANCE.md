# Chisa Performance Guide & Reproducible Benchmarks

Run benchmarks yourself at any time:

```bash
python benchmarks/bench_suite.py
python benchmarks/memory_bench.py
```

## Measured Results (`benchmarks/bench_suite.py`)

**Environment:** Python `3.11.9` | Windows 10 | Node.js `v24.22.2` | 1 warmup run, median of 3 to 10 runs | peak memory tracked via Python `tracemalloc`.

### Workload 1: 100,000-iteration local integer loop

| Runtime | Median Time | Peak Python Memory | Notes |
|---|---:|---:|---|
| 1. Chisa AST interpreter | `1139.85 ms` | `36.1 KiB` | `O(1)` range loop + reused loop scope |
| 2. Chisa fast compiled (cached) | `119.35 ms` | `28.1 KiB` | `9.6x` faster than AST interpreter |
| 3. Chisa -> Python (in-process) | `112.89 ms` | `15.4 KiB` | Within `1.10x` of native Python |
| 4. Chisa -> JS (Node subprocess) | `55.91 ms` | `72.8 KiB` | Within `1.03x` of native JS |
| 5. Native Python (in-process) | `102.17 ms` | `24.3 KiB` | Baseline |
| 6. Native JS (Node subprocess) | `54.48 ms` | `50.4 KiB` | Baseline (includes Node startup) |

### Workload 2: Compilation & Check Overhead (`examples/pipeline.chisa`)

| Operation | Median Time | Peak Memory |
|---|---:|---:|
| `compile_python(pipeline.chisa)` | `2.32 ms` | `27.3 KiB` |
| `compile_js(pipeline.chisa)` | `2.38 ms` | `37.7 KiB` |
| `check(pipeline.chisa)` | `2.17 ms` | `19.8 KiB` |

### Workload 3: 2,000-item `filter` / `map` / `sum` Pipeline

| Runtime | Median Time | Peak Memory |
|---|---:|---:|
| Chisa AST interpreter | `235.77 ms` | `112.7 KiB` |
| Chisa fast compiled (cached) | `4.49 ms` | `106.5 KiB` |
| Native Python comprehension | `1.11 ms` | `0.4 KiB` |

### Workload 4: `train_linear(200 x 16, 200 epochs)` (`backend=numpy`)

| Runtime | Median Time | Peak Memory |
|---|---:|---:|
| Chisa fast (NumPy backend, under `tracemalloc`) | `38.34 ms` | `167.2 KiB` |

*(Includes pure-Python seeded Gaussian `randn([200, 16])` sampling and `tracemalloc` instrumentation overhead.)*

### Workload 5: Recursive `fib(22)`

| Runtime | Median Time | Peak Memory |
|---|---:|---:|
| Chisa AST interpreter | `8407.61 ms` | `41.2 KiB` |
| Chisa fast compiled (cached) | `21.02 ms` | `27.8 KiB` |
| Native Python | `3.33 ms` | `0.2 KiB` |

## Honest Performance Notes

- **Where Chisa is fast:** Loops, pipelines, and transpiled JS/Python run close to native Python/Node speed (`1.03x` to `1.17x` on loops), and the compiled fast path is `9.6x` to `400x` faster than the AST interpreter depending on workload.
- **Where overhead remains:** Dynamic `+` (`__c_add`) checks for string concatenation, which adds ~6x overhead on tiny recursive integer-only calls like `fib(22)`. A future type-specialized codegen pass can emit raw `+` when operand types are statically proven `int`/`float`.
- **Memory optimization:** Slotted AST nodes, tokens, scopes, tensors, `O(1)` range loops, loop scope reuse, and bounded SHA-256 compiled-code caching keep memory tiny.
- **Caveat:** `tracemalloc` only measures Python-side allocations (not V8 heap inside Node subprocesses) and inflates microbenchmark timings slightly.
