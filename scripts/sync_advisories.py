"""Merge an external JSON advisory feed cleanly into a Chisa registry index.json."""

from __future__ import annotations

import json
from pathlib import Path
import sys


def sync_advisories(index_path: Path, feed_path: Path) -> int:
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else {"packages": {}, "advisories": []}
    feed = json.loads(feed_path.read_text(encoding="utf-8"))
    incoming = feed if isinstance(feed, list) else feed.get("advisories", [])
    existing = index.setdefault("advisories", [])
    seen = {(a.get("package"), a.get("range"), a.get("title")) for a in existing}
    added = 0
    for adv in incoming:
        key = (adv.get("package"), adv.get("range"), adv.get("title"))
        if key[0] and key[2] and key not in seen:
            existing.append({
                "package": str(adv["package"]),
                "range": str(adv.get("range", "*")),
                "severity": str(adv.get("severity", "high")),
                "title": str(adv["title"]),
            })
            seen.add(key)
            added += 1
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return added


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python scripts/sync_advisories.py <registry/index.json> <advisories_feed.json>")
    n = sync_advisories(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"added {n} advisories")
