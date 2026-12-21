"""Day 12: latency of analysis ops on the first request, warm, and right after a write.

    cd <checkout> && python <this file> --out FILE [--sizes 500 2000 8000] [--reps 21] [--label NAME]

Run it from the checkout to measure: the platform code is imported from the
current directory, so the same script measures main and the Day 12 branch.
perf9 (unchanged) reports warm medians and throughput; this adds the two cases
a per-revision cache does not help, so they aren't hidden:

* first: the first request on a freshly built graph;
* after_write: the next request after one property write to an execution
  (the write bumps the graph revision, so derived history is recomputed).

Synthetic graphs from ava_graph.bench.generator (seed 4); real timings.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.getcwd())

from ava_graph import api  # noqa: E402
from ava_graph.bench import generator as G  # noqa: E402
from ava_graph.bench import perf9  # noqa: E402

OPS = ("recommend_tests", "change_impact", "assess_risk", "plan_campaign", "regression_events", "cluster_failures")


def ms(fn):
    t = time.perf_counter()
    r = fn()
    return (time.perf_counter() - t) * 1000, r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", type=int, nargs="+", default=[500, 2000, 8000])
    ap.add_argument("--reps", type=int, default=21)
    ap.add_argument("--label", default="")
    a = ap.parse_args(argv)
    rows = []
    for n in a.sizes:
        g = G.make(n)
        svc = api.GraphService(g, perf9.TOK, rate_per_minute=10 ** 9)
        args = perf9.graph_args(g)
        xid = sorted(g.of_kind("Execution"))[0]
        key = {"id": g.nodes[xid]["props"]["id"]}
        row = {"executions": n, "ops": {}}
        for i, op in enumerate(OPS):
            call = lambda: svc.handle("r", {"op": op, "args": args[op]})  # noqa: E731
            first, r = ms(call)
            warm = [ms(call)[0] for _ in range(a.reps)]
            g.upsert_node("Execution", key, {"perf_note": f"write-{n}-{i}"})
            after_write, _ = ms(call)
            row["ops"][op] = {"ok": r["ok"], "first_ms": round(first, 2), "warm_median_ms": round(statistics.median(warm), 2),
                              "warm_min_ms": round(min(warm), 2), "warm_max_ms": round(max(warm), 2),
                              "after_write_ms": round(after_write, 2), "reps": a.reps}
        rows.append(row)
        print(json.dumps({"executions": n, **{op: [v["first_ms"], v["warm_median_ms"], v["after_write_ms"]]
                                              for op, v in row["ops"].items()}}), flush=True)
        del g, svc
    rev = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    doc = {"experiment": "Day 12 first-request and after-write latency", "label": a.label, "commit": rev,
           "data": "bench.generator synthetic graphs (seed 4)", "python": platform.python_version(),
           "cpus": os.cpu_count(), "rows": rows}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
