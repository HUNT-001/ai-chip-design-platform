"""Day 14: verification campaigns over real tools -- orchestration, normalization,
correlation, campaign assessment, graph and API.

Most tests replace each stage's tool command with a small Python script that
writes the files the real tool would (``fixture``), so they run without any EDA
tool and still go through the real runner, scheduler, records, VOE intake and
analysis.  ``test_real_tools_*`` run Verilator, Icarus, cocotb and yosys-smtbmc
for real and are skipped where those tools are missing.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
for p in (str(ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evidence_helpers import git  # noqa: E402

from ava_graph import api  # noqa: E402
from ava_graph.campaign import scheduler as S  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402
from ava_graph.vcampaign import assess as A  # noqa: E402
from ava_graph.vcampaign import correlate as C  # noqa: E402
from ava_graph.vcampaign import graphx as GX  # noqa: E402
from ava_graph.vcampaign import normalize as N  # noqa: E402
from ava_graph.vcampaign import orchestrate as O  # noqa: E402
from ava_graph.vcampaign import spec as SP  # noqa: E402
from ava_graph.vcampaign import stages as ST  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

FILES = ["phase3/rtl/alu.sv", "phase3/sim/tb_alu.sv", "phase3/formal/alu_fv.sv", "phase3/cocotb/cocotb_alu.py",
         "ava_graph/vcampaign/drivers/sim_drive.py", "ava_graph/vcampaign/drivers/cocotb_drive.py",
         "ava_graph/vcampaign/drivers/formal_drive.py"]
NEVER = {"VERIFIED"}  # no campaign-level state may claim this


def fake_probe(missing=()):
    def probe(name):
        if name in missing:
            return {"name": name, "version": None, "unavailable": "not on PATH"}
        if name in T.PRESENCE_ONLY:
            return {"name": name, "version": "present", "record": False}
        return {"name": name, "version": f"{name} 9.9-fixture", "version_args": ["--version"]}
    return probe


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    for f in FILES:
        (r / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, r / f)
    git(r, "init", "-q")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "fixture")
    return r


# These fixtures stand in for the tools with short Python commands; what they test is scheduling,
# normalisation and lineage, not isolation.  They run without the sandbox, explicitly, so they behave
# the same on every CI leg (Windows has no bubblewrap).  The sandbox has its own tests in
# tests/test_tool_sandbox.py (#265).
NO_SANDBOX = {"sandbox": "unsafe-no-sandbox"}


def load_spec(bug=0):
    return json.loads((ROOT / "phase3" / "campaigns" / ("alu_buggy.json" if bug else "alu_good.json")).read_text(encoding="utf-8"))


# ── fixture tool commands ────────────────────────────────────────────────────

def _py(code: str):
    return ["{python}", "-c", code]


def script(kind: str, behave: str) -> list:
    """A Python command standing in for one stage's tool: writes what the real tool writes."""
    if behave == "hang":
        return _py("import time; time.sleep(60)")
    if kind in ("verilator_build", "icarus_build", "cocotb_build"):
        out = {"verilator_build": "obj/Vtb", "icarus_build": "tb.vvp", "cocotb_build": "sim_build/alu"}[kind]
        if behave == "fail":
            return _py("import sys; print('syntax error', file=sys.stderr); sys.exit(1)")
        return _py(f"import os; os.makedirs(os.path.dirname('{out}') or '.', exist_ok=True); "
                   f"open('{out}','w').write('binary {kind}')")
    if kind in ("verilator_run", "icarus_run"):
        line = {"pass": "SIM_RESULT PASS n=20000 fails=0",
                "fail": "MISMATCH op=0 a=deadbeef b=00000001 y=deadbef1 g=deadbef0\\nSIM_RESULT FAIL n=20000 fails=1",
                "exit0_fail_line": "SIM_RESULT FAIL n=20000 fails=1",
                "zero_vectors": "SIM_RESULT PASS n=0 fails=0",
                "no_line": "garbage"}[behave]
        code = 0 if behave in ("pass", "exit0_fail_line", "zero_vectors") else (1 if behave == "fail" else 3)
        return _py(f"import sys; open('sim.log','w').write('{line}\\n'); sys.exit({code})")
    if kind == "cocotb_test":
        if behave == "exit0_no_output":
            return _py("print('ran')")
        fail = behave == "fail"
        xml = ('<testsuites><testsuite name="all"><testcase name="random_vectors" classname="cocotb_alu"/>'
               '<testcase name="corner_vectors" classname="cocotb_alu">' + ('<failure/>' if fail else '')
               + '</testcase></testsuite></testsuites>')
        log = "MISMATCH corner_vectors op=0 a=deadbeef b=00000000 got=deadbef0 want=deadbeef" if fail else ""
        return _py(f"import sys; open('results.xml','w').write('{xml}'); print('{log}'); sys.exit({1 if fail else 0})")
    if kind == "formal":
        st = {"proven": "PROVEN", "bmc_pass": "PASS", "cex": "FAIL", "unproven": "UNPROVEN"}[behave]
        code = {"PROVEN": 0, "PASS": 0, "FAIL": 1, "UNPROVEN": 3}[st]
        vcd = ("$scope module alu_fv $end\\n$var wire 32 n0 a $end\\n$var wire 32 n1 b $end\\n"
               "$var wire 3 n2 op $end\\n$upscope $end\\n#0\\nb11011110101011011011111011101111 n0\\n"
               "b0 n1\\nb0 n2\\n")
        cex = f"open('cex.vcd','w').write('{vcd}'); " if st == "FAIL" else ""
        bmc = "Assert failed in alu_fv: alu_fv.sv:35\\nStatus: FAILED" if st == "FAIL" else "Status: PASSED"
        return _py(f"import json, sys; open('yosys.log','w').write(''); open('bmc.log','w').write('{bmc}'); {cex}"
                   f"json.dump({{'status': '{st}', 'mode': 'prove', 'depth': 2, 'solver': 'z3'}}, "
                   f"open('formal_result.json','w')); sys.exit({code})")
    raise AssertionError(kind)


@pytest.fixture
def fixture(monkeypatch):
    """Install per-stage behaviours: ``fixture({"cc-test": "fail"})``; unnamed stages pass."""
    real = ST.command_for

    def install(behaviours=None):
        beh = dict(behaviours or {})

        def fake(stage):
            c = dict(real(stage))
            default = "proven" if stage["kind"] == "formal" else "pass"
            c["command"] = script(stage["kind"], beh.get(stage["id"], default))
            c.pop("optional_outputs", None)
            c["optional_outputs"] = ["cex.vcd", "bmc.log"] if stage["kind"] == "formal" else []
            return c
        monkeypatch.setattr(ST, "command_for", fake)
    return install


def campaign(tmp_path, repo, spec, behaviours=None, fixture=None, probe=None, approve=True, **kw):
    if fixture is not None:
        fixture(behaviours)
    root = tmp_path / "campaigns"
    root.mkdir(exist_ok=True)
    cdir = O.create(root, spec, probe=probe or fake_probe())
    if approve:
        O.approve(cdir, "Pavan (test)")
    return cdir


def run(tmp_path, repo, spec, behaviours=None, fixture=None, probe=None, **kw):
    cdir = campaign(tmp_path, repo, spec, behaviours, fixture, probe)
    a = O.run(cdir, repo, probe=probe or fake_probe(), isolation=NO_SANDBOX, history_root=cdir.parent, **kw)
    assert a["assessment"]["overall"] not in NEVER
    assert a["assessment"]["claims"]["design_correctness"] == "NOT_CLAIMED"
    return cdir, a


def cls(a, stage):
    return sorted(r["classification"] for r in a["results"] if r["stage"] == stage)


# ── spec and plan ────────────────────────────────────────────────────────────

def test_spec_validation_rejects_bad_campaigns():
    good = load_spec()
    assert SP.validate(good) == []
    bad = json.loads(json.dumps(good))
    bad["stages"][0]["requires"] = ["vl-sim"]       # vl-build <-> vl-sim
    assert any("cycle" in e for e in SP.validate(bad))
    bad = json.loads(json.dumps(good))
    bad["stages"][0]["args"]["sources"] = ["../etc/passwd"]
    assert any("safe" in e for e in SP.validate(bad))
    bad = json.loads(json.dumps(good))
    bad["stages"][1].pop("seed")
    assert any("seed" in e for e in SP.validate(bad))
    bad = json.loads(json.dumps(good))
    bad["stages"].append(dict(bad["stages"][0]))
    assert any("unique" in e for e in SP.validate(bad))
    bad = json.loads(json.dumps(good))
    bad["objectives"].append({"id": "orphan.objective", "claim": "x"})
    assert any("no stage addresses" in e for e in SP.validate(bad))
    with pytest.raises(SP.SpecError):
        O.create(Path("/nonexistent"), bad, probe=fake_probe())


def test_plan_is_a_dag_in_the_scheduler_format_and_nothing_runs(tmp_path, repo):
    cdir = campaign(tmp_path, repo, load_spec(), approve=False)
    plan = S.load(cdir)
    assert plan["state"] == "PLANNED" and plan["executed"] is False
    assert plan["vcampaign"]["waves"][0] == ["cc-build", "fv-prove", "iv-build", "vl-build"]
    assert {d["test"]: d["requires"] for d in plan["dependencies"]} == {
        "vl-sim": ["vl-build"], "iv-sim": ["iv-build"], "cc-test": ["cc-build"]}
    assert O.vstate(cdir) == "PLANNED" and not (cdir / "work").exists()
    with pytest.raises(O.CampaignError):
        O.run(cdir, repo, probe=fake_probe(), isolation=NO_SANDBOX)   # not approved


# ── failure injection (DAY_14_FAILURE_INJECTION_REPORT.md, scenarios 1-15) ───

def test_s01_all_pass_meets_objectives_and_traces(tmp_path, repo, fixture):
    cdir, a = run(tmp_path, repo, load_spec(), fixture=fixture)
    assert a["vstate"] == "COMPLETED" and a["assessment"]["overall"] == "OBJECTIVES_MET"
    assert a["assessment"]["dimensions"]["provenance_integrity"] == "INTACT"
    assert a["assessment"]["dimensions"]["cross_tool_consistency"] == "CONSISTENT"
    assert all(v["overall"] == "SUPPORTED" for v in a["voe"].values())   # never VERIFIED without repro + check
    assert {c["type"] for c in a["correlations"]} == {"AGREES"}
    assert all("same RTL bytes and parameters" in c["shared"] for c in a["correlations"])
    g = GraphStore()
    O.ingest(g, cdir, repo)
    sup = GX.assessment_support(g, cdir.name)
    assert sup["overall"] == "OBJECTIVES_MET" and sup["traceable"] and len(sup["results"]) == 5
    assert all(r["revision"] == [git(repo, "rev-parse", "HEAD")] for r in sup["results"])
    deps = {r["execution"] for r in sup["results"] if r["depends_on"]}
    assert len(deps) == 3   # vl-sim, iv-sim, cc-test each point at the build they ran


def test_s02_one_test_fails_violates_and_records_the_disagreement(tmp_path, repo, fixture):
    _, a = run(tmp_path, repo, load_spec(), {"cc-test": "fail"}, fixture=fixture)
    assert a["vstate"] == "COMPLETED" and a["assessment"]["overall"] == "VIOLATED"
    assert cls(a, "cc-test") == ["FAIL", "PASS"]
    types = {c["type"] for c in a["conflicts"]}
    assert "TESTBENCH_DISAGREEMENT" in types and "FORMAL_PASS_SIM_FAIL" in types
    assert a["assessment"]["claims"]["objectives"]["alu.equivalence.simulated"] == "VIOLATED"


def test_s03_timeout_is_kept_apart_from_failure(tmp_path, repo, fixture):
    spec = load_spec()
    next(s for s in spec["stages"] if s["id"] == "fv-prove")["timeout_s"] = 2
    _, a = run(tmp_path, repo, spec, {"fv-prove": "hang"}, fixture=fixture)
    assert cls(a, "fv-prove") == ["TIMEOUT"]
    assert a["vstate"] == "TIMED_OUT" and a["assessment"]["overall"] == "INCOMPLETE"
    assert a["assessment"]["claims"]["objectives"]["alu.equivalence.exhaustive"] == "UNADDRESSED"


def test_s04_unavailable_tool_is_not_run_and_never_a_pass(tmp_path, repo, fixture):
    probe = fake_probe(missing=("yosys",))
    _, a = run(tmp_path, repo, load_spec(), fixture=fixture, probe=probe)
    assert cls(a, "fv-prove") == ["NOT_RUN"]
    assert "tool unavailable: yosys" in next(r["reason"] for r in a["results"] if r["stage"] == "fv-prove")
    assert a["vstate"] == "PARTIALLY_COMPLETED" and a["assessment"]["overall"] == "INCOMPLETE"
    assert S.load(Path(a["campaign_id"]) if False else next(Path(tmp_path / "campaigns").glob("CP-*")))[
        "vcampaign"]["unavailable_tools"] == ["yosys"]


def test_s05_cancelled_campaign_keeps_what_ran(tmp_path, repo, fixture):
    spec = load_spec()
    spec["limits"]["workers"] = 1
    _, a = run(tmp_path, repo, spec, fixture=fixture, cancel_after=1)
    assert a["vstate"] == "CANCELLED"
    got = [r["classification"] for r in a["results"]]
    assert got.count("CANCELLED") >= 5 and "PASS" in got
    assert a["assessment"]["overall"] == "INCOMPLETE"


def _clear_readonly(func, path, _exc):
    """git marks its object files read-only, and Windows will not delete a read-only file."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def test_s06_missing_provenance_blocks_objectives_met(tmp_path, repo, fixture):
    shutil.rmtree(repo / ".git", onerror=_clear_readonly)   # no commit can be observed
    _, a = run(tmp_path, repo, load_spec(), fixture=fixture)
    assert a["assessment"]["dimensions"]["provenance_integrity"] == "PARTIAL"
    assert a["assessment"]["overall"] != "OBJECTIVES_MET"


def test_s06b_dirty_tree_blocks_objectives_met(tmp_path, repo, fixture):
    alu = repo / "phase3" / "rtl" / "alu.sv"
    alu.write_text(alu.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    _, a = run(tmp_path, repo, load_spec(), fixture=fixture)
    assert all(t["overall"] == "SUPPORTED" for t in a["voe"].values())
    assert a["assessment"]["dimensions"]["provenance_integrity"] == "PARTIAL"
    assert a["assessment"]["overall"] == "INCOMPLETE" and "not fully identified" in a["assessment"]["rule"]


def test_s07_changed_artifact_is_caught_on_reanalysis(tmp_path, repo, fixture):
    cdir, a = run(tmp_path, repo, load_spec(), fixture=fixture)
    assert a["assessment"]["overall"] == "OBJECTIVES_MET"
    eid = next(r["execution_id"] for r in a["results"] if r["stage"] == "vl-sim")
    (O.run_root(cdir) / eid / "sim.log").write_text("SIM_RESULT PASS n=1 fails=0\n", encoding="utf-8")
    b = O.analyze(cdir, repo)
    assert b["voe"][eid]["integrity"] == "BROKEN" and b["assessment"]["overall"] == "INVALID"
    assert cls(b, "vl-sim") == ["INCOMPLETE"] and b["vstate"] == "INVALID"


def test_s08_sim_pass_beside_formal_counterexample_is_a_conflict_not_a_pass(tmp_path, repo, fixture):
    _, a = run(tmp_path, repo, load_spec(), {"fv-prove": "cex"}, fixture=fixture)
    c = next(c for c in a["conflicts"] if c["type"] == "SIM_PASS_FORMAL_CEX")
    assert len(c["pass"]) == 4 and len(c["fail"]) == 1 and c["resolved"] is False
    assert a["assessment"]["overall"] == "VIOLATED"
    # the simulations all passed, but the same check has a counterexample: their objective is not MET
    assert a["assessment"]["claims"]["objectives"] == {"alu.equivalence.simulated": "UNRESOLVED",
                                                       "alu.equivalence.exhaustive": "VIOLATED"}
    fv = next(r for r in a["results"] if r["stage"] == "fv-prove")
    assert fv["tool_specific"]["counterexample"]["a"] == "deadbeef"


def test_s09_bounded_check_does_not_meet_an_exhaustive_objective(tmp_path, repo, fixture):
    _, a = run(tmp_path, repo, load_spec(), {"fv-prove": "bmc_pass"}, fixture=fixture)
    assert a["vstate"] == "COMPLETED"
    assert a["assessment"]["claims"]["objectives"]["alu.equivalence.exhaustive"] == "INSUFFICIENT_STRENGTH"
    assert a["assessment"]["overall"] == "INCOMPLETE"
    _, b = run(tmp_path, repo, load_spec(), {"fv-prove": "unproven"}, fixture=fixture)
    assert cls(b, "fv-prove") == ["UNPROVEN"] and b["assessment"]["overall"] == "INCOMPLETE"


def test_s10_same_check_on_two_design_revisions_is_a_regression_candidate(tmp_path, repo, fixture):
    run(tmp_path, repo, load_spec(0), fixture=fixture)
    _, b = run(tmp_path, repo, load_spec(1), {"fv-prove": "cex"}, fixture=fixture)
    reg = [c for c in b["correlations"] if c["type"] == "REGRESSION_CANDIDATE"]
    assert reg and all(c["strength"] == "inferred" and c["confirmed"] is False for c in reg)
    assert "design (RTL bytes or parameters)" in reg[0]["differs"]


def test_s11_one_failing_input_in_two_tools_is_correlated_as_inferred(tmp_path, repo, fixture):
    _, a = run(tmp_path, repo, load_spec(1), {"cc-test": "fail", "fv-prove": "cex"}, fixture=fixture)
    sh = next(c for c in a["correlations"] if c["type"] == "SHARED_FAILURE_INPUT")
    assert sh["kinds"] == ["cocotb_test", "formal"] and sh["strength"] == "inferred"
    assert "does not show that one defect causes both" in sh["limits"]


def test_s12_concurrency_conflicts_are_refused(tmp_path, repo, fixture):
    cdir = campaign(tmp_path, repo, load_spec(), fixture=fixture)
    gate = threading.Event()

    def wrap(r):
        def slow(task):
            gate.wait(10)
            return r(task)
        slow.kind, slow.external = r.kind, r.external
        return slow
    t = threading.Thread(target=lambda: O.run(cdir, repo, probe=fake_probe(), isolation=NO_SANDBOX, runner_wrap=wrap))
    t.start()
    import time
    for _ in range(100):
        if (cdir / "run.lock").exists():
            break
        time.sleep(0.05)
    with pytest.raises(S.CampaignError):     # a second run of the same campaign
        S.run(cdir, ST.make_runner(load_spec(), repo, O.run_root(cdir), cdir, probe=fake_probe(),
                                  isolation=NO_SANDBOX))
    gate.set()
    t.join(30)
    # a work directory that already exists is never reused
    r = ST.make_runner(load_spec(), repo, tmp_path / "w", cdir, probe=fake_probe(), isolation=NO_SANDBOX)
    (tmp_path / "w" / "X-vl-build-r1-a0").mkdir(parents=True)
    with pytest.raises(ST.StageError):
        r({"test": "vl-build", "execution_id": "X-vl-build-r1-a0", "campaign_id": "X"})


def test_s13_failed_dependency_blocks_downstream_and_is_not_a_design_failure(tmp_path, repo, fixture):
    _, a = run(tmp_path, repo, load_spec(), {"vl-build": "fail"}, fixture=fixture)
    assert cls(a, "vl-build") == ["FAIL"] and cls(a, "vl-sim") == ["NOT_RUN"]
    note = next(n for n in a["assessment"]["notes"] if n["type"] == "NO_VERIFICATION_REACHED")
    assert note["builds"] == ["vl-build"]
    assert a["assessment"]["claims"]["objectives"]["alu.equivalence.simulated"] == "PARTIAL"
    assert a["vstate"] == "PARTIALLY_COMPLETED"


def test_s14_exit_zero_with_missing_or_contrary_output_is_invalid(tmp_path, repo, fixture):
    _, a = run(tmp_path, repo, load_spec(), {"cc-test": "exit0_no_output", "vl-sim": "exit0_fail_line"},
               fixture=fixture)
    assert cls(a, "cc-test") == ["INVALID"] and cls(a, "vl-sim") == ["INVALID"]
    assert sum(c["type"] == "EVIDENCE_DISAGREES" for c in a["conflicts"]) == 2
    assert a["assessment"]["overall"] == "CONFLICTED"


def test_s15_interrupted_campaign_resumes_and_reuses_verdicts(tmp_path, repo, fixture):
    cdir = campaign(tmp_path, repo, load_spec(), fixture=fixture)
    calls = {"n": 0}

    def crash_after_two(r):
        def run_(task):
            calls["n"] += 1
            if calls["n"] > 2:
                raise RuntimeError("host lost")
            return r(task)
        run_.kind, run_.external = r.kind, r.external
        return run_
    spec = load_spec()
    a = O.run(cdir, repo, probe=fake_probe(), isolation=NO_SANDBOX, runner_wrap=crash_after_two, workers=1)
    assert a["assessment"]["overall"] != "OBJECTIVES_MET"
    assert S.state(cdir) == "FAILED"
    O.approve(cdir, "Pavan (resume)")
    b = O.run(cdir, repo, probe=fake_probe(), isolation=NO_SANDBOX, workers=1)
    reused = json.loads((cdir / "results.json").read_text(encoding="utf-8"))["reused_records"]
    assert len(reused) == 2 and b["assessment"]["overall"] == "OBJECTIVES_MET" and b["vstate"] == "COMPLETED"
    assert len(spec["stages"]) == len({r["stage"] for r in b["results"]})


# ── pieces ───────────────────────────────────────────────────────────────────

def test_tampered_analysis_and_spec_are_refused(tmp_path, repo, fixture):
    cdir, _ = run(tmp_path, repo, load_spec(), fixture=fixture)
    text = (cdir / "analysis.json").read_text(encoding="utf-8")
    (cdir / "analysis.json").write_text(text.replace("OBJECTIVES_MET", "X"), encoding="utf-8")
    with pytest.raises(O.CampaignError):
        O.load_analysis(cdir)
    (cdir / "vspec.json").write_text("{}", encoding="utf-8")
    with pytest.raises(O.CampaignError):
        O.load_spec(cdir)


def test_vcd_values_and_campaign_states():
    vcd = "$scope module t $end\n$var wire 32 ! a $end\n$var wire 1 # op $end\n$upscope $end\nb101 !\n1#\n"
    assert N.vcd_values(vcd) == {"a": "00000005", "op": "00000001"}
    SP.check_transition("ANALYZING", "COMPLETED")
    with pytest.raises(SP.SpecError):
        SP.check_transition("PLANNED", "COMPLETED")


def test_api_plans_reports_and_never_runs(tmp_path, repo, fixture):
    cdir, a = run(tmp_path, repo, load_spec(1), {"fv-prove": "cex"}, fixture=fixture)
    g = GraphStore()
    O.ingest(g, cdir, repo)
    svc = api.GraphService(g, {api.hash_token("r"): "reader", api.hash_token("a"): "admin"},
                           rate_per_minute=10**6, campaign_root=cdir.parent)
    st = svc.handle("r", {"op": "vcampaign_status", "args": {"campaign_id": cdir.name}})
    assert st["ok"] and st["result"]["vstate"] == "COMPLETED"
    assert {s["state"] for s in st["result"]["stages"]} == {"COMPLETED"}
    res = svc.handle("r", {"op": "vcampaign_results", "args": {"campaign_id": cdir.name}})
    assert res["ok"] and res["result"]["assessment"]["overall"] == "VIOLATED"
    q = svc.handle("r", {"op": "vcampaign_query", "args": {"question": "disagreements", "campaign_id": cdir.name}})
    assert q["ok"] and q["result"]["answer"][0]["type"] == "SIM_PASS_FORMAL_CEX"
    bad = load_spec()
    bad["stages"][0]["kind"] = "rm_rf"
    r = svc.handle("a", {"op": "vcampaign_plan", "args": {"spec": bad}})
    assert not r["ok"] and r["error"]["message"].startswith("INVALID")
    ok = svc.handle("a", {"op": "vcampaign_plan", "args": {"spec": load_spec()}})
    assert ok["ok"] and ok["result"]["vstate"] == "PLANNED" and ok["result"]["executed"] is False
    assert not svc.handle("r", {"op": "vcampaign_plan", "args": {"spec": load_spec()}})["ok"]  # role
    assert not any("run" in k and k.startswith("vcampaign") for k in api.OPS)


def test_correlation_rules_on_handmade_results():
    def r(rid, kind, c, stage, ver="1"):
        return {"result_id": rid, "kind": kind, "role": "formal" if kind == "formal" else "simulation",
                "classification": c, "check": "k", "design_digest": "d", "stage": stage, "item": "i",
                "tools": [{"name": kind, "version": ver}], "config_sha256": "c", "exit_status": 0 if c == "PASS" else 1,
                "execution_id": rid, "revision": {}, "failure_signatures": [], "reason": "", "strength": "sampled"}
    rs = [r("a", "verilator_run", "PASS", "s1", "1"), r("b", "verilator_run", "FAIL", "s2", "2")]
    assert [c["type"] for c in C.conflicts(rs, {})] == ["TOOL_VERSION_DISAGREEMENT"]
    rs = [r("a", "verilator_run", "PASS", "s1"), r("b", "verilator_run", "FAIL", "s1")]
    assert [c["type"] for c in C.conflicts(rs, {})] == ["NONDETERMINISTIC"]
    assert C.conflicts([r("a", "formal", "PASS", "f")], {}) == []


# ── real tools ───────────────────────────────────────────────────────────────

REAL = all(T.available(t) for t in ("verilator", "iverilog", "yosys", "z3", "cocotb-config")) and \
    T.probe("yosys-smtbmc").get("version") is not None


@pytest.mark.skipif(not REAL, reason="needs verilator, iverilog, yosys, yosys-smtbmc, z3 and cocotb on PATH")
def test_real_tools_clean_and_buggy_alu(tmp_path, repo):
    root = tmp_path / "real"
    out = {}
    for bug in (0, 1):
        cdir = O.create(root, load_spec(bug))
        O.approve(cdir, "Pavan (test)")
        out[bug] = O.run(cdir, repo, history_root=root)
    good, bad = out[0], out[1]
    assert good["vstate"] == "COMPLETED" and good["assessment"]["overall"] == "OBJECTIVES_MET"
    assert bad["vstate"] == "COMPLETED" and bad["assessment"]["overall"] == "VIOLATED"
    assert cls(bad, "vl-sim") == ["PASS"] and cls(bad, "fv-prove") == ["FAIL"]
    assert {"SIM_PASS_FORMAL_CEX", "TESTBENCH_DISAGREEMENT"} <= {c["type"] for c in bad["conflicts"]}
    assert any(c["type"] == "SHARED_FAILURE_INPUT" for c in bad["correlations"])
    assert any(c["type"] == "REGRESSION_CANDIDATE" for c in bad["correlations"])


def test_by_default_every_stage_runs_in_the_sandbox_or_not_at_all(tmp_path, repo, fixture):
    """The campaign default (no isolation given) requires the sandbox (#265).  With a usable bwrap every
    record says it ran under bwrap and the campaign still meets its objectives; without one no stage runs
    and none is a PASS.  The Linux CI legs set AVA_REQUIRE_BWRAP, so they cannot take the second branch."""
    import os
    from ava_evidence import sandbox as SBX
    cdir = campaign(tmp_path, repo, load_spec(), fixture=fixture)
    a = O.run(cdir, repo, probe=fake_probe(), history_root=cdir.parent)
    recs = O.load_records(cdir)
    assert recs
    if SBX.probe()["usable"]:
        assert all(r["execution"]["isolation"]["sandbox"] == "bwrap" for r in recs.values()), \
            {k: r["execution"].get("isolation") for k, r in recs.items()}
        assert a["assessment"]["overall"] == "OBJECTIVES_MET", a["assessment"]
    else:
        assert not os.environ.get("AVA_REQUIRE_BWRAP"), SBX.probe()
        assert all(r["execution"]["exit_status"] is None and r["execution"]["error"].startswith("tool unavailable")
                   for r in recs.values())
        assert "PASS" not in {r["classification"] for r in a["results"]}


def test_a_testbench_that_checked_zero_vectors_is_not_a_pass(tmp_path, repo, fixture):
    """`SIM_RESULT PASS n=0 fails=0` is a testbench reporting that it compared nothing.  It
    ran and exited 0, so exit status and output agree; that agreement is about nothing.
    A verdict needs at least one check, so this is INCOMPLETE, never PASS (nor FAIL:
    nothing was found wrong either)."""
    _, a = run(tmp_path, repo, load_spec(), {"vl-sim": "zero_vectors", "iv-sim": "zero_vectors"},
               fixture=fixture)
    for stage in ("vl-sim", "iv-sim"):
        assert cls(a, stage) == ["INCOMPLETE"], (stage, cls(a, stage))
    r = next(r for r in a["results"] if r["stage"] == "vl-sim")
    assert "0" in r["reason"] and "vector" in r["reason"], r["reason"]
    # the control: the same stages with vectors are still PASS
    (tmp_path / "ok").mkdir()
    _, ok = run(tmp_path / "ok", repo, load_spec(), fixture=fixture)
    assert cls(ok, "vl-sim") == ["PASS"] and cls(ok, "iv-sim") == ["PASS"]
