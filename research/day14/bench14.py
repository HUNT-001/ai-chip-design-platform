"""Day 14 measurements: real campaigns, orchestration overhead, sequential vs parallel,
normalization against raw output, reproduction, labeled fixture scenarios and API latency.

    python research/day14/bench14.py --out docs/day14/raw [--repeats 3]

Needs verilator, iverilog, yosys, yosys-smtbmc, z3 and cocotb on PATH (the
fixture scenarios need none).  Run it from a clean checkout: the records note
the dirty state, and reproduction refuses a dirty tree.  Prints ASCII only.
"""
import argparse
import json
import platform
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from ava_evidence import manifest as M  # noqa: E402
from ava_graph import api  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402
from ava_graph.vcampaign import orchestrate as O  # noqa: E402
from ava_graph.vcampaign import stages as ST  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

SPECS = {"good": "alu_good.json", "buggy": "alu_buggy.json"}
KEEP = ("sim.log", "results.xml", "formal_result.json", "bmc.log", "induction.log", "cex.vcd", "yosys.log")


def spec(name):
    return O.spec_from_file(REPO / "phase3" / "campaigns" / SPECS[name])


def machine():
    tools = {n: T.probe(n).get("version") for n in ("verilator", "iverilog", "yosys", "z3", "cocotb-config")}
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout)
    return {"os": platform.platform(), "python": platform.python_version(), "cpus": shutil.os.cpu_count(),
            "mem_gb": round(shutil.os.sysconf("SC_PAGE_SIZE") * shutil.os.sysconf("SC_PHYS_PAGES") / 2**30, 1),
            "tools": tools, "commit": git, "dirty": dirty}


def run_campaign(root, name, workers):
    t0 = time.monotonic()
    cdir = O.create(root, spec(name))
    O.approve(cdir, "Pavan (bench)")
    t1 = time.monotonic()
    a = O.run(cdir, REPO, workers=workers, history_root=root)
    t2 = time.monotonic()
    g = GraphStore()
    O.ingest(g, cdir, REPO)
    t3 = time.monotonic()
    res = json.loads((cdir / "results.json").read_text(encoding="utf-8"))
    return cdir, a, g, {"plan_s": round(t1 - t0, 3), "run_and_analyze_s": round(t2 - t1, 3),
                        "ingest_s": round(t3 - t2, 3), "scheduler_wall_s": res["measured_wall_s"],
                        "stage_run_sum_s": res["measured_run_sum_s"]}


def direct(name, work):
    """The same stage commands, run one after another with plain subprocess: no records, no checks."""
    s = spec(name)
    t0 = time.monotonic()
    dirs = {}
    for wave in __import__("ava_graph.vcampaign.planner", fromlist=["waves"]).waves(s):
        for sid in wave:
            st = next(x for x in s["stages"] if x["id"] == sid)
            c = ST.command_for(st)
            d = Path(work) / sid
            d.mkdir(parents=True)
            dirs[sid] = d
            for n, obj in (c.get("write") or {}).items():
                (d / n).write_text(json.dumps(obj, sort_keys=True), encoding="utf-8")
            for up_kind, files in (c.get("copy") or {}).items():
                up = next(r for r in st["requires"] if next(x for x in s["stages"] if x["id"] == r)["kind"] == up_kind)
                for src, dst in files.items():
                    (shutil.copytree if (dirs[up] / src).is_dir() else shutil.copy2)(dirs[up] / src, d / dst)
            subprocess.run(M.expand_command(c["command"], REPO), cwd=d, capture_output=True,
                           timeout=st.get("timeout_s", 300))
    return round(time.monotonic() - t0, 3)


def normalization_check(cdir, a):
    """Re-read every raw output with code independent of normalize.py and compare verdicts."""
    rows = []
    for r in a["results"]:
        if not r.get("execution_id") or r["role"] == "build":
            continue
        w = O.run_root(cdir) / r["execution_id"]
        if r["kind"] in ("verilator_run", "icarus_run"):
            line = [x for x in (w / "sim.log").read_text(encoding="utf-8").splitlines() if x.startswith("SIM_RESULT")]
            raw = "PASS" if line and line[0].split()[1] == "PASS" else "FAIL"
        elif r["kind"] == "cocotb_test":
            name = r["item"].split(":", 1)[1]
            case = [c for c in ET.parse(w / "results.xml").getroot().iter("testcase") if c.get("name") == name][0]
            raw = "FAIL" if case.find("failure") is not None else "PASS"
        else:
            st = json.loads((w / "formal_result.json").read_text(encoding="utf-8"))["status"]
            raw = {"PROVEN": "PASS", "PASS": "PASS", "FAIL": "FAIL"}.get(st, st)
        rows.append({"result": r["result_id"], "normalized": r["classification"], "raw": raw,
                     "match": raw == r["classification"]})
    return rows


def keep_evidence(cdir, out):
    """Copy the campaign's records, audit log, spec, plan, analysis and small tool outputs."""
    dst = Path(out) / "campaigns" / cdir.name
    dst.mkdir(parents=True, exist_ok=True)
    for n in ("campaign.json", "vspec.json", "audit.jsonl", "results.json", "analysis.json"):
        shutil.copy2(cdir / n, dst / n)
    shutil.copytree(cdir / "records", dst / "records")
    hashes = {}
    for w in sorted((cdir / "work").iterdir()):
        for n in KEEP:
            if (w / n).is_file():
                (dst / "outputs" / w.name).mkdir(parents=True, exist_ok=True)
                shutil.copy2(w / n, dst / "outputs" / w.name / n)
                hashes[f"outputs/{w.name}/{n}"] = M.sha256_file(w / n)
    (dst / "OUTPUT_HASHES.json").write_text(json.dumps(hashes, indent=1, sort_keys=True), encoding="utf-8")
    return dst


def api_latency(g, root, cid, n=50):
    svc = api.GraphService(g, {api.hash_token("r"): "reader"}, rate_per_minute=10**7, campaign_root=root)
    out = {}
    for op, args in (("vcampaign_status", {"campaign_id": cid}), ("vcampaign_results", {"campaign_id": cid}),
                     ("vcampaign_query", {"question": "assessment_support", "campaign_id": cid}),
                     ("vcampaign_query", {"question": "disagreements", "campaign_id": cid})):
        ts = []
        for _ in range(n):
            t0 = time.perf_counter()
            r = svc.handle("r", {"op": op, "args": args})
            ts.append((time.perf_counter() - t0) * 1000)
            assert r["ok"], r
        key = op + (":" + args["question"] if "question" in args else "")
        out[key] = {"median_ms": round(statistics.median(ts), 2), "p95_ms": round(sorted(ts)[int(0.95 * n) - 1], 2), "n": n}
    return out


def scenarios():
    """The labeled fixture scenarios of tests/test_day14_vcampaign.py, scored against a naive baseline."""
    import test_day14_vcampaign as TD
    real_cf = ST.command_for
    labels = [("s01 all pass", {}, "OBJECTIVES_MET"), ("s02 test fails", {"cc-test": "fail"}, "VIOLATED"),
              ("s08 formal cex", {"fv-prove": "cex"}, "VIOLATED"), ("s09 bmc only", {"fv-prove": "bmc_pass"}, "INCOMPLETE"),
              ("s09b unproven", {"fv-prove": "unproven"}, "INCOMPLETE"), ("s13 build fails", {"vl-build": "fail"}, "INCOMPLETE"),
              ("s14 exit0 no output", {"cc-test": "exit0_no_output"}, "CONFLICTED"),
              ("s14b exit0 contrary", {"vl-sim": "exit0_fail_line"}, "CONFLICTED"),
              ("s04 tool missing", "missing:yosys", "INCOMPLETE")]
    rows = []
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        repo = td / "repo"
        for f in TD.FILES:
            (repo / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / f, repo / f)
        TD.git(repo, "init", "-q"); TD.git(repo, "add", "."); TD.git(repo, "commit", "-q", "-m", "fixture")
        for i, (name, beh, want) in enumerate(labels):
            probe = TD.fake_probe(missing=("yosys",)) if beh == "missing:yosys" else TD.fake_probe()
            beh = {} if isinstance(beh, str) else beh

            def fake(stage, beh=beh):
                c = dict(real_cf(stage))
                c["command"] = TD.script(stage["kind"], beh.get(stage["id"], "proven" if stage["kind"] == "formal" else "pass"))
                c["optional_outputs"] = ["cex.vcd", "bmc.log"] if stage["kind"] == "formal" else []
                return c
            ST.command_for = fake
            try:
                cdir = O.create(td / f"c{i}", TD.load_spec(), probe=probe)
                O.approve(cdir, "bench")
                a = O.run(cdir, repo, probe=probe, isolation={})
            finally:
                ST.command_for = real_cf
            recs = O.load_records(cdir)
            exits = [(r.get("execution") or {}).get("exit_status") for r in recs.values()]
            naive = "PASS" if exits and all(e == 0 for e in exits) else "NOT_PASS"
            rows.append({"scenario": name, "expected": want, "got": a["assessment"]["overall"],
                         "correct": a["assessment"]["overall"] == want, "false_success": (
                             a["assessment"]["overall"] == "OBJECTIVES_MET" and want != "OBJECTIVES_MET"),
                         "naive_all_exit_zero": naive,
                         "naive_false_success": naive == "PASS" and want != "OBJECTIVES_MET"})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    doc = {"machine": machine(), "started": M.utc_now()}
    root = Path(tempfile.mkdtemp(prefix="ava-day14-"))
    camp = {}
    for name in ("good", "buggy"):
        cdir, an, g, t = run_campaign(root, name, workers=3)
        camp[name] = {"campaign_id": cdir.name, "summary": O.summary(an), "timing": t,
                      "normalization_vs_raw": normalization_check(cdir, an),
                      "evidence_dir": str(keep_evidence(cdir, out).relative_to(out))}
        camp[name]["api_latency"] = api_latency(g, root, cdir.name)
        repro = {}
        for r in an["results"]:
            if r.get("execution_id") and r["stage"] in ("vl-sim", "iv-sim", "fv-prove", "cc-test", "vl-build"):
                if r["execution_id"] in repro:
                    continue
                with tempfile.TemporaryDirectory() as rd:
                    x = O.reproduce(cdir, r["execution_id"], REPO, Path(rd), confirm=True)
                repro[r["execution_id"]] = {k: x.get(k) for k in ("ran", "comparison", "reasons", "refused",
                                                                 "package_status", "package_gaps")}
        camp[name]["reproduction"] = repro
    doc["campaigns"] = camp
    timing = {"orchestrated_w1": [], "orchestrated_w3": [], "direct_sequential": []}
    usage0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    for i in range(a.repeats):
        for w in (1, 3):
            _, _, _, t = run_campaign(root, "good", workers=w)
            timing[f"orchestrated_w{w}"].append(t)
        with tempfile.TemporaryDirectory() as dd:
            timing["direct_sequential"].append(direct("good", dd))
    usage1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    doc["timing"] = timing
    doc["child_usage"] = {"cpu_user_s": round(usage1.ru_utime - usage0.ru_utime, 2),
                          "cpu_sys_s": round(usage1.ru_stime - usage0.ru_stime, 2),
                          "max_rss_mb": round(usage1.ru_maxrss / 1024, 1)}
    icarus = []
    for p in sorted(root.glob("CP-*/work/*iv-sim*/sim.log")):
        icarus.append(M.sha256_file(p))
    doc["icarus_sim_log_hashes"] = {"runs": len(icarus), "distinct_good_and_buggy": len(set(icarus))}
    doc["scenarios"] = scenarios()
    doc["ended"] = M.utc_now()
    (out / "bench14.json").write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    print(json.dumps({"good": camp["good"]["summary"]["overall"], "buggy": camp["buggy"]["summary"]["overall"],
                      "scenarios_correct": sum(r["correct"] for r in doc["scenarios"]),
                      "scenarios": len(doc["scenarios"])}))
    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
