"""Day 7: holdout validation, the debugging workflow, isolated patches and patch validation.

The fixture is the synthetic ``tinysoc`` design in ava_graph/intel/holdout.py,
run by a Python reference simulator.  No HDL simulator runs in these tests."""
import json
import shutil
from pathlib import Path

import pytest

from ava_graph import api, forge
from ava_graph.intel import debug as D
from ava_graph.intel import holdout as HO
from ava_graph.intel import investigate as I
from ava_graph.intel import patch as P
from ava_graph.intel import patch_validation as PV
from ava_graph.intel import validation as V

ENG = "engineer:test"


@pytest.fixture(scope="module")
def world():
    w = HO.build(201, classes=["regression", "tool_change", "missing_provenance"])
    yield w
    HO.cleanup(w)


def _fid(w, cls):
    f = next(x for x in w["truth"]["failures"] if x["class"] == cls)
    return f, w["graph"].find("Failure", execution=f["execution"], index=0)


@pytest.fixture(scope="module")
def report(world):
    return D.debug_failure(world["graph"], _fid(world, "regression")[1])


@pytest.fixture
def proposal(world, report, tmp_path):
    res = P.propose(world["graph"], report, world["repo"], tmp_path / "patches")
    assert res["proposed"], res
    return Path(res["dir"])


# ---- validation framework ----------------------------------------------------------------------

def test_engine_does_not_import_the_fixture_or_the_scorer():
    assert V.engine_imports() == []


def test_saved_graph_carries_no_ground_truth(world, tmp_path):
    p = tmp_path / "g.json"
    world["graph"].save(p)
    assert V.leakage(p, world["truth"]) == []
    planted = tmp_path / "leak.json"
    planted.write_text(p.read_text(encoding="utf-8") + '\n"' + world["truth"]["note"] + '"', encoding="utf-8")
    assert V.leakage(planted, world["truth"]) != []


def test_score_counts_each_cell():
    truth = {"rows": [{"base": "a", "new": "b", "test": "t1", "regression": True, "class": "regression"},
                      {"base": "a", "new": "b", "test": "t2", "regression": False, "class": "regression"}],
             "failures": [{"execution": "x1", "test": "t1", "class": "regression", "expected": "commit",
                           "commit": "abcdef0123456789"},
                          {"execution": "x2", "test": "t2", "class": "contradictory", "expected": "abstain",
                           "commit": None}]}
    pred = {"compare": [{"base": "a", "new": "b", "tests": [
                {"test": "t1", "status": "new_failure", "regression": True, "cause": None},
                {"test": "t2", "status": "new_failure", "regression": True, "cause": None}]}],
            "investigate": [{"execution": "x1", "tier": "confirmed", "kind": "commit", "commit": "abcdef012345",
                             "hypotheses": []},
                            {"execution": "x2", "tier": "insufficient", "kind": None, "commit": None,
                             "hypotheses": []}]}
    s = V.score(truth, pred)
    assert s["regression_detection"] == {"tp": 1, "fp": 1}
    assert s["root_cause"] == {"tp": 1, "tn": 1}
    assert s["confirmed"] == {"correct": 1}


def test_separated_failure_episodes():
    env = {"config": "c", "seed": "1", "tools": {}, "inputs": []}

    def run(eid, outcome):
        return dict(env, execution=eid, outcome=outcome, trust="VERIFIED" if outcome == "pass" else "FAILED",
                    dirty=False)
    runs = [run("old", "fail"), run("ok", "pass"), run("cur", "fail")]
    assert I._separated(runs, "old", runs[2]) is True
    assert I._separated(runs[:1] + runs[2:], "old", runs[2]) is False
    weak = [run("old", "fail"), dict(run("ok", "pass"), dirty=True), run("cur", "fail")]
    assert I._separated(weak, "old", weak[2]) is False


# ---- debugging workflow ------------------------------------------------------------------------

def test_debug_report_has_every_step_and_an_audit_trail(world, report):
    f, _ = _fid(world, "regression")
    assert report["schema"] == "ava-debug-report/1.0"
    for k in ("1_execution_and_evidence", "2_provenance", "3_rtl_modules", "4_revision_changes", "5_history",
              "6_hypotheses", "7_evidence", "8_diagnostic_tests"):
        assert k in report["steps"], k
    assert report["steps"]["8_diagnostic_tests"]["executed"] is False
    assert [e["step"] for e in report["audit_trail"]] == list(range(1, 9))
    con = report["conclusion"]
    assert con["kind"] == "commit" and f["commit"].startswith(con["commit"])
    assert "# Investigation" in D.render_markdown(report)


def test_missing_provenance_is_never_decisive(world):
    _, fid = _fid(world, "missing_provenance")
    rep = D.debug_failure(world["graph"], fid)
    assert rep["conclusion"]["tier"] == "insufficient_evidence"
    assert rep["steps"]["2_provenance"]["dirty"] is True


def test_unreproduced_cause_is_not_confirmed(world, report):
    # one failing run is not an independent check, whatever the history says
    assert world["graph"].nodes and report["conclusion"]["tier"] in ("confirmed", "strongly_supported")
    if report["conclusion"]["tier"] == "confirmed":
        assert "reproduc" in report["conclusion"]["tier_rationale"]


# ---- patches -----------------------------------------------------------------------------------

def test_proposal_record_and_isolation(world, proposal, tmp_path):
    rec = P.load(proposal)
    for k in ("patch_id", "source_revision", "failure_ids", "root_cause_hypothesis", "modified_files",
              "before_after", "expected_behavior", "validation_plan", "possible_side_effects", "affected", "tests"):
        assert k in rec, k
    assert rec["state"] == "PROPOSED" and rec["pushed"] is False and rec["merged"] is False
    before = P.refs_snapshot(world["repo"])
    ok, detail = P.isolate(world["repo"], rec["source_revision"], proposal / "patch.diff", tmp_path / "wt",
                           "ava-patch/test")
    assert ok, detail
    P.remove_worktree(world["repo"], tmp_path / "wt", "ava-patch/test")
    assert P.refs_snapshot(world["repo"]) == before
    assert P.verify_log(proposal / "audit.jsonl")["ok"]


def test_state_machine_needs_a_named_engineer(proposal):
    with pytest.raises(P.PatchError):
        P.transition(proposal, "system", "approve_validation")
    with pytest.raises(P.PatchError):
        P.transition(proposal, ENG, "accept")
    with pytest.raises(P.PatchError):
        P.transition(proposal, ENG, "validate")
    assert P.transition(proposal, ENG, "approve_validation") == "APPROVED_FOR_VALIDATION"


def test_unsafe_diffs_are_flagged(world, report):
    rev = P.git(world["repo"], "rev-parse", report["commit"]).stdout.strip()
    for diff in ("diff --git a/../x b/../x\n--- a/../x\n+++ b/../x\n@@ -1 +1 @@\n-a\n+b\n",
                 "diff --git a/.git/config b/.git/config\n--- a/.git/config\n+++ b/.git/config\n@@ -1 +1 @@\n-a\n+b\n",
                 "diff --git a/rtl/new.sv b/rtl/new.sv\nnew file mode 100644\n--- /dev/null\n+++ b/rtl/new.sv\n"
                 "@@ -0,0 +1 @@\n+x\n",
                 "diff --git a/validation/ibex/run_ibex.sh b/validation/ibex/run_ibex.sh\n"
                 "--- a/validation/ibex/run_ibex.sh\n+++ b/validation/ibex/run_ibex.sh\n@@ -1 +1 @@\n-a\n+b\n",
                 "diff --git a/sim.py b/sim.py\n--- a/sim.py\n+++ b/sim.py\n@@ -1 +1 @@\n-a\n+b\n"):
        assert P.check_diff(diff, world["repo"], rev), diff


def test_validation_of_a_good_patch(world, proposal, tmp_path):
    with pytest.raises(P.PatchError):  # approval checkpoint
        PV.validate(proposal, world["repo"], world["graph"], HO.make_runner(tmp_path / "r0"), HO.ingest)
    P.transition(proposal, ENG, "approve_validation")
    before = P.refs_snapshot(world["repo"])
    v = PV.validate(proposal, world["repo"], world["graph"], HO.make_runner(tmp_path / "r1"), HO.ingest,
                    elaborate=HO.elaborate)
    assert v["status"] == "VALIDATED_IN_AVAILABLE_ENVIRONMENT", v["steps"]
    rows = {r["test"]: r for r in v["steps"]["6_comparison"]}
    tgt = P.load(proposal)["tests"]["targeted"]
    assert all(rows[t]["control"]["outcome"] == "fail" and rows[t]["patched"]["outcome"] == "pass" for t in tgt)
    assert v["steps"]["7_new_failures"] == []
    assert P.refs_snapshot(world["repo"]) == before
    assert "ava-validate" not in P.git(world["repo"], "branch", "--list").stdout
    assert P.transition(proposal, ENG, "accept") == "ACCEPTED"
    assert P.verify_log(proposal / "audit.jsonl")["entries"] == 4


def test_tampered_and_stale_patches_are_rejected(world, report, proposal, tmp_path):
    P.transition(proposal, ENG, "approve_validation")
    with (proposal / "patch.diff").open("a", encoding="utf-8") as fh:
        fh.write("\n")
    v = PV.validate(proposal, world["repo"], world["graph"], HO.make_runner(tmp_path / "r"), HO.ingest)
    assert v["status"] == "PATCH_REJECTED" and "digest" in v["steps"]["tamper_or_log_check"]
    stale = ("diff --git a/rtl/decode.sv b/rtl/decode.sv\n--- a/rtl/decode.sv\n+++ b/rtl/decode.sv\n"
             "@@ -1,3 +1,3 @@\n module decode(input [31:0] a, input [31:0] b, output [31:0] y);\n"
             "-  assign y = b;\n+  assign y = a;\n endmodule\n")
    res = P.propose_from_diff(world["graph"], report, world["repo"], tmp_path / "s", stale, origin="test",
                              explanation="stale", actor=ENG)
    P.transition(Path(res["dir"]), ENG, "approve_validation")
    v = PV.validate(Path(res["dir"]), world["repo"], world["graph"], HO.make_runner(tmp_path / "r2"), HO.ingest,
                    elaborate=HO.elaborate)
    assert v["status"] == "PATCH_REJECTED" and v["steps"]["1_applicability"]["applies"] is False


def test_log_tampering_is_detected(proposal):
    log = proposal / "audit.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    e = json.loads(lines[0])
    e["actor"] = "someone-else"
    log.write_text(json.dumps(e) + "\n" + "\n".join(lines[1:]), encoding="utf-8")
    assert not P.verify_log(log)["ok"]
    with pytest.raises(P.PatchError):
        P.load(proposal)


def test_no_runner_gives_not_tested_and_a_handoff(world, proposal):
    P.transition(proposal, ENG, "approve_validation")
    v = PV.validate(proposal, world["repo"], world["graph"], None, None, handoff=PV.handoff_script)
    assert v["status"] == "PATCH_NOT_TESTED"
    assert P.load(proposal)["state"] == "APPROVED_FOR_VALIDATION"  # still open to a real validation
    with pytest.raises(P.PatchError):
        P.transition(proposal, ENG, "accept")
    script = (proposal / "handoff_validate.sh").read_text(encoding="utf-8")
    assert "NOT executed" in script and "git push" not in script and "git merge" not in script


def test_configuration_conclusion_gives_no_source_patch(world, report, tmp_path):
    rep = json.loads(json.dumps(report))
    rep["conclusion"].update(kind="configuration", commit=None, hypothesis=None)
    res = P.propose(world["graph"], rep, world["repo"], tmp_path / "p")
    assert res["proposed"] is False and "no source patch" in res["why"]


# ---- API and Forge payload ---------------------------------------------------------------------

TOKENS = {api.hash_token("r"): "reader", api.hash_token("a"): {"role": "admin", "name": "Pavan"}}  # decisions need a named token (#267)


def test_api_ops_roles(world, proposal):
    svc = api.GraphService(world["graph"], TOKENS, rate_per_minute=10**6, patch_root=proposal.parent)
    _, fid = _fid(world, "regression")
    res = svc.handle("r", {"op": "debug_failure", "args": {"failure": fid, "format": "markdown"}})
    assert res["ok"] and "markdown" in res["result"]
    pid = proposal.name
    assert svc.handle("r", {"op": "patch_status", "args": {"patch_id": pid}})["result"]["state"] == "PROPOSED"
    denied = svc.handle("r", {"op": "patch_decision", "args": {"patch_id": pid, "action": "approve_validation",
                                                                "engineer": "x"}})
    assert not denied["ok"]
    ok = svc.handle("a", {"op": "patch_decision", "args": {"patch_id": pid, "action": "approve_validation",
                                                            "engineer": "Pavan"}})
    assert ok["ok"] and ok["result"] == {"patch_id": pid, "state": "APPROVED_FOR_VALIDATION",
                                         "pushed": False, "merged": False}
    again = svc.handle("a", {"op": "patch_decision", "args": {"patch_id": pid, "action": "approve_validation",
                                                               "engineer": "Pavan"}})
    assert not again["ok"]
    assert not svc.handle("r", {"op": "patch_status", "args": {"patch_id": "../etc"}})["ok"]


def test_forge_debug_panel_is_read_only_and_bounded(world, report, proposal):
    sig = report["steps"]["1_execution_and_evidence"]["signatures"][0]
    sig = sig if isinstance(sig, str) else sig.get("signature")
    doc = forge.debug_panel(world["graph"], sig, proposal.parent)
    assert doc["schema"] == "ava-debug/1.0" and doc["label"] == f"ava-sig-{sig}"
    assert len(json.dumps(doc)) <= forge.MAX_PANEL_BYTES
    assert any(p["patch_id"] == proposal.name for p in doc["patches"])
    shutil.copy(proposal / "patch.json", proposal / "patch.json.bak")
    (proposal / "patch.diff").write_text("tampered\n", encoding="utf-8")
    doc = forge.debug_panel(world["graph"], sig, proposal.parent)
    assert next(p for p in doc["patches"] if p["patch_id"] == proposal.name)["state"] == "UNTRUSTED"


def test_repository_hooks_never_run(world, proposal, tmp_path):
    hook = world["repo"] / ".git" / "hooks" / "post-checkout"
    marker = tmp_path / "hook-ran"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    hook.chmod(0o755)
    try:
        rec = P.load(proposal)
        ok, _ = P.isolate(world["repo"], rec["source_revision"], proposal / "patch.diff", tmp_path / "wt",
                          "ava-patch/hooks")
        P.remove_worktree(world["repo"], tmp_path / "wt", "ava-patch/hooks")
        assert ok and not marker.exists()
    finally:
        hook.unlink()
