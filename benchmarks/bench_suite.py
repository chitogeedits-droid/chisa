"""Reproducible benchmark suite comparing Chisa runtimes, native Python, and native JS.

Usage:
  python benchmarks/bench_suite.py
  python benchmarks/bench_suite.py --json out.json
"""

from __future__ import annotations

import json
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


def measure(label: str, fn, *, runs: int = 5) -> dict[str, object]:
    fn()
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
    return {"label": label, "median_ms": round(med, 2), "peak_kib": round(peak_kib, 1), "runs": runs}


def main() -> None:
    json_out = ""
    if "--json" in sys.argv:
        idx = sys.argv.index("--json")
        if idx + 1 < len(sys.argv):
            json_out = sys.argv[idx + 1]

    node_ver = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip() if HAS_NODE else None
    report: dict[str, object] = {
        "chisa_version": chisa.VERSION,
        "python_version": platform.python_version(),
        "os": f"{platform.system()} {platform.release()}",
        "node_version": node_ver,
        "ml_backend": chisa.ml_backend(),
        "results": [],
    }
    results: list[dict[str, object]] = report["results"]  # type: ignore[assignment]

    print(f"Chisa {chisa.VERSION} | Python {platform.python_version()} | {platform.system()} {platform.release()} | Node={node_ver}")
    print("-" * 80)

    ch_loop = "fn run_sum(n)\n  let total = 0\n  for i in 0..n\n    total += i\n  end\n  return total\nend\nreturn run_sum(100000)\n"
    nat_py_loop = compile("def run_sum(n):\n  t=0\n  for i in range(n): t+=i\n  return t\nassert run_sum(100000)==4999950000", "<np>", "exec")
    py_obj = compile(chisa.compile_python(ch_loop.replace("return run_sum(100000)", "say(run_sum(100000))")), "<cp>", "exec")
    results.append(measure("1. 100k loop: Chisa AST interp", lambda: chisa.run(ch_loop, engine="interp"), runs=3))
    results.append(measure("1. 100k loop: Chisa fast (cached)", lambda: chisa.run(ch_loop, engine="fast"), runs=5))
    results.append(measure("1. 100k loop: Chisa -> Py (in-proc)", lambda: exec(py_obj, {"__builtins__": __builtins__}), runs=5))
    results.append(measure("1. 100k loop: Native Python", lambda: exec(nat_py_loop, {}), runs=5))
    if HAS_NODE:
        js_code = chisa.compile_js(ch_loop.replace("return run_sum(100000)", "say(run_sum(100000))"))
        nat_js = "function r(n){let t=0;for(let i=0;i<n;i++)t+=i;return t;}if(r(100000)!==4999950000)process.exit(1);"
        results.append(measure("1. 100k loop: Chisa -> JS (Node)", lambda: subprocess.run(["node", "-"], input=js_code, capture_output=True, text=True), runs=3))
        results.append(measure("1. 100k loop: Native JS (Node)", lambda: subprocess.run(["node", "-"], input=nat_js, capture_output=True, text=True), runs=3))

    ch_fib = "fn fib(n)\n  if n <= 1\n    return n\n  end\n  return fib(n - 1) + fib(n - 2)\nend\nreturn fib(22)\n"
    def nat_fib(n: int) -> int:
        return n if n <= 1 else nat_fib(n - 1) + nat_fib(n - 2)
    results.append(measure("2. fib(22): Chisa AST interp", lambda: chisa.run(ch_fib, engine="interp"), runs=3))
    results.append(measure("2. fib(22): Chisa fast (opt+cached)", lambda: chisa.run(ch_fib, engine="fast"), runs=5))
    results.append(measure("2. fib(22): Native Python", lambda: nat_fib(22), runs=5))

    ch_pipe = "return 0..2000 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 3) |> sum()\n"
    ch_pipe_fn = "fn run_p()\n  return 0..2000 |> filter(fn(x) => x % 2 == 0) |> map(fn(x) => x * 3) |> sum()\nend\n"
    pipe_ns = {"__builtins__": __builtins__}
    exec(compile(chisa.compile_python(ch_pipe_fn), "<pipe_py>", "exec"), pipe_ns)
    run_pipe_py = pipe_ns["run_p"]
    results.append(measure("3. pipe(2000): Chisa fast (incl. parse)", lambda: chisa.run(ch_pipe, engine="fast"), runs=5))
    results.append(measure("3. pipe(2000): Chisa -> Py (fused fn)", run_pipe_py, runs=10))
    results.append(measure("3. pipe(2000): Native Python", lambda: sum(x * 3 for x in range(2000) if x % 2 == 0), runs=10))

    ml_src = "seed(42)\nlet X = randn([200, 16], 0.5)\nlet y = randn([200], 0.5)\nreturn train_linear(X, y, 0.05, 200)\n"
    results.append(measure(f"4. train_linear 200x16 ({chisa.ml_backend()})", lambda: chisa.run(ml_src, engine="fast"), runs=5))

    if json_out:
        Path(json_out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote benchmark JSON to {json_out}")


if __name__ == "__main__":
    main()
