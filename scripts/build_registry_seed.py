"""Build and publish the 3 real starter packages into registry_seed/."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from chisa import pkg as chisa_pkg

STARTERS = {
    "strkit": (
        "1.0.0",
        "String helpers for slugs, truncation, padding, and snake_case.",
        '''fn slugify(text: str) -> str
  let s = text |> lower() |> trim()
  let dashed = regex_replace("[^a-z0-9]+", "-", s)
  return regex_replace("^-|-$", "", dashed)
end

fn truncate(text: str, limit: int = 40) -> str
  if len(text) <= limit
    return text
  end
  return slice(text, 0, limit) + "..."
end

fn snake_case(text: str) -> str
  return lower(regex_replace("[^A-Za-z0-9]+", "_", trim(text)))
end
''',
    ),
    "statkit": (
        "1.0.0",
        "Descriptive statistics helpers (median, variance, std_dev, percentile).",
        '''fn median(xs: list) -> float
  let s = sort(xs)
  let n = len(s)
  if n == 0
    throw "median() expects non-empty list"
  end
  let mid = floor(n / 2)
  if n % 2 == 1
    return float(s[mid])
  end
  return (s[mid - 1] + s[mid]) / 2
end

fn variance(xs: list) -> float
  let m = mean(xs)
  return mean(map(xs, fn(x) => (x - m) ** 2))
end

fn std_dev(xs: list) -> float => sqrt(variance(xs))
''',
    ),
    "envkit": (
        "1.0.0",
        "Typed environment/config map helpers with required-key validation.",
        '''fn require_key(cfg: map, key: str) -> any
  if not has(cfg, key)
    throw "Missing required config key: {key}"
  end
  return cfg[key]
end

fn get_bool(cfg: map, key: str, fallback: bool = false) -> bool
  if not has(cfg, key)
    return fallback
  end
  let v = lower(str(cfg[key]))
  return v == "true" or v == "1" or v == "yes"
end

fn get_int(cfg: map, key: str, fallback: int = 0) -> int
  if not has(cfg, key)
    return fallback
  end
  return int(cfg[key])
end
''',
    ),
}


def build_seed() -> None:
    reg_dir = ROOT / "registry_seed"
    reg_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        for name, (ver, desc, code) in STARTERS.items():
            pd = tp / name
            pd.mkdir()
            chisa_pkg.save_manifest(pd, {
                "name": name,
                "version": ver,
                "description": desc,
                "license": "MIT",
                "entry": "main.chisa",
                "dependencies": {},
            })
            (pd / "main.chisa").write_text(code, encoding="utf-8")
            res = chisa_pkg.publish_to_registry(pd, reg_dir)
            print(f"published {res['name']}@{res['version']} {res['integrity']}")


if __name__ == "__main__":
    build_seed()
