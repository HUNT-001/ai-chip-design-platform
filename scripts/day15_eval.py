"""Day 15 evaluation: injected RTL faults, real tools, full regression vs Day 8 vs Day 15.

    python scripts/day15_eval.py --work /tmp/d15eval --out docs/day15/raw

1. Builds a scratch git repository holding phase15/ and the Day 14 drivers, with
   one baseline commit and one commit per fault scenario (the fault identities
   live only in this script; the planners see nothing but the git diff).
2. Runs the full regression at the baseline (real tools) to get measured
   durations, the history the Day 15 risk model reads, the graph the Day 8
   planner reads, and the first cache entries.
3. For every fault commit: runs the full regression (ground truth), plans with
   Day 8 (``campaign.planner.plan``) and Day 15 (``planning.service``), and runs
   the Day 15 plan for real through the adaptive engine with the cache.
4. Planner-level scenarios (missing mappings, wrong history, budget, missing
   tool, stale cache, interruption) reuse the measured outcomes above.

Everything measured is written to ``--out`` as JSON.  Runtimes of a selection
that was not executed on its own are the sum of the same tests' measured
durations in the ground-truth run, and are labelled ``measured_subset``.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ava_graph.campaign import planner as D8  # noqa: E402
from ava_graph.planning import cache as CA  # noqa: E402
from ava_graph.planning import engine as E  # noqa: E402
from ava_graph.planning import knowledge as K  # noqa: E402
from ava_graph.planning import service as SV  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402
from ava_graph.vcampaign import orchestrate as VO  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

CATALOG = "phase15/catalog.json"
ENGINEER = "Pavan (Day 15 evaluation)"
GIT_ENV = {"GIT_AUTHOR_NAME": "HUNT-001", "GIT_AUTHOR_EMAIL": "eval@localhost", "GIT_COMMITTER_NAME": "HUNT-001",
           "GIT_COMMITTER_EMAIL": "eval@localhost", "GIT_AUTHOR_DATE": "2026-12-23T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-12-23T00:00:00Z"}

R = "phase15/rtl/"
# Fault scenarios.  ``expect`` is written before any run (see DAY_15_EVALUATION_PROTOCOL.md).
FAULTS = [
    {"id": "S01", "title": "fault in a directly modified module (ALU SLTU made signed)", "class": "direct",
     "edits": [(R + "mc_alu.sv", "`MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};",
                "`MC_OP_SLTU: y_o = {31'b0, ($signed(a_i) < $signed(b_i))};")],
     "expect": "alu unit tests and the formal proof fail; Day 15 selects them (M5)"},
    {"id": "S02", "title": "fault in a dependent module (top overrides a new ALU parameter)", "class": "dependent",
     "edits": [(R + "mc_alu.sv", "module mc_alu (", "module mc_alu #(\n    parameter bit SHIFT_ARITH = 1'b0\n) ("),
               (R + "mc_alu.sv", "`MC_OP_SRL:  y_o = a_i >> b_i[4:0];",
                "`MC_OP_SRL:  y_o = SHIFT_ARITH ? $unsigned($signed(a_i) >>> b_i[4:0]) : a_i >> b_i[4:0];"),
               (R + "mc_top.sv", "mc_alu u_alu (", "mc_alu #(.SHIFT_ARITH(1'b1)) u_alu (")],
     "expect": "alu unit tests pass (default parameter); only top-level tests fail; Day 15 selects them (M4/M5/M6)"},
    {"id": "S03", "title": "interface/protocol fault (FIFO hides its last entry)", "class": "interface",
     "edits": [(R + "mc_fifo.sv", "assign out_valid_o = (count != '0);", "assign out_valid_o = (count > 3'd1);")],
     "expect": "fifo simulation, fifo formal and top tests fail"},
    {"id": "S04", "title": "state-machine fault (error state no longer sticky)", "class": "state_machine",
     "edits": [(R + "mc_ctrl.sv", "      ERR:  state_d = ERR;", "      ERR:  state_d = IDLE;")],
     "expect": "ctrl simulation, ctrl formal (err_sticky) and top smoke fail"},
    {"id": "S05", "title": "reset fault (FIFO count not reset); also the conflicting-outcomes case S15",
     "class": "reset",
     "edits": [(R + "mc_fifo.sv", "      count <= '0;\n", "")],
     "expect": "Verilator tests pass (2-state, count starts 0); Icarus top test fails (X); fifo formal fails "
               "(free initial count); Day 14 reports a cross-simulator conflict on mc_top.random"},
    {"id": "S06", "title": "arithmetic/datapath fault (SLL uses 4 shift bits)", "class": "datapath",
     "edits": [(R + "mc_alu.sv", "`MC_OP_SLL:  y_o = a_i << b_i[4:0];", "`MC_OP_SLL:  y_o = a_i << b_i[3:0];")],
     "expect": "alu unit tests and the proof fail"},
    {"id": "S07", "title": "regression only one test detects (reset released after one edge)", "class": "only_one",
     "edits": [(R + "mc_rst_sync.sv", "assign rst_sync_no = sync_q[1];", "assign rst_sync_no = sync_q[0];")],
     "expect": "only t_rst_sim fails; Day 15 selects it (M4/M5)"},
    {"id": "S08", "title": "fault with several correlated tests (register 0 writable)", "class": "correlated",
     "edits": [(R + "mc_regfile.sv", "end else if (we_i && waddr_i != 3'd0) begin", "end else if (we_i) begin"),
               (R + "mc_regfile.sv", "assign rdata_a_o = (raddr_a_i == 3'd0) ? 32'b0 : regs[raddr_a_i];",
                "assign rdata_a_o = regs[raddr_a_i];"),
               (R + "mc_regfile.sv", "assign rdata_b_o = (raddr_b_i == 3'd0) ? 32'b0 : regs[raddr_b_i];",
                "assign rdata_b_o = regs[raddr_b_i];"),
               (R + "mc_regfile.sv", "assign rdata_c_o = (raddr_c_i == 3'd0) ? 32'b0 : regs[raddr_c_i];",
                "assign rdata_c_o = regs[raddr_c_i];")],
     "expect": "regfile simulation and the top tests fail"},
    {"id": "S09", "title": "fault outside the statically visible region (top builds rst_sync through a macro)",
     "class": "outside_region",
     "edits": [(R + "mc_defs.svh", "`endif", "`define MC_RST_INST(n) mc_rst_sync n (.clk_i(clk_i), "
                                             ".rst_async_ni(rst_ni), .rst_sync_no(rst_n));\n`endif"),
               (R + "mc_top.sv", "  mc_rst_sync u_rst (.clk_i(clk_i), .rst_async_ni(rst_ni), .rst_sync_no(rst_n));",
                "  `MC_RST_INST(u_rst)"),
               (R + "mc_rst_sync.sv", "assign rst_sync_no = sync_q[1];", "assign rst_sync_no = sync_q[0];")],
     "expect": "the reader cannot see the instance inside the macro; impact marks mc_top unknown; the "
               "unknown-impact policy runs the full regression; t_rst_sim fails"},
    {"id": "S10", "title": "fault through a shared header (SUB encoding moved)", "class": "header",
     "edits": [(R + "mc_defs.svh", "`define MC_OP_SUB  4'd1", "`define MC_OP_SUB  4'd9")],
     "expect": "every user of the header is direct (alu, ctrl); alu tests and top tests fail"},
]
PLANNER_CASES = ["S11 missing test-to-objective mappings", "S12 incomplete execution history",
                 "S13 incorrect historical coverage data", "S14 outdated cached result",
                 "S15 conflicting execution outcomes (= S05)", "S16 mandatory tests under a constrained budget",
                 "S17 campaign interruption during execution", "S18 a tool unavailable during planning"]


def sh(cmd, cwd=None, env=None, check=True):
    return subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True,
                          check=check)


def make_repo(work: Path) -> Path:
    repo = work / "evalrepo"
    if repo.exists():
        shutil.rmtree(repo)
    for src in ("phase15", "ava_graph/vcampaign/drivers"):
        shutil.copytree(ROOT / src, repo / src, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    sh(["git", "init", "-q", "-b", "base"], cwd=repo)
    sh(["git", "add", "-A"], cwd=repo)
    sh(["git", "commit", "-qm", "baseline"], cwd=repo, env=GIT_ENV)
    for f in FAULTS:
        sh(["git", "checkout", "-q", "-b", f["id"], "base"], cwd=repo)
        for path, old, new in f["edits"]:
            p = repo / path
            text = p.read_text(encoding="utf-8")
            if old not in text:
                raise SystemExit(f"{f['id']}: edit target not found in {path}: {old!r}")
            p.write_text(text.replace(old, new, 1), encoding="utf-8")
        sh(["git", "commit", "-qam", f["id"]], cwd=repo, env=GIT_ENV)
    sh(["git", "checkout", "-q", "base"], cwd=repo)
    return repo


def rev(repo: Path, name: str) -> str:
    return sh(["git", "rev-parse", name], cwd=repo).stdout.strip()


def checkout(repo: Path, name: str) -> None:
    sh(["git", "checkout", "-q", name], cwd=repo)


def run_tests(repo: Path, cat: dict, tests: list, root: Path, nonce: str) -> dict:
    spec = E.vspec_for(tests, cat, nonce, [])
    ex = E.day14_executor(root, repo, ENGINEER)
    t0 = time.monotonic()
    out = ex(spec, f"{nonce}-{uuid.uuid4().hex[:8]}")
    wall = round(time.monotonic() - t0, 3)
    res = E.test_outcomes(cat, tests, out["analysis"])
    return {"campaign_id": out["campaign_id"], "wall_s": wall, "tests": res, "cdir": str(out["cdir"]),
            "conflicts": [{"check": c.get("check"), "type": c.get("type")} for c in out["analysis"].get("conflicts") or []],
            "assessment": out["analysis"]["assessment"]["overall"], "records": out["records"],
            "run_root": str(out["run_root"])}


def seed_cache(cache: CA.Cache, run: dict, cat: dict, repo: Path) -> int:
    n = 0
    for t in cat["tests"]:
        r = run["tests"][t["id"]]
        if r["outcome"] not in ("pass", "fail"):
            continue
        ident = CA.identity(t, repo, cat["design"], T.probe)
        sids = {s["id"] for s in t["stages"]}
        recs = [x for x in run["records"].values() if (x.get("test") or {}).get("id") in sids]
        dirs = {x["execution_id"]: Path(run["run_root"]) / x["execution_id"] for x in recs}
        n += bool(cache.put(ident, t["id"], recs, dirs, run["campaign_id"]))
    return n


def strip(run: dict) -> dict:
    return {k: v for k, v in run.items() if k not in ("records",)}


def day8_select(g: GraphStore, files: list, cat: dict) -> dict:
    owner = K.stage_owner(cat)
    try:
        p = D8.plan(g, {"kind": "changed_module", "files": files})
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"[:300], "selected": []}
    stages = [s["test"] for s in p["selected_tests"]]
    return {"selected": sorted({owner[s] for s in stages if s in owner}), "stages": stages,
            "excluded_reasons": {e["test"]: e["reason"] for e in p["excluded_tests"]}}


def detection(selected: list, truth: dict) -> dict:
    failing = sorted(t for t, r in truth.items() if r["outcome"] in ("fail", "invalid"))
    hit = sorted(set(selected) & set(failing))
    return {"failing_in_full": failing, "detecting_selected": hit, "detected": bool(hit) if failing else None,
            "missed_tests": sorted(set(failing) - set(selected))}


def subset_runtime(selected: list, truth: dict) -> float:
    return round(sum(truth[t].get("duration_s") or 0.0 for t in selected), 3)


def impact_only(out: Path) -> dict:
    """Impact precision/recall against the modules each fault commit edits (no tools needed).

    Truth for direct impact: the modules whose text the commit edits, plus every module in a file
    that uses a macro the commit changes.  Truth for indirect: every module that instantiates a
    truly direct module, read from the target RTL by hand-checked instance lists (mc_top here).
    """
    from ava_graph.planning import impact as I, revdiff as Dd, risk as RKm
    import glob as _g
    base = {Path(p).relative_to(ROOT).as_posix(): Path(p).read_text(encoding="utf-8")
            for p in _g.glob(str(ROOT / "phase15/**/*"), recursive=True)
            if os.path.isfile(p) and "__pycache__" not in Path(p).parts}
    cat = json.loads(base[CATALOG])
    truth_direct = {"S01": {"mc_alu"}, "S02": {"mc_alu", "mc_top"}, "S03": {"mc_fifo"}, "S04": {"mc_ctrl"},
                    "S05": {"mc_fifo"}, "S06": {"mc_alu"}, "S07": {"mc_rst_sync"},
                    "S08": {"mc_regfile"}, "S09": {"mc_top", "mc_rst_sync"}, "S10": {"mc_alu"}}
    parents = {"mc_alu": {"mc_top"}, "mc_ctrl": {"mc_top"}, "mc_fifo": {"mc_top"}, "mc_regfile": {"mc_top"},
               "mc_rst_sync": {"mc_top"}, "mc_top": set()}
    rows, tp, fp, fn, times, unknown_n, total_n = {}, 0, 0, 0, [], 0, 0
    for f in FAULTS:
        t = dict(base)
        for path, old, new in f["edits"]:
            t[path] = t[path].replace(old, new, 1)
        t0 = time.perf_counter()
        d = Dd.diff(Dd.MemTree(base), Dd.MemTree(t), ["phase15/"])
        model = K.build(cat, {p: x for p, x in t.items() if p.startswith("phase15/rtl/")})
        imp = I.analyze(d, model)
        rk = RKm.assess(imp, model)
        times.append(time.perf_counter() - t0)
        pred = {r["module"] for r in imp["modules"]["direct"]}
        true = truth_direct[f["id"]]
        tind = set().union(*(parents[m] for m in true)) - true
        pind = {r["module"] for r in imp["modules"]["indirect"]}
        unk = {r["module"] for r in imp["modules"]["unknown"]}
        missed = sorted((true | tind) - pred - pind - unk - {r["module"] for r in imp["modules"]["potential"]})
        tp += len(pred & true)
        fp += len(pred - true)
        fn += len(true - pred)
        unknown_n += len(unk)
        total_n += len(imp["bands"])
        rows[f["id"]] = {"classes": d["summary"]["classes"],
                         "module_classes": {m["module"]: (m["classes"], m["confidence"]) for m in d["modules"]},
                         "direct_pred": sorted(pred), "direct_true": sorted(true), "indirect_pred": sorted(pind),
                         "indirect_true": sorted(tind), "unknown": sorted(unk),
                         "potential": sorted(r["module"] for r in imp["modules"]["potential"]),
                         "wrongly_excluded": missed,
                         "risk_of_faulty_modules": {r["module"]: [r["score"], r["level"]] for r in rk["modules"]
                                                    if r["module"] in true}}
    res = {"per_fault": rows, "direct_precision": round(tp / (tp + fp), 3) if tp + fp else None,
           "direct_recall": round(tp / (tp + fn), 3) if tp + fn else None,
           "uncertainty_rate": round(unknown_n / total_n, 3) if total_n else None,
           "wrongly_excluded_total": sum(len(r["wrongly_excluded"]) for r in rows.values()),
           "runtime_s": {"median": round(statistics.median(times), 4), "max": round(max(times), 4)}}
    (out / "day15_impact.json").write_text(json.dumps(res, indent=1, sort_keys=True), encoding="utf-8")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--impact-only", action="store_true", help="impact metrics on the fault edits; no tools")
    ap.add_argument("--work", default="/tmp/d15eval")
    ap.add_argument("--out", default=str(ROOT / "docs/day15/raw"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--baseline-repeats", type=int, default=3)
    a = ap.parse_args()
    work, out = Path(a.work), Path(a.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    if a.impact_only:
        print(json.dumps({k: v for k, v in impact_only(out).items() if k != "per_fault"}, indent=1))
        return 0
    tools = {n: T.probe(n).get("version") for n in ("verilator", "iverilog", "yosys", "yosys-smtbmc", "z3",
                                                    "cocotb-config")}
    repo = make_repo(work)
    cat = json.loads((repo / CATALOG).read_text(encoding="utf-8"))
    alltests = [t["id"] for t in cat["tests"]]
    camps = work / "campaigns"
    camps.mkdir(exist_ok=True)
    cache = CA.Cache(work / "cache")
    base_sha = rev(repo, "base")
    results = {"tools": tools, "base": base_sha, "scenarios": {}, "faults": {f["id"]: {k: f[k] for k in
                                                                                       ("title", "class", "expect")}
                                                                             for f in FAULTS}}

    # baseline full regression (repeated for timing variability)
    checkout(repo, "base")
    base_runs = [run_tests(repo, cat, alltests, camps, f"base-full-{i}") for i in range(max(1, a.baseline_repeats))]
    base = base_runs[0]
    results["baseline"] = {"runs": [strip(r) for r in base_runs],
                           "wall_s": [r["wall_s"] for r in base_runs],
                           "wall_median_s": statistics.median(r["wall_s"] for r in base_runs),
                           "all_pass": all(r["outcome"] == "pass" for r in base["tests"].values())}
    hist = [{"schema": K.HISTORY_SCHEMA, "test": t, "revision": base_sha, "outcome": r["outcome"],
             "duration_s": r["duration_s"], "execution": (r["executions"] or [None])[-1], "changed_modules": []}
            for run in base_runs for t, r in run["tests"].items()]
    results["baseline"]["cache_seeded"] = seed_cache(cache, base, cat, repo)
    g = GraphStore()
    try:
        from ava_graph.ingest import git as GI
        VO.ingest(g, Path(base["cdir"]), repo)
        link = GI.link_sources(g, repo, "evalrepo")
        results["baseline"]["day8_graph"] = {"executions": len(g.of_kind("Execution")),
                                             "tests": len(g.of_kind("Test")), "source_links": link}
    except Exception as exc:  # noqa: BLE001
        results["baseline"]["day8_graph"] = {"error": f"{type(exc).__name__}: {exc}"[:300]}

    for f in FAULTS:
        if a.only and f["id"] not in a.only:
            continue
        sid = f["id"]
        checkout(repo, sid)
        tgt = rev(repo, sid)
        truth_run = run_tests(repo, cat, alltests, camps, f"{sid}-full")
        truth = truth_run["tests"]
        t0 = time.perf_counter()
        b = SV.plan_change(repo, base_sha, tgt, CATALOG, history=hist, probe=T.probe)
        plan_s = round(time.perf_counter() - t0, 4)
        plan = b["plan"]
        files = [x["path"] for x in b["diff"]["files"] if x["category"] == "rtl"]
        t1 = time.perf_counter()
        d8 = day8_select(g, files, cat)
        d8_s = round(time.perf_counter() - t1, 4)
        # Day 15 plan executed for real: adaptive engine + cache
        pdir = E.create(work / "plans" / sid, plan, b["impact"], b["risk"])
        E.approve(pdir, ENGINEER, allow_expansion=True)
        files_t = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8")
                   for p in (repo / "phase15/rtl").rglob("*") if p.is_file()}
        model = K.build(cat, files_t, history=hist)
        ex = E.day14_executor(camps, repo, ENGINEER)
        rep = E.execute(pdir, model, cat, repo, ex, cache=cache, probe=T.probe)
        # the same plan again: every result should come from the cache
        pdir2 = E.create(work / "plans_rerun" / sid, plan, b["impact"], b["risk"])
        E.approve(pdir2, ENGINEER, allow_expansion=True)
        rep2 = E.execute(pdir2, model, cat, repo, ex, cache=cache, probe=T.probe)
        sel15 = plan["selected"]
        run15 = sorted(rep["settled"])
        results["scenarios"][sid] = {
            "target": tgt, "files": b["diff"]["files"], "classes": b["diff"]["summary"]["classes"],
            "bands": {k: v for k, v in b["impact"]["bands"].items() if v != "unaffected"},
            "risk": [(r["module"], r["score"], r["level"]) for r in b["risk"]["modules"]],
            "full": {"wall_s": truth_run["wall_s"], "campaign": truth_run["campaign_id"],
                     "outcomes": {t: r["outcome"] for t, r in truth.items()},
                     "durations": {t: r["duration_s"] for t, r in truth.items()},
                     "conflicts": truth_run["conflicts"], "assessment": truth_run["assessment"]},
            "day8": {**d8, "plan_s": d8_s, **detection(d8["selected"], truth),
                     "measured_subset_s": subset_runtime(d8["selected"], truth)},
            "day15": {"selected": sel15, "mandatory": plan["mandatory"], "status": plan["status"],
                      "plan_s": plan_s, **detection(sel15, truth),
                      "measured_subset_s": subset_runtime(sel15, truth),
                      "decisions": {d["test"]: d["rules"] for d in plan["decisions"]},
                      "unresolved_objectives": plan["unresolved_objectives"]},
            "day15_adaptive": {"stop": rep["assessment"]["stop"], "settled": {t: r["outcome"] for t, r in
                                                                             rep["settled"].items()},
                               "added_by_expansion": rep["added_by_expansion"], "actual": rep["actual"],
                               "rounds": [{k: r[k] for k in ("round", "ran", "reused", "campaign_id", "elapsed_s")}
                                          for r in rep["rounds"]],
                               **detection(run15, truth)},
            "day15_rerun_cached": {"stop": rep2["assessment"]["stop"], "actual": rep2["actual"],
                                   "same_outcomes": {t: r["outcome"] for t, r in rep2["settled"].items()} ==
                                   {t: r["outcome"] for t, r in rep["settled"].items()}},
        }
        print(sid, "full fails:", results["scenarios"][sid]["day15"]["failing_in_full"],
              "d15 sel:", len(sel15), "detected:", results["scenarios"][sid]["day15"]["detected"],
              "d8 detected:", results["scenarios"][sid]["day8"]["detected"], flush=True)
        (out / "day15_eval.json").write_text(json.dumps(results, indent=1, sort_keys=True, default=str),
                                             encoding="utf-8")

    # planner-level cases, on measured outcomes
    if "S01" in results["scenarios"]:
        planner_cases(repo, cat, base_sha, hist, results, cache, camps, work)
    (out / "day15_eval.json").write_text(json.dumps(results, indent=1, sort_keys=True, default=str), encoding="utf-8")
    return 0


def planner_cases(repo, cat, base_sha, hist, results, cache, camps, work):
    pc = {}
    s01 = results["scenarios"]["S01"]
    truth = {t: {"outcome": o} for t, o in s01["full"]["outcomes"].items()}
    tgt = s01["target"]
    # S11 missing mappings: the catalog forgets what the ALU tests verify and exercise
    c11 = copy.deepcopy(cat)
    for t in c11["tests"]:
        if t["id"].startswith("t_alu"):
            t["exercises"], t["verifies"], t["dut_top"] = [], [], None
    b = SV.plan_change(repo, base_sha, tgt, CATALOG, history=hist, constraints={},
                       base_tree=None, target_tree=_CatTree(repo, tgt, c11))
    alu = next(r for r in b["risk"]["modules"] if r["module"] == "mc_alu")
    pc["S11"] = {"selected": b["plan"]["selected"], **detection(b["plan"]["selected"], truth),
                 "alu_risk": {"score": alu["score"], "missing": alu["missing_information"]},
                 "gaps": b["impact"]["gaps"]}
    # S12 incomplete history: no history at all
    b = SV.plan_change(repo, base_sha, tgt, CATALOG, history=[])
    pc["S12"] = {"selected": b["plan"]["selected"], **detection(b["plan"]["selected"], truth),
                 "estimate": b["plan"]["estimate"],
                 "missing_factors": sorted({f["id"] for r in b["risk"]["modules"] for f in r["factors"]
                                            if f["kind"] == "missing"})}
    # S13 wrong history: claims t_fifo_sim failed when mc_alu changed, and t_alu_sim never ran
    wrong = [h for h in hist if h["test"] != "t_alu_sim"] + [
        {"schema": K.HISTORY_SCHEMA, "test": "t_fifo_sim", "revision": "fake", "outcome": "fail",
         "duration_s": 1.0, "changed_modules": ["mc_alu"], "execution": "fabricated-for-S13"}]
    b = SV.plan_change(repo, base_sha, tgt, CATALOG, history=wrong)
    pc["S13"] = {"selected": b["plan"]["selected"], "mandatory": b["plan"]["mandatory"],
                 **detection(b["plan"]["selected"], truth),
                 "fifo_sim_decision": next(d["rules"] for d in b["plan"]["decisions"] if d["test"] == "t_fifo_sim")}
    # S14 outdated cache: the baseline entry of t_alu_sim at the S01 revision, and a tampered entry
    checkout(repo, "S01")
    t_alu = next(t for t in cat["tests"] if t["id"] == "t_alu_sim")
    miss = cache.lookup(CA.identity(t_alu, repo, cat["design"], T.probe), repo)
    checkout(repo, "base")
    ident = CA.identity(t_alu, repo, cat["design"], T.probe)
    hit = cache.lookup(ident, repo)
    victim = next(Path(cache._dir(ident["key"])).glob("runs/*alu-sim-run*/sim.log"), None)
    if victim:
        victim.write_text(victim.read_text(encoding="utf-8") + "\nSIM_RESULT PASS n=1 fails=0\n", encoding="utf-8")
    tampered = cache.lookup(ident, repo)
    pc["S14"] = {"changed_rtl_lookup": miss["decision"], "same_rtl_lookup": hit["decision"],
                 "tampered_lookup": tampered["decision"], "tampered_reason": tampered["reasons"][:1]}
    # S15 conflicting outcomes: S05's measured runs
    if "S05" in results["scenarios"]:
        s05 = results["scenarios"]["S05"]
        pc["S15"] = {"full_conflicts": s05["full"]["conflicts"], "full_outcomes": s05["full"]["outcomes"],
                     "day15_stop": s05["day15_adaptive"]["stop"]}
    # S16 mandatory under budget
    b = SV.plan_change(repo, base_sha, tgt, CATALOG, history=hist, constraints={"budget_s": 1.0})
    pc["S16"] = {"status": b["plan"]["status"], "selected_equals_mandatory_superset":
                 set(b["plan"]["mandatory"]) <= set(b["plan"]["selected"]),
                 "if_cut": b["plan"]["budget"]["if_cut_to_budget"]}
    # S17 interruption during a real run, then resume (S04)
    if "S04" in results["scenarios"]:
        checkout(repo, "S04")
        s04 = results["scenarios"]["S04"]
        b = SV.plan_change(repo, base_sha, s04["target"], CATALOG, history=hist)
        pdir = E.create(work / "plans_interrupt", b["plan"], b["impact"], b["risk"])
        E.approve(pdir, ENGINEER)
        files_t = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8")
                   for p in (repo / "phase15/rtl").rglob("*") if p.is_file()}
        model = K.build(cat, files_t, history=hist)
        ex = E.day14_executor(camps, repo, ENGINEER)
        first = E.execute(pdir, model, cat, repo, ex, cache=None, probe=T.probe, interrupt_after_round=1)
        settled1 = copy.deepcopy(E.state(pdir)["settled"])
        second = E.execute(pdir, model, cat, repo, ex, cache=None, probe=T.probe)
        pc["S17"] = {"first": {"state": first.get("state"), "pending": first.get("pending")},
                     "resumed_stop": second["assessment"]["stop"],
                     "rounds": [{k: r[k] for k in ("round", "ran", "campaign_id")} for r in second["rounds"]],
                     "settled_kept": all(second["settled"][t] == settled1[t] for t in settled1),
                     "rerun_of_settled": sorted(set(settled1) & {t for r in second["rounds"][1:] for t in r["ran"]})}
        checkout(repo, "base")
    # S18 tool unavailable: yosys missing when planning
    probe = lambda n: {"name": n, "version": None if n in ("yosys", "yosys-smtbmc") else T.probe(n).get("version")}  # noqa: E731
    b = SV.plan_change(repo, base_sha, tgt, CATALOG, history=hist, probe=probe)
    pc["S18"] = {"status": b["plan"]["status"], "reasons": b["plan"]["status_reasons"],
                 "tools_unavailable": b["plan"]["tools_unavailable"]}
    results["planner_cases"] = pc


class _CatTree:
    """The target revision with a replaced catalog (S11)."""
    def __init__(self, repo, rev_, cat):
        from ava_graph.planning import revdiff as D
        self._t = D.GitTree(repo, rev_)
        self._cat = json.dumps(cat)
        self.commit, self.label = self._t.commit, self._t.label

    def paths(self, roots):
        return self._t.paths(roots)

    def read(self, path):
        return self._cat if path == CATALOG else self._t.read(path)


if __name__ == "__main__":
    sys.exit(main())
