"""E9: performance and scalability, re-measured with the Day 9 and Day 10 harnesses.

    python -m research.day11.exp_perf --out DIR [--quick] [--sample sample_graph.json.gz]

Runs ``ava_graph.bench.perf9`` (graph build/load, API latency and throughput,
ingest, scheduler overhead, audit log growth) with one size larger than Day 9
(32,000), and ``ava_graph.bench.perf10`` (demo setup, end-to-end workflow,
workspace latency) on a fresh demo workspace.  Both harnesses are unchanged.
The same machine ran Day 9 and Day 10 in a different session, so a difference
from their numbers may be machine load; the comparison is reported, not
interpreted as a regression or a speed-up unless it is large.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import common as C


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--sample", default="")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    p9 = out / "e9_perf9.json"
    args9 = (["--sizes", "500", "--reps", "3", "--records", "20", "--tasks", "50", "--audit", "100"] if a.quick
             else ["--sizes", "500", "2000", "8000", "32000", "--reps", "21"])
    subprocess.run([sys.executable, "-m", "ava_graph.bench.perf9", "--out", str(p9)] + args9,
                   check=True, cwd=str(C.ROOT))
    ws = Path(tempfile.mkdtemp(prefix="ava-day11-ws-"))
    p10 = out / "e9_perf10.json"
    try:
        cmd = [sys.executable, "-m", "ava_graph.bench.perf10", "--workspace", str(ws / "w"), "--out", str(p10),
               "--reps", "3" if a.quick else "21"]
        if a.sample:
            cmd += ["--ibex-graph", a.sample]
        subprocess.run(cmd, check=True, cwd=str(C.ROOT))
    finally:
        shutil.rmtree(ws, ignore_errors=True)
    C.write_json(out / "e9_perf.json", {
        "experiment": "E9-performance", "category": "synthetic controlled fixture (timings are real)",
        "revision": C.git_rev(), "environment": C.environment(), "quick": a.quick,
        "perf9": json.loads(p9.read_text(encoding="utf-8")), "perf10": json.loads(p10.read_text(encoding="utf-8")),
        "baselines": {"day9": "docs/day9/raw/perf9_after_memo.json", "day10": "docs/day10/raw/perf10.json"},
        "seconds": round(time.perf_counter() - t0, 1)})
    p9.unlink()
    p10.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
