"""E3: graph store vs relational SQL on the same facts, re-run with fresh seeds.

    python -m research.day11.exp_graphsql --out DIR [--sizes 1000 5000 20000 50000]
                                          [--gen-seeds 11 12] [--param-seed 1111] [--reps 15]
                                          [--sample sample_graph.json(.gz)]

Reuses the Day 4 harness (``ava_graph.bench.run.run_dataset``) unchanged: it
loads the same logical dataset into both sides, checks that all six questions
return identical answers on every parameter set before timing anything, and
alternates which side goes first.  What Day 11 adds:

* two generator seeds per size that Day 4 and Day 9 did not use (they used the
  generator's default), and a fresh parameter seed
* a larger size (50,000 executions)
* the SQL/graph median ratio per question, with each side's p10 and p90 over
  all timed samples, and the ratio repeated across generator seeds, so a
  difference is reported with its spread

What the two sides are: an in-process Python adjacency store (the platform's
GraphStore) and SQLite with every join column indexed.  This is not a
comparison against a graph database server; the result says nothing about Neo4j.
"""
from __future__ import annotations

import argparse
import gc
import gzip
import json
import random
import shutil
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

from ava_graph.bench import generator, run as R
from ava_graph.store import GraphStore

from . import common as C

MAP = {  # brief's query list -> harness question
    "execution -> test -> RTL module": "b2_failure_to_rtl",
    "failure -> affected modules": "b2_failure_to_rtl",
    "commit -> changed files -> dependent tests": "b4_commit_impact",
    "historical regression correlation": "b3_correlate",
    "evidence -> assessment traceability": "b6_evidence_trace",
    "multi-hop failure investigation": "b3_correlate",
    "RTL impact analysis": "b4_commit_impact",
    "root-cause evidence retrieval": "b5_regression",
    "(extra) signature lookup": "b1_lookup",
}


def load_sample(p: Path) -> GraphStore:
    if p.suffix == ".gz":
        tmp = Path(tempfile.mkdtemp()) / "sample_graph.json"
        with gzip.open(p, "rb") as f, open(tmp, "wb") as o:
            shutil.copyfileobj(f, o)
        return GraphStore.load(tmp)
    return GraphStore.load(p)


def ratio_ci(d: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for q, s in d["latency"].items():
        if not s:
            out[q] = None
            continue
        g, q_ = s["graph"]["median_us"], s["sql"]["median_us"]
        out[q] = {"graph_median_us": round(g, 2), "sql_median_us": round(q_, 2),
                  "sql_over_graph": round(q_ / g, 2) if g else None,
                  "graph_p10_p90_us": [round(s["graph"]["p10_us"], 2), round(s["graph"]["p90_us"], 2)],
                  "sql_p10_p90_us": [round(s["sql"]["p10_us"], 2), round(s["sql"]["p90_us"], 2)],
                  "samples_per_side": s["graph"]["n"]}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", type=int, nargs="*", default=[1000, 5000, 20000, 50000])
    ap.add_argument("--gen-seeds", type=int, nargs="*", default=[11, 12])
    ap.add_argument("--param-seed", type=int, default=1111)
    ap.add_argument("--reps", type=int, default=15)
    ap.add_argument("--sample", default="")
    a = ap.parse_args(argv)
    out = Path(a.out)
    res: Dict[str, Any] = {"experiment": "E3-graph-vs-sql", "revision": C.git_rev(),
                           "environment": {**C.environment(), "sqlite": sqlite3.sqlite_version},
                           "reps": a.reps, "param_seed": a.param_seed, "query_map": MAP,
                           "complexity": R.complexity(), "datasets": []}
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as td:
        if a.sample:
            g = load_sample(Path(a.sample))
            d = R.run_dataset("ibex-sample", g, a.reps, a.param_seed, Path(td))
            d.update(category="genuine project executions (Ibex sample, 0 passing runs)",
                     sample_sha256=C.sha256_file(Path(a.sample)), ratios=ratio_ci(d))
            res["datasets"].append(d)
            print("ibex-sample", d["stats"], flush=True)
            del g
        for n in a.sizes:
            for gs in a.gen_seeds:
                g = generator.make(n, seed=gs)
                d = R.run_dataset(f"synthetic-{n}-g{gs}", g, a.reps, a.param_seed, Path(td))
                d.update(category="synthetic controlled fixture", generator_seed=gs, n_exec=n,
                         generator_sizes=generator.sizes_for(n), ratios=ratio_ci(d))
                res["datasets"].append(d)
                print(d["dataset"], d["stats"], {q: (r or {}).get("sql_over_graph") for q, r in d["ratios"].items()},
                      flush=True)
                del g
                gc.collect()
    res["seconds"] = round(time.perf_counter() - t0, 1)
    C.write_json(out / "e3_graphsql.json", res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
