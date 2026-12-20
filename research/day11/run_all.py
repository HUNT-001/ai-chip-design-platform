"""Single entry point for the Day 11 experiment suite.

    python -m research.day11.run_all --out DIR [--only E1 E4] [--quick] [--sample sample_graph.json.gz]

Runs each experiment as its own process with the parameters fixed in
``EXPERIMENTS``, then writes ``manifest.json``: revision, environment, the exact
command of every experiment, its exit code and wall time, and the SHA-256 of
every result file.  ``--quick`` uses tiny parameters to check the harness
works; quick results are not results.

The correctness experiments (E1, E2, E4, E6, E7) are timing-insensitive and may
run in parallel (``--parallel``); E3 and E9 measure latency and always run
alone, after the others.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List

from . import common as C

# id -> (module, full args, quick args, timing-sensitive)
EXPERIMENTS: Dict[str, tuple] = {
    "E1": ("exp_trust", ["--chains", "10", "--seed0", "1101"], ["--chains", "1", "--seed0", "9901"], False),
    "E2": ("exp_ava", ["--reps", "5", "--seed", "701"], ["--reps", "1", "--seed", "9902"], False),
    "E4": ("exp_rca", ["--fresh", "301-315", "--ood", "401-410"], ["--fresh", "9903", "--ood", "9904"], False),
    "E6": ("exp_selection", ["--seeds", "501-510"], ["--seeds", "9905", "--no-execute"], False),
    "E7": ("exp_patch", ["--seeds", "601-606"], ["--seeds", "9906"], False),
    "E3": ("exp_graphsql", ["--sizes", "1000", "5000", "20000", "50000", "--gen-seeds", "11", "12",
                            "--param-seed", "1111", "--reps", "15"],
           ["--sizes", "1000", "--gen-seeds", "99", "--reps", "2"], True),
    "E9": ("perf", [], ["--quick"], True),
}


def command(eid: str, out: Path, quick: bool, sample: str) -> List[str]:
    mod, full, q, _ = EXPERIMENTS[eid]
    args = list(q if quick else full)
    if mod == "perf":
        return [sys.executable, "-m", "research.day11.exp_perf", "--out", str(out)] + args + (
            ["--sample", sample] if sample else [])
    cmd = [sys.executable, "-m", f"research.day11.{mod}", "--out", str(out)] + args
    if mod == "exp_graphsql" and sample:
        cmd += ["--sample", sample]
    return cmd


def run_one(eid: str, out: Path, quick: bool, sample: str) -> Dict:
    cmd = command(eid, out, quick, sample)
    log = out / "logs" / f"{eid}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    with open(log, "w", encoding="utf-8") as fh:
        p = subprocess.run(cmd, cwd=str(C.ROOT), stdout=fh, stderr=subprocess.STDOUT)
    return {"id": eid, "command": " ".join(cmd[1:]).replace(str(C.ROOT) + "/", ""), "exit_code": p.returncode,
            "seconds": round(time.perf_counter() - t0, 1), "log": str(log.relative_to(out))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*", default=list(EXPERIMENTS))
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--sample", default="")
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    loose = [e for e in a.only if not EXPERIMENTS[e][3]]
    timed = [e for e in a.only if EXPERIMENTS[e][3]]
    with ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        runs = list(ex.map(lambda e: run_one(e, out, a.quick, a.sample), loose))
    runs += [run_one(e, out, a.quick, a.sample) for e in timed]
    files = {str(p.relative_to(out)): C.sha256_file(p) for p in sorted(out.glob("*.json")) if p.name != "manifest.json"}
    C.write_json(out / "manifest.json", {
        "suite": "day11-evaluation/1", "quick": a.quick, "started_utc": started,
        "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "revision": C.git_rev(), "environment": C.environment(), "runs": runs, "result_sha256": files,
        "sample": {"path": a.sample, "sha256": C.sha256_file(Path(a.sample))} if a.sample else None})
    for r in runs:
        print(r["id"], "exit", r["exit_code"], f"{r['seconds']}s")
    return 0 if all(r["exit_code"] == 0 for r in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
