"""Day 9 performance and scalability measurements (reproducible, deterministic datasets).

    python -m ava_graph.bench.perf9 --out perf9.json [--sizes 500 2000 8000] [--reps 15]

What is measured, on this machine, with wall-clock timers:

* graph: synthetic graphs from ``bench.generator`` (seeded, marked synthetic) at each
  size - build time, snapshot save/load time and bytes, Python memory peak;
* API: median and p95 latency of read ops through ``GraphService.handle`` at each size,
  and throughput with 1, 4 and 8 client threads (the service serialises requests);
* ingest and validation: real sealed records from the tinysoc-c fixture, per record;
* scheduler: campaigns of many tasks with an instant runner (overhead only), wall time,
  per-task overhead and start delay;
* audit log: cost of one append and one state read as the log grows.

The datasets are synthetic; the times are real measurements of this code on this
machine.  Nothing here measures a simulator, Verilator, Spike or hardware.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path
from typing import Any, Callable, Dict, List

from ava_evidence import manifest as M
from ava_evidence import validate as V

from .. import api
from ..campaign import bench as B
from ..campaign import benchmark as BM
from ..campaign import planner as P
from ..campaign import scheduler as S
from ..ingest import records as RECORDS
from ..intel import patch as LOG
from ..store import GraphStore
from . import generator as G

TOK = {api.hash_token("r"): "reader"}


def machine() -> Dict[str, Any]:
    info = {"python": platform.python_version(), "platform": platform.platform(), "cpu_count": os.cpu_count()}
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                info["cpu_model"] = line.split(":", 1)[1].strip()
                break
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal"):
                info["mem_total_kb"] = int(line.split()[1])
    except OSError:
        pass
    return info


def rss_kb() -> int:
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS"):
                return int(line.split()[1])
    except OSError:
        pass
    return -1


def stats(xs: List[float]) -> Dict[str, Any]:
    xs = sorted(xs)
    out = {"n": len(xs), "median_ms": round(statistics.median(xs) * 1000, 3), "min_ms": round(xs[0] * 1000, 3),
           "max_ms": round(xs[-1] * 1000, 3)}
    if len(xs) >= 20:
        out["p95_ms"] = round(xs[int(0.95 * (len(xs) - 1))] * 1000, 3)
    else:
        out["p95_ms"] = None
        out["p95_note"] = "fewer than 20 samples; p95 not reported"
    return out


def timed(fn: Callable[[], Any], reps: int) -> Dict[str, Any]:
    xs = []
    for _ in range(reps):
        t = time.perf_counter()
        fn()
        xs.append(time.perf_counter() - t)
    return stats(xs)


def graph_args(g: GraphStore) -> Dict[str, Dict[str, Any]]:
    mods = sorted(g.nodes[x]["props"]["path"] for x in g.of_kind("Module"))
    tests = sorted(g.nodes[x]["props"]["id"] for x in g.of_kind("Test"))
    return {"stats": {}, "health": {}, "regression_events": {}, "cluster_failures": {},
            "recommend_tests": {"files": mods[:2]}, "change_impact": {"files": mods[:2]},
            "assess_risk": {"files": mods[:2]}, "failures": {"test": tests[0]},
            "plan_campaign": {"objective": {"kind": "changed_module", "files": mods[:2]}}}


def bench_graph(sizes: List[int], reps: int, tmp: Path) -> Dict[str, Any]:
    rows = []
    for n in sizes:
        tracemalloc.start()
        t = time.perf_counter()
        g = G.make(n)
        build = time.perf_counter() - t
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        snap = tmp / f"g{n}.json"
        t = time.perf_counter()
        g.save(snap)
        save = time.perf_counter() - t
        t = time.perf_counter()
        GraphStore.load(snap)
        load = time.perf_counter() - t
        svc = api.GraphService(g, TOK, rate_per_minute=10 ** 9)
        ops = {}
        for op, args in graph_args(g).items():
            r = svc.handle("r", {"op": op, "args": args})
            ops[op] = {"ok": r["ok"], **(timed(lambda: svc.handle("r", {"op": op, "args": args}), reps)
                                         if r["ok"] else {"error": r["error"]["code"]}),
                       "visited": r.get("meta", {}).get("visited")}
        conc = {}
        for threads in (1, 4, 8):
            for op in ("stats", "recommend_tests"):
                args = graph_args(g)[op]
                per = max(4, reps // 2)
                t = time.perf_counter()
                ts = [threading.Thread(target=lambda: [svc.handle("r", {"op": op, "args": args})
                                                       for _ in range(per)]) for _ in range(threads)]
                [x.start() for x in ts]
                [x.join() for x in ts]
                wall = time.perf_counter() - t
                conc[f"{op}@{threads}"] = {"requests": per * threads, "wall_s": round(wall, 4),
                                           "throughput_rps": round(per * threads / wall, 1)}
        rows.append({"executions": n, "nodes": len(g.nodes), "edges": len(g.edges),
                     "build_s": round(build, 4), "python_peak_mb": round(peak / 2 ** 20, 1),
                     "snapshot_bytes": snap.stat().st_size, "save_s": round(save, 4), "load_s": round(load, 4),
                     "rss_kb_after": rss_kb(), "ops": ops, "concurrency": conc})
        snap.unlink()
        del g, svc
    return {"rows": rows, "dataset": "bench.generator synthetic graphs (seed 4), marked synthetic"}


def bench_ingest(tmp: Path, n_records: int) -> Dict[str, Any]:
    h = BM.history(BM.DEV_SEED, tmp / "hist")
    runs = []
    k = 0
    while len(runs) < n_records:
        rec, work = h["runs"][k % len(h["runs"])]
        r2 = dict(rec, execution_id=f"perf-{k}")
        r2.pop("record_digest", None)
        runs.append((M.seal(r2), work))
        k += 1
    val = timed(lambda: V.validate(runs[0][0], base_dir=runs[0][1]), 30)
    out = {"records": n_records, "validate_one_record": val}
    for label, g in (("empty_graph", GraphStore()), ("graph_with_2000_synthetic_executions", G.make(2000))):
        t = time.perf_counter()
        for rec, work in runs:
            res = RECORDS.ingest_record(g, rec, work)
            assert res.status == "ingested", res
        wall = time.perf_counter() - t
        t = time.perf_counter()
        for rec, work in runs[:50]:
            RECORDS.ingest_record(g, rec, work)  # duplicates: should be cheap and change nothing
        dup = time.perf_counter() - t
        out[label] = {"ingest_wall_s": round(wall, 4), "ms_per_record": round(wall / n_records * 1000, 3),
                      "records_per_s": round(n_records / wall, 1),
                      "duplicate_ms_per_record": round(dup / 50 * 1000, 3)}
    return out


def bench_scheduler(tmp: Path, task_counts: List[int]) -> Dict[str, Any]:
    h = BM.history(BM.DEV_SEED, tmp / "sched")
    g = B.ingest(h["runs"], h["repo"])
    sealed = {rec["test"]["id"]: rec for rec, _ in h["runs"]}
    rows = []
    for total in task_counts:
        for workers in (1, 4):
            plan = P.plan(g, {"kind": "broad_regression"}, catalog=B.CATALOG, constraints={"max_parallel": workers})
            per = max(1, total // len(plan["selected_tests"]))
            for s in plan["selected_tests"]:
                s["repeats"] = per
                s["requires"] = []
            plan["resource_requirements"]["pool"] = {}
            for s in plan["selected_tests"]:
                s["resources"] = {}
            plan["campaign_id"] = f"CP-perf{total:05d}w{workers}"
            root = tmp / f"camp{total}-{workers}"

            def instant(task):
                base = dict(sealed[task["test"]], execution_id=task["execution_id"], campaign_id=task["campaign_id"])
                base.pop("record_digest", None)
                return M.seal(base), tmp
            cdir = S.create(root, plan)
            S.approve(cdir, "perf-harness")
            t = time.perf_counter()
            st = S.run(cdir, instant, workers=workers, adaptive=False)
            wall = time.perf_counter() - t
            res = st["results"]
            starts = sorted(r["started_s"] for r in res["results"] if r.get("started_s") is not None)
            rows.append({"tasks": res["runs"], "workers": workers, "wall_s": round(wall, 4),
                         "ms_per_task": round(wall / max(1, res["runs"]) * 1000, 3),
                         "last_task_start_s": starts[-1] if starts else None, "state": st["state"],
                         "audit_entries": len(st["audit"]),
                         "records_bytes": sum(p.stat().st_size for p in (cdir / "records").iterdir())})
            shutil.rmtree(root, ignore_errors=True)
    return {"rows": rows, "runner": "instant (returns a re-sealed fixture record): scheduler overhead only"}


def bench_audit(tmp: Path, sizes: List[int]) -> Dict[str, Any]:
    rows = []
    for n in sizes:
        p = tmp / f"audit{n}.jsonl"
        for i in range(n):
            LOG.append_log(p, "perf", "adapt", {"i": i, "note": "x" * 40})
        app = timed(lambda: LOG.append_log(p, "perf", "adapt", {"note": "y"}), 10)
        cdir = tmp / f"c{n}"
        (cdir).mkdir()
        shutil.copy(p, cdir / "audit.jsonl")
        st = timed(lambda: S.state(cdir), 10)
        rows.append({"entries": n, "append": app, "state_read": st, "log_bytes": p.stat().st_size})
    return {"rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", type=int, nargs="*", default=[500, 2000, 8000])
    ap.add_argument("--reps", type=int, default=21)
    ap.add_argument("--records", type=int, default=200)
    ap.add_argument("--tasks", type=int, nargs="*", default=[100, 500])
    ap.add_argument("--audit", type=int, nargs="*", default=[100, 1000, 5000])
    a = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="ava-perf9-"))
    t0 = time.time()
    try:
        cpu0 = time.process_time()
        doc = {"schema": "ava-perf9/1.0", "machine": machine(),
               "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "command": "python -m ava_graph.bench.perf9 " + " ".join(argv if argv is not None else sys.argv[1:])}
        doc["graph"] = bench_graph(a.sizes, a.reps, tmp)
        doc["ingest"] = bench_ingest(tmp, a.records)
        doc["scheduler"] = bench_scheduler(tmp, a.tasks)
        doc["audit_log"] = bench_audit(tmp, a.audit)
        doc["process_cpu_s"] = round(time.process_time() - cpu0, 2)
        doc["wall_s"] = round(time.time() - t0, 2)
        doc["note"] = ("synthetic datasets; real timings of this code on the machine above; no simulator, "
                       "Verilator, Spike or hardware measured")
        Path(a.out).write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
        print(json.dumps({"wall_s": doc["wall_s"], "out": str(a.out)}))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
