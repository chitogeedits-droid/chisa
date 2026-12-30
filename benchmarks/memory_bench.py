"""Reproducible memory and runtime benchmark for Chisa v0.2.0."""

from __future__ import annotations

from pathlib import Path
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chisa


def bench(name: str, fn) -> None:
    tracemalloc.start()
    t0 = time.perf_counter()
    res = fn()
    dt_ms = (time.perf_counter() - t0) * 1000.0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"{name:34s}  peak={peak / 1024:8.1f} KiB  time={dt_ms:7.1f} ms  result={res}")


def main() -> None:
    # 1. O(1) range loop + loop-scope reuse (100,000 iterations)
    loop_src = """
let total = 0
for i in 0..100000
  total += i
end
return total
"""
    bench("interp: 100k range loop", lambda: chisa.run(loop_src))

    # 2. Large AST parse footprint (slotted tokens & AST nodes)
    big_src = "\n".join(f"let v{i}: int = {i} + {i + 1} * 2" for i in range(1000))
    bench("parse: 1000 typed statements", lambda: len(chisa.parse_ast(big_src)["body"]))

    # 3. Closure-safe loop (must capture per-iteration value accurately)
    clos_src = """
let fns = []
for i in 0..20
  push(fns, fn() => i)
end
return fns[7]() + fns[19]()
"""
    bench("interp: closure capture in loop", lambda: chisa.run(clos_src))

    # 4. Transpiled Python codegen size
    bench("codegen_py: 100k range loop", lambda: len(chisa.compile_python(loop_src)))
    bench("codegen_js: 100k range loop", lambda: len(chisa.compile_js(loop_src)))


if __name__ == "__main__":
    main()
