"""Day 7 evaluation of test selection on mutation events, grounded in real runs.

    python -m ava_graph.intel.selection --out results.json [--seeds 101 102 103 104 105]

For every event of a holdout history in which RTL was mutated, each strategy is
given the graph as it stood *before* the event (runs up to the previous restore
campaign) and the files the event commit changed.  It returns a ranking of all
tests.  The tests that actually failed in the event's campaign (recorded runs,
not predictions) are the positives.

Strategies

* ``random``      expected values for a uniformly random order, computed exactly
* ``dependency``  tests whose last recorded run read a changed file, then the rest
* ``history``     tests ordered by recorded failure count (most first)
* ``day6``        ``recommend_tests`` (mandatory, then high; by diagnostic value), then the rest

Metrics per event, averaged: detection at K (at least one failing test in the top
K), precision at K, recall at K, the size and measured run time of each strategy's
own selection, detected failures per selected test, and redundancy (selected
tests whose recorded source set equals that of a higher-ranked selected test).

A recommendation is not a detection: detection here means the test was run in
the event campaign and failed.  In this fixture every test reads exactly the
modules of its chain, so dependency selection is exact by construction; on a
design whose tests read broad include sets it would not be.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..store import GraphStore
from . import history as H
from . import holdout as HO
from . import recommend as R

SEEDS = (101, 102, 103, 104, 105)
KS = (1, 2, 3)


def _latest_sources(g: GraphStore, test: str) -> List[str]:
    runs = H.executions_of(g, test=test)
    return sorted(H.repo_paths(g, runs[-1]["node"]).values()) if runs else []


def rank_dependency(g: GraphStore, tests: Sequence[str], files: Sequence[str]) -> Dict[str, Any]:
    sel = [t for t in tests if set(_latest_sources(g, t)) & set(files)]
    return {"ranking": sel + [t for t in tests if t not in sel], "selected": sel}


def rank_history(g: GraphStore, tests: Sequence[str], files: Sequence[str]) -> Dict[str, Any]:
    n = {t: sum(1 for f in H.executions_of(g, test=t) if f["outcome"] == "fail") for t in tests}
    rk = sorted(tests, key=lambda t: (-n[t], t))
    return {"ranking": rk, "selected": [t for t in rk if n[t] > 0], "failures": n}


def rank_day6(g: GraphStore, tests: Sequence[str], files: Sequence[str]) -> Dict[str, Any]:
    r = R.recommend_tests(g, files=list(files))
    order = {"mandatory": 0, "high": 1}
    val = {"high": 0, "medium": 1, "low": 2}
    recs = sorted(r["recommendations"], key=lambda x: (order.get(x["priority"], 2),
                                                       val.get(x["diagnostic_value"], 3), x["test"]))
    sel = [x["test"] for x in recs]
    return {"ranking": sel + [t for t in tests if t not in sel], "selected": sel}


def _random_expect(n: int, pos: int, k: int) -> Dict[str, float]:
    hit = 1 - (math.comb(n - pos, k) / math.comb(n, k)) if k <= n else 1.0
    return {"detect": hit, "p": pos / n, "r": min(k, n) / n}


def _metrics(rank: List[str], selected: List[str], fails: set, cost: Dict[str, float],
             sources: Dict[str, tuple]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in KS:
        top = rank[:k]
        hit = len(set(top) & fails)
        out[f"detect@{k}"] = float(hit > 0)
        out[f"p@{k}"] = hit / k
        out[f"r@{k}"] = hit / len(fails) if fails else None
    det = len(set(selected) & fails)
    seen, red = set(), 0
    for t in selected:
        red += sources[t] in seen
        seen.add(sources[t])
    out.update(selected=len(selected), detected=det, missed=len(fails - set(selected)),
               cost_s=round(sum(cost.get(t, 0.0) for t in selected), 4),
               detected_per_test=(det / len(selected)) if selected else None,
               redundancy=(red / len(selected)) if selected else None,
               recall_of_selection=det / len(fails) if fails else None)
    return out


def evaluate(seeds: Sequence[int] = SEEDS) -> Dict[str, Any]:
    events: List[Dict[str, Any]] = []
    for sd in seeds:
        w = HO.build(sd)
        try:
            runs, repo = w["runs"], w["repo"]
            for ev in w["truth"]["events"]:
                if not ev["mutated"]:
                    continue
                cid = ev["campaign"]
                start = next(i for i, (r, _) in enumerate(runs) if r.get("campaign_id") == cid)
                pre = HO.ingest(runs, repo, upto=start)
                cur = [(r, d) for r, d in runs if r.get("campaign_id") == cid]
                first = [r for r, _ in cur if not (r.get("reproduction") or {}).get("of") and r.get("seed") in (1, None)]
                outcome = {r["test"]["id"]: (r.get("execution") or {}).get("outcome") for r in first}
                cost = {r["test"]["id"]: (r.get("execution") or {}).get("duration_s") or 0.0 for r in first}
                fails = {t for t, o in outcome.items() if o == "fail"}
                tests = sorted(outcome)
                files = sorted(ev["mutated"])
                srcs = {t: tuple(_latest_sources(pre, t)) for t in tests}
                row = {"seed": sd, "class": ev["class"], "files": files, "failing": sorted(fails),
                       "tests": len(tests), "strategies": {}}
                for name, fn in (("dependency", rank_dependency), ("history", rank_history), ("day6", rank_day6)):
                    rk = fn(pre, tests, files)
                    row["strategies"][name] = {"ranking": rk["ranking"], "selected": rk["selected"],
                                               **_metrics(rk["ranking"], rk["selected"], fails, cost, srcs)}
                rnd = {}
                for k in KS:
                    e = _random_expect(len(tests), len(fails), k)
                    rnd[f"detect@{k}"], rnd[f"p@{k}"] = e["detect"], e["p"]
                    rnd[f"r@{k}"] = (k / len(tests)) if fails else None
                row["strategies"]["random"] = rnd
                events.append(row)
        finally:
            HO.cleanup(w)
    summary: Dict[str, Dict[str, Any]] = {}
    for name in ("random", "dependency", "history", "day6"):
        vals: Dict[str, List[float]] = {}
        for e in events:
            for k, v in e["strategies"][name].items():
                if isinstance(v, (int, float)) and v is not None and not isinstance(v, bool):
                    vals.setdefault(k, []).append(float(v))
        summary[name] = {k: round(statistics.mean(v), 3) for k, v in vals.items()}
    return {"events": len(events), "seeds": list(seeds),
            "classes": sorted({e["class"] for e in events}),
            "summary": summary, "per_event": events,
            "notes": ["positives are tests that ran in the event campaign and failed (recorded runs)",
                      "random is an exact expectation, not a sample",
                      "dependency selection is exact by construction on this fixture (each test reads only "
                      "its own chain of modules)",
                      "cost is the measured wall-clock of the event campaign's runs of the selected tests; "
                      "the fixture's runs are all about equally fast, so cost tracks the count"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", type=int, nargs="*", default=list(SEEDS))
    a = ap.parse_args(argv)
    res = evaluate(a.seeds)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    for k, v in res["summary"].items():
        print(k, v)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
