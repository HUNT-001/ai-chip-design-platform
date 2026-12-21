"""Compare re-run Day 11 outputs with the committed Day 11 raw files, ignoring timings.

    python -m research.day12.compare_day11 NEW_DIR [--raw docs/day11/raw] [--out FILE]

Keys about time, machine or revision are dropped before comparing (any key that
contains one of VOLATILE).  Prints each file's verdict and every path that differs.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, List

VOLATILE = ("second", "revision", "environment", "_ms", "ms_", "wall", "time", "started", "finished",
            "overhead", "elapsed", "duration", "machine", "per_s", "rps", "workdir", "tmp")
FILES = ("e2_ava.json", "e4_rca.json", "e6_selection.json", "e7_patch.json")


def strip(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if not any(s in str(k).lower() for s in VOLATILE)}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def comparable(name: str, doc: Any) -> Any:
    """E2's test order and timing-driven rows vary between runs even on main (ties
    among mandatory tests are not ordered), so for E2 only the per-case verdicts
    (correct counts and final states) are compared."""
    if name == "e2_ava.json":
        return {k: {kk: v[kk] for kk in ("correct", "states") if kk in v}
                for k, v in (doc.get("summary") or {}).items() if isinstance(v, dict) and "correct" in v}
    return strip(doc)


def diff(a: Any, b: Any, path: str = "") -> List[str]:
    if type(a) is not type(b):
        return [f"{path}: {str(a)[:80]} != {str(b)[:80]}"]
    if isinstance(a, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}/{k}: only in {'new' if k in b else 'day11'}")
            else:
                out += diff(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} != {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {str(a)[:80]} != {str(b)[:80]}"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("new")
    ap.add_argument("--raw", default="docs/day11/raw")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    report = {}
    for f in FILES:
        p = Path(a.new) / f
        if not p.exists():
            report[f] = {"verdict": "not run"}
            continue
        d = diff(comparable(f, json.loads((Path(a.raw) / f).read_text(encoding="utf-8"))),
                 comparable(f, json.loads(p.read_text(encoding="utf-8"))))
        report[f] = {"verdict": "identical" if not d else f"{len(d)} differences", "differences": d[:50]}
        print(f"{f}: {report[f]['verdict']}")
        for line in d[:20]:
            print("   ", line)
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
