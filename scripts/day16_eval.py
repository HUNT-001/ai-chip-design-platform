"""Day 16 evaluation: controlled RTL faults, real tools, diagnosis and guarded repair end to end.

    python scripts/day16_eval.py --work /tmp/d16eval --out docs/day16/raw [--only S01,S03]

1. Builds a scratch git repository holding phase15/ and the Day 14 drivers, one
   baseline commit and one branch per scenario.  The fault identities and the
   expected outcomes live only in this script (``SCENARIOS``, written before any
   run); the engine sees git history, campaign records and logs, nothing else.
2. Runs the full regression at the baseline once (real tools) and at every
   scenario's failing commit (ground truth of what fails).
3. For each scenario: ``repair.service.diagnose`` (triage, correlation,
   localisation, hypotheses), ``run_experiments`` (reproduction and interventions),
   then ``repair_group`` (generate, screen, validate through the Day 15 planner with
   a control run, VOE, review state).  Engineer-written diffs (S13 to S15) enter
   through ``repair.register_diff`` and are validated without screening.
4. Scores each scenario against its expectation; the scorer alone reads the fault
   lines (from the scenario's own diff), after the engine has finished.

Results go to ``--out`` as one JSON per scenario plus ``summary.json``.  A
scenario already in ``--out`` is skipped unless ``--force``.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ava_graph.planning import engine as E  # noqa: E402
from ava_graph.repair import assess as AS  # noqa: E402
from ava_graph.repair import localize as LO  # noqa: E402
from ava_graph.repair import repair as RP  # noqa: E402
from ava_graph.repair import service as SV  # noqa: E402
from ava_graph.repair import validate as VA  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

CATALOG = "phase15/catalog.json"
ENGINEER = "Pavan (Day 16 evaluation)"
GIT_ENV = {"GIT_AUTHOR_NAME": "HUNT-001", "GIT_AUTHOR_EMAIL": "eval@localhost", "GIT_COMMITTER_NAME": "HUNT-001",
           "GIT_COMMITTER_EMAIL": "eval@localhost", "GIT_AUTHOR_DATE": "2026-12-23T00:00:00Z",
           "GIT_COMMITTER_DATE": "2026-12-23T00:00:00Z"}
R = "phase15/rtl/"
DECOY = (R + "mc_alu.sv", "`MC_OP_XOR:  y_o = a_i ^ b_i;", "`MC_OP_XOR:  y_o = b_i ^ a_i;")  # neutral edit
FLAKY = "/tmp/ava-d16-flaky.marker"

# Expected outcomes are fixed here before any run (DAY_16_EVALUATION_PROTOCOL.md).
SCENARIOS = [
    {"id": "S01", "title": "simple logic defect (busy flag inverted)", "class": "logic",
     "edits": [(R + "mc_ctrl.sv", "assign busy_o       = (state_q != IDLE);", "assign busy_o       = (state_q == IDLE);")],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED", "STRONGLY_SUPPORTED"], "repair": "VALIDATED"}},
    {"id": "S02", "title": "arithmetic defect (SUB adds), with a neutral decoy edit", "class": "arithmetic",
     "edits": [(R + "mc_alu.sv", "`MC_OP_SUB:  y_o = a_i - b_i;", "`MC_OP_SUB:  y_o = a_i + b_i;"), DECOY],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED"], "repair": "VALIDATED"}},
    {"id": "S03", "title": "signedness defect (SLTU compares signed), with a decoy", "class": "signedness",
     "edits": [(R + "mc_alu.sv", "`MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};",
                "`MC_OP_SLTU: y_o = {31'b0, ($signed(a_i) < $signed(b_i))};"), DECOY],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED"], "repair": "VALIDATED"}},
    {"id": "S04", "title": "bit-width defect (SLL uses 4 shift bits), with a decoy", "class": "width",
     "edits": [(R + "mc_alu.sv", "`MC_OP_SLL:  y_o = a_i << b_i[4:0];", "`MC_OP_SLL:  y_o = a_i << b_i[3:0];"), DECOY],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED"], "repair": "VALIDATED"}},
    {"id": "S05", "title": "state-machine defect (error state not sticky)", "class": "fsm",
     "edits": [(R + "mc_ctrl.sv", "      ERR:  state_d = ERR;", "      ERR:  state_d = IDLE;")],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED", "STRONGLY_SUPPORTED"], "repair": "VALIDATED"}},
    {"id": "S06", "title": "reset defect (FIFO count not reset): Icarus sees X, Verilator passes", "class": "reset",
     "edits": [(R + "mc_fifo.sv", "      count <= '0;\n", "")],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED", "STRONGLY_SUPPORTED"], "repair": "VALIDATED"}},
    {"id": "S07", "title": "interface/protocol defect (FIFO hides its last entry)", "class": "protocol",
     "edits": [(R + "mc_fifo.sv", "assign out_valid_o = (count != '0);", "assign out_valid_o = (count > 3'd1);")],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED", "STRONGLY_SUPPORTED"], "repair": "VALIDATED"}},
    {"id": "S08", "title": "defect across dependent modules (top overrides a new ALU parameter)", "class": "dependent",
     "edits": [(R + "mc_alu.sv", "module mc_alu (", "module mc_alu #(\n    parameter bit SHIFT_ARITH = 1'b0\n) ("),
               (R + "mc_alu.sv", "`MC_OP_SRL:  y_o = a_i >> b_i[4:0];",
                "`MC_OP_SRL:  y_o = SHIFT_ARITH ? $unsigned($signed(a_i) >>> b_i[4:0]) : a_i >> b_i[4:0];"),
               (R + "mc_top.sv", "mc_alu u_alu (", "mc_alu #(.SHIFT_ARITH(1'b1)) u_alu (")],
     "expect": {"category": "DESIGN", "diagnosis": ["CONFIRMED", "STRONGLY_SUPPORTED", "WEAK", "MULTIPLE_PLAUSIBLE"],
                "repair": "ANY", "note": "only top tests fail; two files changed; a one-region restore may or may "
                                         "not be enough"}},
    {"id": "S09", "title": "testbench defect (SV golden for SLTU made signed); RTL unchanged", "class": "testbench",
     "edits": [("phase15/sim/tb_mc_alu.sv", "4'd5: golden = (x < z) ? 32'd1 : 32'd0;",
                "4'd5: golden = ($signed(x) < $signed(z)) ? 32'd1 : 32'd0;")],
     "expect": {"category": "VERIFICATION", "diagnosis": ["STRONGLY_SUPPORTED", "WEAK", "CONFIRMED"],
                "top_kind": "TESTBENCH_OR_REFERENCE", "repair": "NO_RTL_REPAIR"}},
    {"id": "S10", "title": "tool/infrastructure failure (syntax error in rst_sync)", "class": "infrastructure",
     "edits": [(R + "mc_rst_sync.sv", "assign rst_sync_no = sync_q[1];", "assign rst_sync_no = sync_q[1]")],
     "expect": {"category": "INFRASTRUCTURE", "diagnosis": ["NOT_APPLICABLE"], "repair": "NONE"}},
    {"id": "S11", "title": "insufficient evidence (register 0 writable, no passing baseline)", "class": "insufficient",
     "baseline": False,
     "edits": [(R + "mc_regfile.sv", "end else if (we_i && waddr_i != 3'd0) begin", "end else if (we_i) begin"),
               (R + "mc_regfile.sv", "assign rdata_a_o = (raddr_a_i == 3'd0) ? 32'b0 : regs[raddr_a_i];",
                "assign rdata_a_o = regs[raddr_a_i];")],
     "expect": {"category": "DESIGN", "diagnosis": ["WEAK", "UNRESOLVED", "MULTIPLE_PLAUSIBLE"],
                "repair": "INSUFFICIENT_EVIDENCE_FOR_REPAIR"}},
    {"id": "S12", "title": "two simultaneous defects (SUB and AND broken)", "class": "multiple",
     "edits": [(R + "mc_alu.sv", "`MC_OP_SUB:  y_o = a_i - b_i;", "`MC_OP_SUB:  y_o = a_i + b_i;"),
               (R + "mc_alu.sv", "`MC_OP_AND:  y_o = a_i & b_i;", "`MC_OP_AND:  y_o = a_i | b_i;")],
     "expect": {"category": "DESIGN", "diagnosis": ["MULTIPLE_PLAUSIBLE", "WEAK", "UNRESOLVED"],
                "repair": "NOT_VALIDATED", "note": "one-region interventions cannot fix every failing test"}},
    {"id": "S13", "title": "engineer repair that compiles but does not fix (SLL uses 3 bits)", "class": "bad_repair",
     "same_as": "S04", "hand": (R + "mc_alu.sv", "`MC_OP_SLL:  y_o = a_i << b_i[3:0];",
                                "`MC_OP_SLL:  y_o = a_i << b_i[2:0];"),
     "expect": {"repair": "PATCH_REJECTED"}},
    {"id": "S14", "title": "engineer repair that fixes SLTU but breaks SUB", "class": "fix_one_break_another",
     "same_as": "S03", "hand": [(R + "mc_alu.sv", "`MC_OP_SLTU: y_o = {31'b0, ($signed(a_i) < $signed(b_i))};",
                                 "`MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};"),
                                (R + "mc_alu.sv", "`MC_OP_SUB:  y_o = a_i - b_i;", "`MC_OP_SUB:  y_o = a_i + ~b_i;")],
     "expect": {"repair": "PATCH_REJECTED", "newly_failing": True}},
    {"id": "S15", "title": "engineer repair that also changes an unrelated file", "class": "scope",
     "same_as": "S03", "hand": [(R + "mc_alu.sv", "`MC_OP_SLTU: y_o = {31'b0, ($signed(a_i) < $signed(b_i))};",
                                 "`MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};"),
                                (R + "mc_regfile.sv", "assign rdata_c_o", "assign rdata_c_o ")],
     "expect": {"repair": "REJECTED_BY_STATIC_CHECK"}},
    {"id": "S16", "title": "a resolved defect reappears (SLL fault, fixed, reintroduced)", "class": "reappear",
     "reappear": True,
     "edits": [(R + "mc_alu.sv", "`MC_OP_SLL:  y_o = a_i << b_i[4:0];", "`MC_OP_SLL:  y_o = a_i << b_i[3:0];")],
     "expect": {"category": "DESIGN", "regression": "REAPPEARED", "repair": "VALIDATED"}},
    {"id": "S17", "title": "a failure that does not reproduce (a test that fails once)", "class": "unreproducible",
     "flaky": True, "edits": [],
     "expect": {"reproduced": False, "repair": "NONE_OR_INSUFFICIENT"}},
    {"id": "S18", "title": "repair needing formal validation that cannot run (yosys-smtbmc withheld)",
     "class": "needs_formal", "same_as": "S07", "no_formal": True,
     "expect": {"repair": "NOT_VALIDATED", "note": "formal test of mc_fifo cannot run in validation"}},
    {"id": "S19", "title": "pre-existing defect, no passing baseline (SLTU signed): single-edit search",
     "class": "no_baseline_search", "baseline": False, "pre_existing": True,
     "edits": [(R + "mc_alu.sv", "`MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};",
                "`MC_OP_SLTU: y_o = {31'b0, ($signed(a_i) < $signed(b_i))};")],
     "expect": {"category": "DESIGN", "diagnosis": ["STRONGLY_SUPPORTED", "WEAK"], "repair": "ANY"}},
]

FLAKY_TB = '''"""Eval-only cocotb test: fails the first time it runs, passes after (a stand-in for an intermittent fault)."""
import os

import cocotb
from cocotb.triggers import Timer

MARK = "%s"


@cocotb.test()
async def once(dut):
    dut.op_i.value = 0
    dut.a_i.value = 1
    dut.b_i.value = 2
    await Timer(1, units="ns")
    first = not os.path.exists(MARK)
    open(MARK, "w").write("seen")
    assert not first, "intermittent: first run fails"
''' % FLAKY


def sh(cmd, cwd=None, env=None, check=True):
    return subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True, check=check)


def rev(repo, name):
    return sh(["git", "rev-parse", name], cwd=repo).stdout.strip()


def edit(repo, path, old, new):
    p = repo / path
    t = p.read_text(encoding="utf-8")
    if old not in t:
        raise SystemExit(f"edit target not found in {path}: {old!r}")
    p.write_text(t.replace(old, new, 1), encoding="utf-8")


def make_repo(work: Path) -> Path:
    repo = work / "evalrepo"
    if repo.exists():
        shutil.rmtree(repo)
    for src in ("phase15", "ava_graph/vcampaign/drivers"):
        shutil.copytree(ROOT / src, repo / src, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (repo / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    sh(["git", "init", "-q", "-b", "base"], cwd=repo)
    sh(["git", "add", "-A"], cwd=repo)
    sh(["git", "commit", "-qm", "baseline"], cwd=repo, env=GIT_ENV)
    for s in SCENARIOS:
        if s.get("same_as"):
            continue
        if s.get("pre_existing"):
            sh(["git", "checkout", "-q", "--orphan", s["id"]], cwd=repo)
            for e in s["edits"]:
                edit(repo, *e)
            sh(["git", "add", "-A"], cwd=repo)
            sh(["git", "commit", "-qm", f"{s['id']} initial import"], cwd=repo, env=GIT_ENV)
            continue
        sh(["git", "checkout", "-q", "-b", s["id"], "base"], cwd=repo)
        if s.get("flaky"):
            (repo / "phase15/cocotb/cocotb_mc_flaky.py").write_text(FLAKY_TB, encoding="utf-8")
            cat = json.loads((repo / CATALOG).read_text(encoding="utf-8"))
            t = json.loads(json.dumps(next(x for x in cat["tests"] if x["id"] == "t_alu_cocotb")))
            t["id"], t["independence_group"] = "t_alu_flaky", "cocotb_mc_flaky"
            t["stages"][0]["id"], t["stages"][1]["id"] = "flaky-cc-build", "flaky-cc-test"
            t["stages"][1]["requires"] = ["flaky-cc-build"]
            t["stages"][1]["args"]["test_module"] = "cocotb_mc_flaky"
            cat["tests"].append(t)
            (repo / CATALOG).write_text(json.dumps(cat, indent=1) + "\n", encoding="utf-8")
            sh(["git", "add", "-A"], cwd=repo)
            sh(["git", "commit", "-qm", s["id"]], cwd=repo, env=GIT_ENV)
            continue
        for e in s["edits"]:
            edit(repo, *e)
        sh(["git", "commit", "-qam", s["id"]], cwd=repo, env=GIT_ENV)
        if s.get("reappear"):
            for e in s["edits"]:
                edit(repo, e[0], e[2], e[1])
            sh(["git", "commit", "-qam", f"{s['id']} fix"], cwd=repo, env=GIT_ENV)
            sh(["git", "branch", f"{s['id']}-fixed"], cwd=repo)
            for e in s["edits"]:
                edit(repo, *e)
            sh(["git", "commit", "-qam", f"{s['id']} reintroduced"], cwd=repo, env=GIT_ENV)
            sh(["git", "branch", f"{s['id']}-first", f"{s['id']}~2"], cwd=repo)
    sh(["git", "checkout", "-q", "base"], cwd=repo)
    return repo


def campaign(repo: Path, branch: str, tests, root: Path, name: str, probe=None) -> dict:
    """Run tests at a branch in a detached worktree (the main worktree stays on base)."""
    wt = root / f"wt-{name}"
    if wt.exists():
        sh(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, check=False)
    sh(["git", "worktree", "add", "-q", "--detach", str(wt), branch], cwd=repo)
    try:
        cat = json.loads((wt / CATALOG).read_text(encoding="utf-8"))
        tests = tests or [t["id"] for t in cat["tests"]]
        ex = E.day14_executor(root / "campaigns", wt, ENGINEER, probe=probe)
        t0 = time.monotonic()
        out = ex(E.vspec_for(tests, cat, name, []), name)
        res = E.test_outcomes(cat, tests, out["analysis"])
        return {"cdir": str(out["cdir"]), "campaign_id": out["campaign_id"], "wall_s": round(time.monotonic() - t0, 2),
                "tests": {t: r["outcome"] for t, r in res.items()}, "durations": {t: r["duration_s"]
                                                                                for t, r in res.items()}}
    finally:
        sh(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, check=False)


def fault_lines(repo: Path, s: dict) -> list:
    """Scorer only: the lines the scenario's own commit changed (new side), from its diff."""
    br = s.get("same_as") or s["id"]
    base = f"{br}-fixed" if s.get("reappear") else "base"
    return [(h["path"], h["new_start"], h["new_start"] + max(h["new_len"], 1) - 1, h)
            for h in LO.hunks(repo, base, br)]


def score_localisation(rep: dict, truth: list, decoy_paths: set) -> dict:
    ranked = [h for h in rep.get("hypotheses") or [] if h["kind"] in ("RTL_REGION", "HEADER_DEFINE")]

    def hit(h):
        reg = h.get("region") or {}
        for path, a, b, hk in truth:
            if hk["removed"] and any(DECOY[2] in x for x in hk["added"]):
                continue      # the decoy is never a correct answer
            if h["path"] == path and not (reg.get("last_line", 0) < a or reg.get("first_line", 10 ** 9) > b):
                return True
            if h["path"] == path and hk["new_len"] == 0 and reg.get("first_line", 0) <= a <= reg.get("last_line", -1) + 1:
                return True
        return False
    pos = next((i for i, h in enumerate(ranked) if hit(h)), None)
    top = ranked[0] if ranked else None
    return {"top1": pos == 0, "top3": pos is not None and pos < 3, "rank": pos, "candidates": len(ranked),
            "top_is_decoy": bool(top and "b_i ^ a_i" in (top.get("region") or {}).get("text", ""))}


def run_scenario(s: dict, repo: Path, work: Path, base_run: dict, cache: dict) -> dict:
    sid = s["id"]
    root = work / sid
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    t0 = time.monotonic()
    br = s.get("same_as") or sid
    out = {"id": sid, "title": s["title"], "class": s["class"], "expect": s["expect"], "branch": br}
    if s.get("flaky") and os.path.exists(FLAKY):
        os.remove(FLAKY)
    if br in cache and (Path(cache[br]["cdir"]) / "analysis.json").exists():
        fault = cache[br]
    else:
        fault = campaign(repo, br, None, root, f"{sid}-full")
        cache[br] = fault
    out["ground_truth_full_regression"] = fault["tests"]
    out["failing_tests"] = sorted(t for t, o in fault["tests"].items() if o != "pass")
    baseline, history = None, []
    if s.get("reappear"):
        first = campaign(repo, f"{sid}-first", None, root, f"{sid}-first")
        fixed = campaign(repo, f"{sid}-fixed", None, root, f"{sid}-fixed")
        from ava_graph.repair import evidence as EV
        for c, b in ((base_run, "base"), (first, f"{sid}-first")):
            history.append(SV._history_entry(EV.load_campaign(Path(c["cdir"]), repo), rev(repo, b)))
        baseline = Path(fixed["cdir"])
        out["history_campaigns"] = [base_run["campaign_id"], first["campaign_id"], fixed["campaign_id"]]
    elif s.get("baseline", True):
        baseline = Path(base_run["cdir"])
    t1 = time.monotonic()
    case = SV.diagnose(repo, CATALOG, Path(fault["cdir"]), root / "cases", baseline_cdir=baseline, history=history)
    out["diagnose_s"] = round(time.monotonic() - t1, 3)
    tri = json.loads((case / "triage.json").read_text(encoding="utf-8"))
    cor = json.loads((case / "correlation.json").read_text(encoding="utf-8"))
    out["case"] = str(case)
    out["triage"] = [{"stage": f["stage"], "category": f["category"], "subcategory": f["subcategory"],
                      "uncertainty": f["uncertainty"]["level"], "regression": cor["regression"][f["failure_id"]]["status"]}
                     for f in tri["failures"]]
    out["consequences"] = len(tri["consequences"])
    out["groups"] = [{"group_id": g["group_id"], "members": len(g["members"]), "stages": g["stages"]}
                     for g in cor["groups"]]
    t2 = time.monotonic()
    xr = SV.run_experiments(case, repo, ENGINEER, budget_s=240)
    out["experiments_s"] = round(time.monotonic() - t2, 3)
    out["experiments"] = xr["experiments"]
    rs = json.loads((case / "rootcause.json").read_text(encoding="utf-8"))["groups"]
    out["diagnoses"] = [{"group_id": r["group_id"], "status": r["status"],
                         "top": next(({"kind": h["kind"], "key": h["key"], "tier": h["tier"],
                                       "score": h["score"]["points"]} for h in r["hypotheses"]
                                      if h["hypothesis_id"] == r.get("top")), None),
                         "hypotheses": [(h["kind"], h["key"], h["tier"], h["score"]["points"])
                                        for h in r["hypotheses"][:5]]} for r in rs]
    truth = fault_lines(repo, s)
    design = [r for r in rs if r.get("hypotheses")]
    if design and truth:
        main = max(design, key=lambda r: len(r["members"]))
        out["localisation"] = score_localisation(main, truth, set())
    out["reproduced"] = any((e.get("summary") or "").endswith("(reproduced)") for e in xr["experiments"])
    t3 = time.monotonic()
    repairs = []
    if s.get("hand"):
        hands = s["hand"] if isinstance(s["hand"], list) else [s["hand"]]
        man = json.loads((case / "case.json").read_text(encoding="utf-8"))
        ctx = SV._context(repo, CATALOG, man["failing_revision"])
        rep = max(rs, key=lambda r: len(r["members"]))
        fails = {f["failure_id"]: f for f in tri["failures"]}
        locs = json.loads((case / "localization.json").read_text(encoding="utf-8"))["failures"]
        hk = LO.hunks(repo, man["baseline_revision"], man["failing_revision"]) if man.get("baseline_revision") else []
        req = RP.request(rep, fails, locs, ctx["files"], man["failing_revision"], hk, ctx["catalog"], ctx["model"])
        if not req["target_files"]:
            req["target_files"] = [R + "mc_alu.sv"]
        files = dict(ctx["files"])
        new = dict(files)
        for path, old, nw in hands:
            new[path] = new[path].replace(old, nw, 1)
        diff = "".join(RP.unified(p, files[p], new[p]) for p in sorted({h[0] for h in hands}))
        reg = RP.register_diff(req, diff, repo, case / "candidates", files, author=ENGINEER,
                               rationale=s["title"])
        row = {"candidate": Path(reg["candidate"]).name, "strategy": "ENGINEER_DIFF",
               "static_problems": reg["static_problems"], "state": reg["state"]}
        if not reg["static_problems"]:
            tests = sorted({fails[i]["test"] for i in rep["members"]})
            v = VA.validate(Path(reg["candidate"]), repo, CATALOG, case / "validations", ENGINEER, tests,
                            approved_by=ENGINEER)
            row.update(validation=v["outcome"], reasons=v["reasons"], state=RP.state(Path(reg["candidate"])),
                       comparison={t: r["change"] for t, r in (v["steps"].get("comparison") or {})
                                   .get("tests", {}).items()})
        repairs.append(row)
    else:
        for r in rs:
            if r["status"] == "NOT_APPLICABLE":
                repairs.append({"group_id": r["group_id"], "generation": "NOT_APPLICABLE"})
                continue
            probe = None
            if s.get("no_formal"):
                def probe(name, _p=T.probe):
                    if name == "yosys-smtbmc":
                        return {"name": name, "version": None, "unavailable": "withheld for S18"}
                    return _p(name)
            factory = (lambda rt, w, e, _pr=probe: E.day14_executor(rt, w, e, probe=_pr)) if probe else None
            rr = SV.repair_group(case, r["group_id"], repo, ENGINEER, approved_by=ENGINEER, max_validations=1,
                                 executor_factory=factory, full_regression=True)
            repairs.append(rr)
    out["repair_s"] = round(time.monotonic() - t3, 3)
    out["repairs"] = repairs
    out["total_s"] = round(time.monotonic() - t0, 3)
    out["verdict"] = judge(s, out)
    return out


def judge(s: dict, o: dict) -> dict:
    e = s["expect"]
    checks = {}
    if "category" in e:
        cats = {t["category"] for t in o["triage"]}
        checks["category"] = e["category"] in cats if e["category"] != "INFRASTRUCTURE" else cats == {"INFRASTRUCTURE"}
    statuses = [d["status"] for d in o["diagnoses"]]
    if "diagnosis" in e:
        checks["diagnosis"] = any(st in e["diagnosis"] for st in statuses)
    if "top_kind" in e:
        checks["top_kind"] = any((d["top"] or {}).get("kind") == e["top_kind"] for d in o["diagnoses"])
    if "regression" in e:
        checks["regression"] = any(t["regression"] == e["regression"] for t in o["triage"])
    if "reproduced" in e:
        checks["reproduced"] = o["reproduced"] == e["reproduced"]
    rp = e.get("repair")
    vals = [c.get("validation") for r in o["repairs"] for c in (r.get("candidates") or [r])]
    gens = [r.get("generation") for r in o["repairs"]]
    states = [c.get("state") for r in o["repairs"] for c in (r.get("candidates") or [r])]
    if rp == "VALIDATED":
        checks["repair"] = "PATCH_VALIDATED_FOR_REVIEW" in vals
    elif rp == "NOT_VALIDATED":
        checks["repair"] = "PATCH_VALIDATED_FOR_REVIEW" not in vals
    elif rp in ("NO_RTL_REPAIR", "INSUFFICIENT_EVIDENCE_FOR_REPAIR"):
        checks["repair"] = rp in gens or ("NO_RTL_REPAIR" in gens or "INSUFFICIENT_EVIDENCE_FOR_REPAIR" in gens)
    elif rp == "NONE":
        checks["repair"] = "PATCH_VALIDATED_FOR_REVIEW" not in vals and not any(r.get("candidates") for r in o["repairs"])
    elif rp == "NONE_OR_INSUFFICIENT":
        checks["repair"] = "PATCH_VALIDATED_FOR_REVIEW" not in vals
    elif rp == "PATCH_REJECTED":
        checks["repair"] = "PATCH_REJECTED" in vals
    elif rp == "REJECTED_BY_STATIC_CHECK":
        checks["repair"] = "REJECTED_BY_STATIC_CHECK" in states
    if e.get("newly_failing"):
        checks["newly_failing"] = any(v == "newly_failing" for r in o["repairs"]
                                      for v in (r.get("comparison") or {}).values())
    return {"checks": checks, "met": all(checks.values()) if checks else None}


DESIGN_WITH_FAULT = ("S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S12", "S16", "S19")


def summarize(out: Path) -> dict:
    """Counts over the named scenarios (no rates with confidence claims: n is small)."""
    rows = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("S*.json"))}
    ok = {k: r for k, r in rows.items() if "error" not in r}
    loc = {k: r.get("localisation") for k, r in ok.items() if k in DESIGN_WITH_FAULT and r.get("localisation")}
    strong = ("CONFIRMED", "STRONGLY_SUPPORTED")
    unsupported = []
    for k, r in ok.items():
        lo = r.get("localisation") or {}
        main = max(r["diagnoses"], key=lambda d: len(d.get("hypotheses") or []), default=None) if r["diagnoses"] else None
        for d in r["diagnoses"]:
            top = d.get("top") or {}
            if d["status"] in strong and top.get("kind") in ("RTL_REGION", "HEADER_DEFINE") and k in DESIGN_WITH_FAULT \
                    and lo and not lo.get("top1") and d is main:
                unsupported.append(k)
    cands = [c for r in ok.values() for g in r["repairs"] for c in (g.get("candidates") or [])]
    vals = [c for c in cands if c.get("validation")]
    eng = [c for r in ok.values() for c in r["repairs"] if c.get("strategy") == "ENGINEER_DIFF"]
    met = sorted(k for k, r in rows.items() if (r.get("verdict") or {}).get("met"))
    full_missed = []
    for k, r in ok.items():
        case = Path(r["case"])
        for d in sorted((case / "candidates").glob("RP-*")) if (case / "candidates").is_dir() else []:
            vp = d / "validation.json"
            if vp.is_file():
                v = json.loads(vp.read_text(encoding="utf-8"))
                fr = (v.get("steps") or {}).get("full_regression_candidate") or {}
                if v["outcome"] == "PATCH_VALIDATED_FOR_REVIEW" and any(o != "pass" for o in (fr.get("tests") or {}).values()):
                    full_missed.append(f"{k}:{d.name}")
    return {
        "scenarios": len(rows), "errors": sorted(k for k in rows if k not in ok), "expectations_met": met,
        "expectations_not_met": sorted(k for k in rows if k not in met),
        "localisation": {"scored": sorted(loc), "top1": sorted(k for k, v in loc.items() if v["top1"]),
                         "top3": sorted(k for k, v in loc.items() if v["top3"]),
                         "decoy_top": sorted(k for k, v in loc.items() if v["top_is_decoy"])},
        "unsupported_strong_diagnoses": sorted(set(unsupported)),
        "triage": {k: sorted({t["category"] for t in r["triage"]}) for k, r in ok.items()},
        "diagnosis_status": {k: [d["status"] for d in r["diagnoses"]] for k, r in ok.items()},
        "repair": {"candidates_listed": len(cands), "validated": len(vals),
                   "validated_for_review": sum(1 for c in vals if c["validation"] == "PATCH_VALIDATED_FOR_REVIEW"),
                   "rejected": sum(1 for c in vals if c["validation"] == "PATCH_REJECTED"),
                   "incomplete_or_more_testing": sum(1 for c in vals if c["validation"] in (
                       "PATCH_VALIDATION_INCOMPLETE", "PATCH_REQUIRES_ADDITIONAL_TESTING", "PATCH_VALIDATION_INCONCLUSIVE")),
                   "engineer_diffs": {c["candidate"]: c.get("validation") or c.get("state") for c in eng},
                   "generation": {k: [g.get("generation") for g in r["repairs"] if g.get("generation")]
                                  for k, r in ok.items()},
                   "validated_but_full_regression_fails": full_missed},
        "times_s": {k: {"diagnose": r.get("diagnose_s"), "experiments": r.get("experiments_s"),
                        "repair": r.get("repair_s"), "total": r.get("total_s")} for k, r in ok.items()},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/tmp/d16eval")
    ap.add_argument("--out", default=str(ROOT / "docs/day16/raw"))
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--summarize-only", action="store_true")
    a = ap.parse_args(argv)
    work, out = Path(a.work), Path(a.out)
    if a.summarize_only:
        (out / "metrics.json").write_text(json.dumps(summarize(out), indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return 0
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    repo = work / "evalrepo"
    if not (repo / ".git").is_dir():
        repo = make_repo(work)
    bfile = work / "base_run.json"
    if bfile.exists():
        base_run = json.loads(bfile.read_text(encoding="utf-8"))
    else:
        base_run = campaign(repo, "base", None, work, "base-full")
        bfile.write_text(json.dumps(base_run, indent=1), encoding="utf-8")
    (out / "baseline.json").write_text(json.dumps(base_run, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    cfile = work / "fault_runs.json"
    cache = json.loads(cfile.read_text(encoding="utf-8")) if cfile.exists() else {}
    only = set(a.only.split(",")) if a.only else None
    for s in SCENARIOS:
        if only and s["id"] not in only:
            continue
        f = out / f"{s['id']}.json"
        if f.exists() and not a.force:
            continue
        print(f"{s['id']}: {s['title']}", flush=True)
        try:
            res = run_scenario(s, repo, work, base_run, cache)
        except Exception as exc:  # noqa: BLE001 - a crash is a result too
            import traceback
            res = {"id": s["id"], "title": s["title"], "error": f"{type(exc).__name__}: {exc}",
                   "trace": traceback.format_exc()[-3000:], "verdict": {"met": False, "checks": {"ran": False}}}
        cfile.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        f.write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
        print(f"  -> {res.get('verdict')}", flush=True)
    rows = [json.loads((out / f"{s['id']}.json").read_text(encoding="utf-8")) for s in SCENARIOS if (out / f"{s['id']}.json").exists()]
    (out / "summary.json").write_text(json.dumps({"scenarios": len(rows),
                                                  "met": sum(1 for r in rows if (r.get("verdict") or {}).get("met")),
                                                  "rows": [{"id": r["id"], "verdict": r.get("verdict"),
                                                            "error": r.get("error")} for r in rows],
                                                  "tools": {n: T.probe(n).get("version") for n in
                                                            ("verilator", "iverilog", "yosys", "z3", "cocotb-config")}},
                                                 indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (out / "metrics.json").write_text(json.dumps(summarize(out), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
