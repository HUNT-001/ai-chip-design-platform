"""Day 10 measurements: the end-to-end workflow and the workspace API on a demo workspace.

    python -m ava_graph.bench.perf10 --workspace /tmp/ava-perf --out perf10.json [--ibex-graph G] [--reps 21]

Builds a fresh demo workspace, runs the main workflow with scripted approvals
(``engineer:perf``), and times each stage and each workspace request in-process
(no network).  Datasets: the synthetic tinysoc-c project (about 100 executions) and,
if given, the Day 4 Ibex sample graph (480 executions, 14k nodes).  Larger graphs
are measured by ``bench.perf9``; this does not repeat them.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import platform
import statistics
import time
from pathlib import Path
from typing import Any, Dict, List

from .. import api
from .. import demo10
from .. import workflow as W
from .. import workspace as WS

TOKEN = "perf-token-perf-token-01"


def _machine() -> Dict[str, Any]:
    cpu = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {"cpu": cpu, "cpus": os.cpu_count(), "python": platform.python_version(),
            "platform": platform.platform()}


def _stats(xs: List[float]) -> Dict[str, Any]:
    xs = sorted(xs)
    out = {"n": len(xs), "median_ms": round(statistics.median(xs) * 1000, 3),
           "min_ms": round(xs[0] * 1000, 3), "max_ms": round(xs[-1] * 1000, 3)}
    if len(xs) >= 20:
        out["p95_ms"] = round(xs[int(0.95 * (len(xs) - 1))] * 1000, 3)
    return out


def _call(app, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
    raw = json.dumps(body).encode()
    env = {"REQUEST_METHOD": "POST", "PATH_INFO": path, "CONTENT_LENGTH": str(len(raw)),
           "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": "127.0.0.1", "HTTP_AUTHORIZATION": "Bearer " + TOKEN}
    status = {}
    data = b"".join(app(env, lambda s, h: status.setdefault("s", s)))
    out = json.loads(data)
    if not out.get("ok"):
        raise RuntimeError(f"{path} {body.get('op')}: {out.get('error')}")
    return out


def run(ws: Path, reps: int, ibex: str = None) -> Dict[str, Any]:
    t0 = time.monotonic()
    setup = demo10.setup(ws, seed=7, ibex_graph=ibex)
    setup.pop("reader_token", None)
    setup_s = time.monotonic() - t0
    W.change(ws, demo10.MAIN, "alu_and")
    t1 = time.monotonic()
    wf = demo10._run_all(ws, demo10.MAIN, "perf: verify alu_and")
    wf_s = time.monotonic() - t1
    stages = {s["stage"]: {"status": s["status"], "duration_s": s.get("duration_s")} for s in wf["stages"]}
    app = WS.wsgi_app(WS.Workspace(ws, {api.hash_token(TOKEN): "reader"}, rate=100000))
    reqs = {
        "workspace.health": ("/api/workspace", {"op": "health"}),
        "workspace.projects": ("/api/workspace", {"op": "projects"}),
        "workspace.view tinysoc-c": ("/api/workspace", {"op": "view", "args": {"project": demo10.MAIN}}),
        "graph.stats tinysoc-c": ("/api/graph", {"project": demo10.MAIN, "op": "stats"}),
        "graph.regression_events tinysoc-c": ("/api/graph", {"project": demo10.MAIN, "op": "regression_events"}),
        "graph.recommend_tests tinysoc-c": ("/api/graph", {"project": demo10.MAIN, "op": "recommend_tests",
                                                           "args": {"files": ["rtl/alu_and.sv"]}}),
    }
    if ibex:
        reqs.update({
            "workspace.view ibex-sample": ("/api/workspace", {"op": "view", "args": {"project": demo10.IBEX}}),
            "graph.stats ibex-sample": ("/api/graph", {"project": demo10.IBEX, "op": "stats"}),
            "graph.regression_events ibex-sample": ("/api/graph", {"project": demo10.IBEX, "op": "regression_events"}),
            "graph.cluster_failures ibex-sample": ("/api/graph", {"project": demo10.IBEX, "op": "cluster_failures"}),
        })
    lat: Dict[str, Any] = {}
    for name, (path, body) in reqs.items():
        first = time.perf_counter()
        _call(app, path, body)  # first call loads the graph into the service
        cold = time.perf_counter() - first
        xs = []
        for _ in range(reps):
            a = time.perf_counter()
            _call(app, path, body)
            xs.append(time.perf_counter() - a)
        lat[name] = {"cold_ms": round(cold * 1000, 3), **_stats(xs)}
    sizes = {}
    for pid in [demo10.MAIN, demo10.FAULTS] + ([demo10.IBEX] if ibex else []):
        pdir = W.project_dir(ws, pid)
        total = sum(p.stat().st_size for p in pdir.rglob("*") if p.is_file())
        sizes[pid] = {"graph_json_bytes": (pdir / "graph.json").stat().st_size, "project_dir_bytes": total}
    return {"schema": "ava-perf10/1.0", "machine": _machine(), "data": "synthetic tinysoc-c (seed 7)"
            + ("; Ibex sample graph (real records, injected trace faults)" if ibex else ""),
            "setup": {"wall_s": round(setup_s, 3), "projects": setup["projects"]},
            "workflow": {"wall_s_including_two_approval_pauses": round(wf_s, 3), "stages": stages},
            "latency": lat, "storage": sizes, "reps": reps,
            "note": "in-process WSGI calls, no network; medians of `reps` warm calls after one cold call"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ibex-graph", default=None)
    ap.add_argument("--reps", type=int, default=21)
    a = ap.parse_args(argv)
    doc = run(Path(a.workspace), a.reps, a.ibex_graph)
    Path(a.out).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"setup_s": doc["setup"]["wall_s"], "workflow_s": doc["workflow"]["wall_s_including_two_approval_pauses"],
                      "view_ms": doc["latency"]["workspace.view tinysoc-c"]["median_ms"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
