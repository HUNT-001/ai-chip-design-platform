"""E6: test selection at equal budgets, re-run on fresh seeds with paired statistics.

    python -m research.day11.exp_selection --out DIR [--seeds 501-510] [--no-execute]

Reuses ``ava_graph.campaign.benchmark.evaluate_seed`` unchanged.  For each seed
it builds a history on the tinysoc-c fixture, commits each of ten changes,
runs **every** test on the changed tree (those runs are the labels, never shown
to a strategy), and scores each strategy's selection against the runs.  A
strategy "detects" a fault only if a test it selected actually failed on the
changed tree.  With execution on, the combined plan of each scenario is also
run through the Day 8 scheduler, which gives the AVA lifecycle data used by E2.

Day 11 adds fresh seeds (Day 8 used 7 and 201-203) and paired comparisons:
for each budget, the per-seed mean recall difference between the combined
strategy and each other strategy, with a bootstrap interval that resamples
seeds (scenarios within a seed share a history, so seeds are the unit).
"""
from __future__ import annotations

import argparse
import statistics
import time
from pathlib import Path
from typing import Any, Dict, List

from ava_graph.campaign import benchmark as BM
from ava_graph.campaign import optimize as O

from . import common as C


def _seeds(s: str) -> List[int]:
    a, b = s.split("-") if "-" in s else (s, s)
    return list(range(int(a), int(b) + 1))


def paired(rows: List[Dict[str, Any]], ref: str = "combined") -> Dict[str, Any]:
    det = [r for r in rows if r["positives"]]
    seeds = sorted({r["seed"] for r in det})
    out: Dict[str, Any] = {}
    budgets = sorted(det[0]["at_budget"]) if det else []
    for b in budgets:
        for s in O.STRATEGIES:
            if s == ref:
                continue
            per_seed = []
            for sd in seeds:
                rs = [r for r in det if r["seed"] == sd]
                d = [r["at_budget"][b][ref]["recall"] - r["at_budget"][b][s]["recall"] for r in rs]
                per_seed.append(statistics.mean(d))
            out[f"{b}:{ref}-{s}"] = {"recall_diff": C.bootstrap_mean(per_seed), "sign_test_seeds": C.sign_test(per_seed)}
    return out


def by_budget(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    det = [r for r in rows if r["positives"]]
    out: Dict[str, Any] = {}
    for b in sorted(det[0]["at_budget"]) if det else []:
        out[b] = {}
        for s in O.STRATEGIES:
            rec = [r["at_budget"][b][s]["recall"] for r in det]
            hit = sum(bool(r["at_budget"][b][s]["detected_any"]) for r in det)
            out[b][s] = {"recall_mean": round(statistics.mean(rec), 3), "detected": C.rate(hit, len(det))}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", default="501-510")
    ap.add_argument("--no-execute", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    seeds = _seeds(a.seeds)
    rows: List[Dict[str, Any]] = []
    for sd in seeds:
        rows += BM.evaluate_seed(sd, execute=not a.no_execute)
        print(f"seed {sd} done ({time.perf_counter() - t0:.0f}s)", flush=True)
    res = {"experiment": "E6-test-selection", "category": "synthetic controlled fixture",
           "revision": C.git_rev(), "environment": C.environment(), "seeds": seeds,
           "strategies": list(O.STRATEGIES), "budgets": [f"{int(b * 100)}%" for b in BM.BUDGETS],
           "engine_imports_fixture": BM.engine_imports(), "summary": BM.summarize(rows),
           "by_budget": by_budget(rows), "paired": paired(rows), "per_scenario": rows,
           "limitations": BM.LIMITS, "seconds": round(time.perf_counter() - t0, 1)}
    C.write_json(Path(a.out) / "e6_selection.json", res)
    for b, row in res["by_budget"].items():
        print(b, {s: v["recall_mean"] for s, v in row.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
