"""Day 13 measurements: what the AVA integration layer adds on top of the tool itself.

    python research/day13/bench13.py --out docs/day13/raw [--repeats 5]

Three ways to build and run the Phase 3 ALU testbench with Verilator:

    direct     the same argv AVA would run, by subprocess, nothing recorded
    ava        through the Day 14 stage runner (records, hashes, isolation)
    ava+voe    ava, then the Day 13 normalized execution (classification,
               result normalization, VOE validation with re-hashing) and
               graph ingestion of the record

Each phase is timed on its own, so tool time and integration time are kept
apart.  Also times the two refusal paths (missing source, missing tool), which
run no tool.  Needs verilator on PATH.  Prints ASCII only.
"""
import argparse
import json
import os
import platform
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from ava_evidence import manifest as M  # noqa: E402
from ava_graph.eda import contract as C  # noqa: E402
from ava_graph.ingest import records as IR  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402
from ava_graph.vcampaign import stages as ST  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

ARGS = {"top": "tb_alu", "sources": ["phase3/rtl/alu.sv", "phase3/sim/tb_alu.sv"],
        "defines": {"INJECT_BUG": 0, "NVEC": 20000}}


def spec():
    return {"schema": "ava-vcampaign/1.0", "name": "bench13", "design": {"name": "alu", "sources": ARGS["sources"]},
            "objectives": [{"id": "alu.equivalence.simulated", "claim": "bench"}],
            "stages": [{"id": "vl-build", "kind": "verilator_build", "args": dict(ARGS), "timeout_s": 600},
                       {"id": "vl-sim", "kind": "verilator_run", "requires": ["vl-build"], "seed": 1,
                        "check": "alu.golden_equivalence", "objectives": ["alu.equivalence.simulated"],
                        "timeout_s": 300}]}


def direct(tmp: Path):
    work = tmp / "direct"
    work.mkdir()
    s = spec()["stages"]
    b = M.expand_command(ST.command_for(s[0])["command"], REPO)
    t0 = time.perf_counter()
    rb = subprocess.run(b, cwd=work, capture_output=True, check=False)
    tb = time.perf_counter() - t0
    t0 = time.perf_counter()
    rr = subprocess.run(["./obj/Vtb", "+verilator+seed+1"], cwd=work, capture_output=True, check=False)
    tr = time.perf_counter() - t0
    assert rb.returncode == 0 and b"SIM_RESULT PASS" in rr.stdout, (rb.stderr[-500:], rr.stdout[-200:])
    return {"build_s": tb, "run_s": tr}


def via_ava(tmp: Path, with_voe: bool):
    sp = spec()
    cdir = tmp / "camp"
    (cdir / "records").mkdir(parents=True)
    runner = ST.make_runner(sp, REPO, cdir / "work", cdir)
    out = {}
    recs = {}
    for s in sp["stages"]:
        task = {"test": s["id"], "execution_id": M.new_execution_id(), "campaign_id": "CP-bench13"}
        t0 = time.perf_counter()
        rec, work = runner(task)
        out[f"{s['id']}_s"] = time.perf_counter() - t0
        (cdir / "records" / f"{rec['execution_id']}.json").write_bytes(M.dumps(rec))
        out[f"{s['id']}_tool_s"] = rec["execution"]["duration_s"]
        recs[s["id"]] = (rec, work)
        assert rec["execution"]["outcome"] == "pass", (s["id"], rec["execution"])
    if with_voe:
        g = GraphStore()
        tracemalloc.start()
        t0 = time.perf_counter()
        norms = [C.normalize_execution(rec, work, s, sp, repo=REPO) for s, (rec, work) in
                 zip(sp["stages"], recs.values())]
        out["normalize_voe_s"] = time.perf_counter() - t0
        t0 = time.perf_counter()
        for rec, work in recs.values():
            IR.ingest_record(g, rec, {"run": work, "repo": REPO})
        out["graph_ingest_s"] = time.perf_counter() - t0
        out["evidence_peak_kib"] = tracemalloc.get_traced_memory()[1] / 1024
        tracemalloc.stop()
        out["lifecycles"] = [n["lifecycle"] + "/" + n["result"] for n in norms]
        out["checks"] = [C.check_execution(n, r) for n, (r, _) in zip(norms, recs.values())]
        out["artifacts_hashed"] = sum(len(r["artifacts"]) for r, _ in recs.values())
    return out


def refusals(tmp: Path):
    sp = spec()
    bad = json.loads(json.dumps(sp))
    bad["stages"][0]["args"]["sources"] = ["phase3/rtl/no_such.sv"]
    cdir = tmp / "refuse"
    (cdir / "records").mkdir(parents=True)
    out = {}
    for name, s_, probe in (("missing_source", bad, T.probe),
                            ("missing_tool", sp, lambda n: {"name": n, "version": None, "unavailable": "bench"})):
        runner = ST.make_runner(s_, REPO, cdir / "work", cdir, probe=probe)
        task = {"test": "vl-build", "execution_id": M.new_execution_id(), "campaign_id": "CP-bench13"}
        t0 = time.perf_counter()
        rec, work = runner(task)
        dt = time.perf_counter() - t0
        n = C.normalize_execution(rec, work, s_["stages"][0], s_, repo=REPO)
        out[name] = {"s": dt, "error_class": n["error_class"], "lifecycle": n["lifecycle"],
                     "ran": rec["execution"]["command"] is not None}
    return out


def med(xs):
    return round(statistics.median(xs), 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=5)
    a = ap.parse_args()
    if not T.available("verilator"):
        print("verilator is not on PATH; nothing measured")
        return 2
    rows = {"direct": [], "ava": [], "ava+voe": []}
    for i in range(a.repeats):
        for mode in ("direct", "ava", "ava+voe"):  # interleaved, so drift hits all three alike
            with tempfile.TemporaryDirectory() as td:
                t = Path(td)
                rows[mode].append(direct(t) if mode == "direct" else via_ava(t, mode == "ava+voe"))
        print(f"repeat {i + 1}/{a.repeats} done")
    with tempfile.TemporaryDirectory() as td:
        ref = refusals(Path(td))
    d, av, vo = rows["direct"], rows["ava"], rows["ava+voe"]
    summary = {
        "direct_build_s": med([r["build_s"] for r in d]), "direct_run_s": med([r["run_s"] for r in d]),
        "ava_build_s": med([r["vl-build_s"] for r in av]), "ava_run_s": med([r["vl-sim_s"] for r in av]),
        "ava_build_tool_s": med([r["vl-build_tool_s"] for r in av]),
        "ava_run_tool_s": med([r["vl-sim_tool_s"] for r in av]),
        "voe_build_s": med([r["vl-build_s"] for r in vo]), "voe_run_s": med([r["vl-sim_s"] for r in vo]),
        "normalize_voe_s": med([r["normalize_voe_s"] for r in vo]),
        "graph_ingest_s": med([r["graph_ingest_s"] for r in vo]),
        "evidence_peak_kib": med([r["evidence_peak_kib"] for r in vo]),
        "artifacts_hashed": vo[0]["artifacts_hashed"],
    }
    summary["ava_added_build_s"] = round(summary["ava_build_s"] - summary["direct_build_s"], 4)
    summary["ava_added_run_s"] = round(summary["ava_run_s"] - summary["direct_run_s"], 4)
    summary["runner_overhead_build_s"] = round(summary["ava_build_s"] - summary["ava_build_tool_s"], 4)
    summary["runner_overhead_run_s"] = round(summary["ava_run_s"] - summary["ava_run_tool_s"], 4)
    tot_d = summary["direct_build_s"] + summary["direct_run_s"]
    tot_v = summary["voe_build_s"] + summary["voe_run_s"] + summary["normalize_voe_s"] + summary["graph_ingest_s"]
    summary["total_direct_s"] = round(tot_d, 4)
    summary["total_ava_voe_s"] = round(tot_v, 4)
    summary["added_pct"] = round(100 * (tot_v - tot_d) / tot_d, 1)
    env = {"python": platform.python_version(), "platform": platform.platform(), "cpus": os.cpu_count(),
           "verilator": T.probe("verilator").get("version"),
           "max_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
           "max_rss_children_mib": round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 1),
           "repeats": a.repeats}
    doc = {"env": env, "summary": summary, "refusals": ref, "rows": rows,
           "checks_all_empty": all(c == [] for r in vo for c in r["checks"]),
           "lifecycles": vo[0]["lifecycles"]}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "bench13.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "refusals": ref, "env": env}, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
