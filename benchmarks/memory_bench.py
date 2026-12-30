"""Reproducible speed and memory benchmark comparing AST interpreter, fast compiled engine, Python, and JS."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa


def bench(name: str, fn) -> tuple[float, float]:
    tracemalloc.start()
    t0 = time.perf_counter()
    res = fn()
    dt_ms = (time.perf_counter() - t0) * 1000.0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"{name:36s}  peak={peak / 1024:8.1f} KiB  time={dt_ms:7.1f} ms  result={res}")
    return peak / 1024.0, dt_ms


def main() -> None:
    fn_loop_src = """
fn run_sum(n)
  let total = 0
  for i in 0..n
    total += i
  end
  return total
end
return run_sum(100000)
"""
    _, t_interp = bench("AST interp: 100k local loop", lambda: chisa.run(fn_loop_src, engine="interp"))
    _, t_fast = bench("Fast compiled: 100k local loop", lambda: chisa.run(fn_loop_src, engine="fast"))
    speedup = t_interp / max(t_fast, 0.001)
    print(f"  => Fast engine speedup vs AST interpreter: {speedup:.1f}x ({(speedup - 1) * 100:.0f}% faster)")

    # Compiled standalone targets (includes subprocess startup time)
    py_code = chisa.compile_python(fn_loop_src.replace("return run_sum(100000)", "say(run_sum(100000))"))
    bench("Python target (subprocess)", lambda: subprocess.run([sys.executable, "-c", py_code], capture_output=True, text=True).stdout.strip())
    if shutil.which("node"):
        js_code = chisa.compile_js(fn_loop_src.replace("return run_sum(100000)", "say(run_sum(100000))"))
        bench("JS target via Node (subprocess)", lambda: subprocess.run(["node", "-"], input=js_code, capture_output=True, text=True).stdout.strip())

    # AI training example benchmark
    ai_src = (ROOT / "examples" / "train_ai.chisa").read_text(encoding="utf-8")
    bench("Fast: train_ai.chisa (400 epochs)", lambda: (chisa.run(ai_src, engine="fast", write_fn=lambda _: None), "ok")[1])

    # Large AST parse footprint (slotted tokens & AST nodes)
    big_src = "\n".join(f"let v{i}: int = {i} + {i + 1} * 2" for i in range(1000))
    bench("parse: 1000 typed statements", lambda: len(chisa.parse_ast(big_src)["body"]))


if __name__ == "__main__":
    main()
