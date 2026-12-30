"""Example: embedding Chisa directly inside a Python application."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import chisa


def host_bonus(score: int) -> int:
    return score + 10


script = """
let boosted = raw_scores
  |> filter(fn(s) => s >= 50)
  |> map(fn(s) => apply_bonus(s))
say("Boosted scores:", boosted)
return { count: len(boosted), avg: sum(boosted) / len(boosted) }
"""

summary = chisa.run(
    script,
    env={"raw_scores": [30, 55, 70, 90]},
    functions={"apply_bonus": host_bonus},
    max_steps=5000,
)
print("Host received:", summary)
