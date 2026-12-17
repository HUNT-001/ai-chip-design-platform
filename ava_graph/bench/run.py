"""Graph vs SQL benchmark harness.

    python -m ava_graph.bench.run --out docs/graph/bench/raw [--sizes 1000 5000 20000]
                                  [--sample path/to/sample_graph.json] [--reps 15]

For each dataset it:

1. builds the logical dataset (the real sample snapshot, or a SYNTHETIC graph
   from ``generator.make``) and the same facts as relational rows
2. times ingestion into each side (median of 3)
3. measures storage (snapshot JSON, SQLite file) and in-memory size
4. picks 10 parameter sets per question with a fixed seed, checks that both
   sides give identical answers for every one, and stops if any differ
5. warms up, then times every question ``--reps`` rounds x 10 parameters on
   each side, alternating which side goes first each round

Everything measured is written raw to one JSON file; the summary is computed
from that file, never typed in.
"""
from __future__ import annotations

import argparse
import gc
import inspect
import json
import os
import platform
import random
import sqlite3
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Callable, Dict, List

from ..store import GraphStore
from . import generator, graphq, relational


def _canon(x: Any) -> str:
    return json.dumps(x, sort_keys=True, default=list)


def _median_time(fn: Callable[[], Any], n: int = 3) -> float:
    ts = []
    for _ in range(n):
        gc.collect()
        t = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t)
    return statistics.median(ts)


def pick_params(g: GraphStore, rnd: random.Random, k: int = 10) -> Dict[str, List[tuple]]:
    fails = sorted(g.of_kind("Failure"))
    keys = [(g.nodes[f]["props"]["execution"], g.nodes[f]["props"]["index"]) for f in fails]
    sigs = sorted({g.nodes[f]["props"].get("signature") for f in fails} - {None})
    commits = sorted(c for c in g.of_kind("Commit") if g.nodes[c]["props"].get("committed_utc"))
    hdl_commits = [c for c in commits if any(
        g._out.get(f, {}).get("FILE_CONTAINS_MODULE") for f in graphq._outs(g, c, "COMMIT_MODIFIES_FILE"))]
    xs = sorted(g.nodes[x]["props"]["id"] for x in g.of_kind("Execution"))
    # regression parameters: prefer failures that have a baseline, so the
    # question does its full work; record how many do
    with_base = [kk for kk in keys if graphq.b5_regression(g, *kk).get("baseline")]
    reg = with_base if len(with_base) >= k else keys
    take = lambda seq, n=k: rnd.sample(seq, min(n, len(seq)))  # noqa: E731
    return {
        "b1_lookup": [(s,) for s in take(sigs)],
        "b2_failure_to_rtl": take(keys),
        "b3_correlate": [(take(keys, 20),) for _ in range(k)],
        "b4_commit_impact": [(g.nodes[c]["props"]["sha"],) for c in take(hdl_commits or commits)],
        "b5_regression": take(reg),
        "b6_evidence_trace": [(x,) for x in take(xs)],
        "_regression_with_baseline": [len(with_base), len(keys)],
    }


def stats(samples_us: List[float]) -> Dict[str, float]:
    s = sorted(samples_us)
    q = statistics.quantiles(s, n=20)            # 5% steps
    qq = statistics.quantiles(s, n=4)
    return {"n": len(s), "median_us": statistics.median(s), "p10_us": q[1], "p90_us": q[17],
            "p25_us": qq[0], "p75_us": qq[2], "min_us": s[0], "max_us": s[-1],
            "mean_us": statistics.fmean(s), "stdev_us": statistics.pstdev(s)}


def complexity() -> Dict[str, Dict[str, int]]:
    out = {}
    for name in relational.QUERIES:
        out[name] = {
            "graph_lines": len(inspect.getsource(graphq.QUERIES[name]).splitlines()),
            "sql_lines": len(inspect.getsource(relational.QUERIES[name]).splitlines()),
            "sql_statements": inspect.getsource(relational.QUERIES[name]).count("conn.execute"),
            # _ANC is a shared recursive CTE prepended to one statement
            "sql_recursive_ctes": (inspect.getsource(relational.QUERIES[name]).count("UNION")
                                   + inspect.getsource(relational.QUERIES[name]).count("_ANC +")),
        }
    return out


def run_dataset(label: str, g: GraphStore, reps: int, seed: int, workdir: Path) -> Dict[str, Any]:
    res: Dict[str, Any] = {"dataset": label, "stats": {k: v for k, v in g.stats().items()
                                                       if k in ("nodes", "edges")}}
    doc = g.to_dict()
    data = relational.rows(g)
    res["rows"] = {k: len(v) for k, v in data.items()}

    # ingestion
    res["ingest_s"] = {
        "graph_from_snapshot_validated": _median_time(lambda: GraphStore.from_dict(doc)),
        "sql_insert_and_index": _median_time(lambda: relational.load(relational.connect(), data)),
        "rows_from_graph": _median_time(lambda: relational.rows(g)),
    }

    # storage and memory
    snap = workdir / f"{label}.json"
    snap.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    conn = relational.connect()
    relational.load(conn, data)
    dbp = workdir / f"{label}.sqlite"
    if dbp.exists():
        dbp.unlink()
    res["storage_bytes"] = {"graph_snapshot_json": snap.stat().st_size,
                            "sqlite_file": relational.storage_bytes(conn, str(dbp))}
    page = conn.execute("PRAGMA page_size").fetchone()[0] * conn.execute("PRAGMA page_count").fetchone()[0]
    del doc
    gc.collect()
    tracemalloc.start()
    snap_doc = json.loads(snap.read_text(encoding="utf-8"))
    base = tracemalloc.get_traced_memory()[0]
    g2 = GraphStore.from_dict(snap_doc)
    del snap_doc
    gc.collect()
    graph_bytes = tracemalloc.get_traced_memory()[0] - base + 0
    tracemalloc.stop()
    del g2
    res["memory_bytes"] = {"graph_python_heap_tracemalloc": graph_bytes,
                           "sqlite_in_memory_pages": page,
                           "note": "different instruments: Python heap for the graph, database pages "
                                   "for SQLite; SQLite's page cache and Python's sqlite3 objects are "
                                   "not counted"}

    # parameters and correctness
    rnd = random.Random(seed)
    params = pick_params(g, rnd)
    res["regression_failures_with_baseline"] = params.pop("_regression_with_baseline")
    res["params"] = {k: [list(p) if not isinstance(p[0], list) else [len(p[0])] for p in v]
                     for k, v in params.items()}
    for name, plist in params.items():
        for p in plist:
            a, b = graphq.QUERIES[name](g, *p), relational.QUERIES[name](conn, *p)
            if _canon(a) != _canon(b):
                raise SystemExit(f"{label} {name}{p}: graph and SQL disagree\n graph={_canon(a)[:400]}"
                                 f"\n sql={_canon(b)[:400]}")
    res["answers_identical"] = True
    res["answer_sizes"] = {name: [len(_canon(graphq.QUERIES[name](g, *p))) for p in plist]
                           for name, plist in params.items()}

    # latency
    samples: Dict[str, Dict[str, List[float]]] = {n: {"graph": [], "sql": []} for n in params}
    sides = {"graph": (graphq.QUERIES, g), "sql": (relational.QUERIES, conn)}
    for name, plist in params.items():
        for _ in range(2):                                  # warm-up, not recorded
            for side in ("graph", "sql"):
                for p in plist:
                    sides[side][0][name](sides[side][1], *p)
        gc.collect()
        gc.disable()
        try:
            for r in range(reps):
                order = ("graph", "sql") if r % 2 == 0 else ("sql", "graph")
                for side in order:
                    fn, h = sides[side][0][name], sides[side][1]
                    for p in plist:
                        t = time.perf_counter_ns()
                        fn(h, *p)
                        samples[name][side].append((time.perf_counter_ns() - t) / 1000)
        finally:
            gc.enable()
    res["latency_samples_us"] = samples
    res["latency"] = {n: {side: stats(v) for side, v in s.items()} if s["graph"] else None
                      for n, s in samples.items()}
    conn.close()
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sizes", type=int, nargs="*", default=[1000, 5000, 20000])
    ap.add_argument("--sample", type=Path, help="a real graph snapshot to include")
    ap.add_argument("--reps", type=int, default=15)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--label", default=platform.node() or "host")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    env = {"python": sys.version.split()[0], "implementation": platform.python_implementation(),
           "sqlite": sqlite3.sqlite_version, "platform": platform.platform(),
           "machine": platform.machine(), "cpus": os.cpu_count(),
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    results = {"benchmark": "ava-graph-vs-sql/1", "environment": env, "reps": a.reps,
               "params_per_query": 10, "complexity": complexity(), "datasets": []}
    with tempfile.TemporaryDirectory() as td:
        if a.sample:
            g = GraphStore.load(a.sample)
            print(f"sample: {g.stats()['nodes']} nodes", flush=True)
            results["datasets"].append(run_dataset("real-sample", g, a.reps, a.seed, Path(td)))
            del g
        for n in a.sizes:
            t = time.perf_counter()
            g = generator.make(n)
            print(f"synthetic {n}: {g.stats()['nodes']} nodes, generated in "
                  f"{time.perf_counter() - t:.1f}s", flush=True)
            d = run_dataset(f"synthetic-{n}", g, a.reps, a.seed, Path(td))
            d["synthetic"] = True
            d["generator_sizes"] = generator.sizes_for(n)
            results["datasets"].append(d)
            del g
            gc.collect()
    results["environment"]["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    name = f"bench_{a.label}_{results['environment']['started_utc'].replace(':', '')}.json"
    (a.out / name).write_text(json.dumps(results, indent=1, sort_keys=True), encoding="utf-8")
    print(a.out / name)
    for d in results["datasets"]:
        print(d["dataset"], {k: f"{v:.3f}s" for k, v in d["ingest_s"].items()})
        for q, s in d["latency"].items():
            if s is None:
                print(f"  {q:20s} no parameters in this dataset")
                continue
            print(f"  {q:20s} graph {s['graph']['median_us']:10.1f}us  sql {s['sql']['median_us']:10.1f}us")
    return 0


if __name__ == "__main__":
    sys.exit(main())
