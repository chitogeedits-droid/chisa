"""Reproducible benchmark suite comparing:
1. Chisa AST interpreter
2. Chisa fast compiled (in-process CPython)
3. Chisa compiled -> Python (in-process exec & subprocess)
4. Chisa compiled -> JavaScript (Node.js subprocess)
5. Native Python
6. Native JavaScript (Node.js subprocess)

Reports median of multiple runs after 1 warmup run, plus peak Python memory via tracemalloc.
"""

from __future__ import annotations

import platform
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa

HAS_NODE = shutil.which("node") is not None


def measure(label: str, fn, *, runs: int = 5) -> tuple[float, float]:
    fn()  # warmup
    times: list[float] = []
    peak_kib = 0.0
    for _ in range(runs):
        tracemalloc.start()
        t0 = time.perf_counter()
        fn()
        dt = (time.perf_counter() - t0) * 1000.0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        times.append(dt)
        peak_kib = max(peak_kib, peak / 1024.0)
    med = statistics.median(times)
    print(f"{label:40s}  median={med:7.2f} ms  peak={peak_kib:8.1f} KiB")
    return med, peak_kib


def main() -> None:
    print(f"Environment: Python {platform.python_version()} | {platform.system()} {platform.release()} | Node={HAS_NODE}")
    if HAS_NODE:
        nv = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
        print(f"Node version: {nv}")
    print("-" * 80)

    # Workload 1: 100,000-iteration integer loop
    ch_loop = """
fn run_sum(n)
  let total = 0
  for i in 0..n
    total += i
  end
  return total
end
return run_sum(100000)
"""
    native_py_loop = """
def run_sum(n):
    total = 0
    for i in range(n):
        total += i
    return total
assert run_sum(100000) == 4999950000
"""
    native_js_loop = """
function runSum(n) {
  let total = 0;
  for (let i = 0; i < n; i++) total += i;
  return total;
}
if (runSum(100000) !== 4999950000) process.exit(1);
"""
    py_code = chisa.compile_python(ch_loop.replace("return run_sum(100000)", "say(run_sum(100000))"))
    py_obj = compile(py_code, "<bench_py>", "exec")

    print("[Workload 1: 100k local integer loop]")
    measure("1. Chisa AST interpreter", lambda: chisa.run(ch_loop, engine="interp"), runs=3)
    measure("2. Chisa fast compiled (cached)", lambda: chisa.run(ch_loop, engine="fast"), runs=5)
    measure("3. Chisa -> Python (in-process)", lambda: exec(py_obj, {}), runs=5)
    measure("5. Native Python (in-process)", lambda: exec(compile(native_py_loop, "<nat>", "exec"), {}), runs=5)
    if HAS_NODE:
        js_code = chisa.compile_js(ch_loop.replace("return run_sum(100000)", "say(run_sum(100000))"))
        measure("4. Chisa -> JS (Node subprocess)", lambda: subprocess.run(["node", "-"], input=js_code, capture_output=True, text=True), runs=3)
        measure("6. Native JS (Node subprocess)", lambda: subprocess.run(["node", "-"], input=native_js_loop, capture_output=True, text=True), runs=3)

    # Workload 2: Compile overhead (lex + parse + codegen)
    print("\n[Workload 2: Pipeline script compilation time]")
    pipe_src = (ROOT / "examples" / "pipeline.chisa").read_text(encoding="utf-8")
    measure("compile_python(pipeline.chisa)", lambda: chisa.compile_python(pipe_src), runs=10)
    measure("compile_js(pipeline.chisa)", lambda: chisa.compile_js(pipe_src), runs=10)
    measure("check(pipeline.chisa)", lambda: chisa.check(pipe_src), runs=10)

    # Workload 3: Collection pipeline (map/filter/sum over 2,000 items)
    ch_pipe = """
let res = 0..2000
  |> filter(fn(x) => x % 2 == 0)
  |> map(fn(x) => x * 3)
  |> sum()
return res
"""
    nat_py_pipe = lambda: sum(x * 3 for x in range(2000) if x % 2 == 0)
    print("\n[Workload 3: 2,000-item filter/map/sum pipeline]")
    measure("Chisa AST interpreter", lambda: chisa.run(ch_pipe, engine="interp"), runs=3)
    measure("Chisa fast compiled (cached)", lambda: chisa.run(ch_pipe, engine="fast"), runs=5)
    measure("Native Python comprehension", nat_py_pipe, runs=10)

    # Workload 4: ML linear training (200x16, 200 epochs)
    print(f"\n[Workload 4: train_linear(200x16, 200 epochs), backend={chisa.ml_backend()}]")
    ml_src = "seed(42)\nlet X = randn([200, 16], 0.5)\nlet y = randn([200], 0.5)\nreturn train_linear(X, y, 0.05, 200)\n"
    measure("Chisa fast (active backend)", lambda: chisa.run(ml_src, engine="fast"), runs=5)

    # Workload 5: Recursive Fibonacci(22) (function call + frame overhead)
    print("\n[Workload 5: Recursive fib(22)]")
    ch_fib = "fn fib(n)\n  if n <= 1\n    return n\n  end\n  return fib(n - 1) + fib(n - 2)\nend\nreturn fib(22)\n"
    def nat_fib(n: int) -> int:
        return n if n <= 1 else nat_fib(n - 1) + nat_fib(n - 2)
    measure("Chisa AST interpreter", lambda: chisa.run(ch_fib, engine="interp"), runs=2)
    measure("Chisa fast compiled (cached)", lambda: chisa.run(ch_fib, engine="fast"), runs=3)
    measure("Native Python", lambda: nat_fib(22), runs=5)


if __name__ == "__main__":
    main()
