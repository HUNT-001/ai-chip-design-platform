"""Day 16: failure triage, correlation, localisation, root cause, guarded repair, validation and approval.

Most tests build Day 14 analyses by hand (results, records, conflicts) over the
Day 15 minicore catalog, so they run without EDA tools.
``test_real_tools_closed_loop`` runs the whole loop on Verilator, Icarus,
cocotb and yosys-smtbmc and is skipped where those tools are missing.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ava_evidence import manifest as M  # noqa: E402

from ava_graph import api  # noqa: E402
from ava_graph.planning import knowledge as K  # noqa: E402
from ava_graph.repair import assess as AS  # noqa: E402
from ava_graph.repair import correlate as CO  # noqa: E402
from ava_graph.repair import experiments as XP  # noqa: E402
from ava_graph.repair import localize as LO  # noqa: E402
from ava_graph.repair import repair as RP  # noqa: E402
from ava_graph.repair import rootcause as RC  # noqa: E402
from ava_graph.repair import triage as TR  # noqa: E402

CAT = json.loads((ROOT / "phase15" / "catalog.json").read_text(encoding="utf-8"))
FILES = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8")
         for p in (ROOT / "phase15").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
MODEL = K.build(CAT, FILES)
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@localhost", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@localhost"}
ALU = "phase15/rtl/mc_alu.sv"


def res(stage, cls="FAIL", kind=None, digest="d1", eid=None, **kw):
    st = next(s for t in CAT["tests"] for s in t["stages"] if s["id"] == stage)
    r = {"result_id": f"{eid or 'X-' + stage}#item", "execution_id": eid or f"X-{stage}", "stage": stage,
         "kind": kind or st["kind"], "role": "formal" if st["kind"] == "formal" else "run",
         "check": st.get("check"), "objectives": st.get("objectives") or [], "classification": cls,
         "design_digest": digest, "tools": [{"name": "verilator", "version": "5.020"}], "seed": st.get("seed"),
         "revision": {"commit": "f" * 40, "dirty": False}, "strength": "sampled", "failure_signatures": [],
         "raw": [], "reason": ""}
    r.update(kw)
    return r


def view(results, logs=None, errors=None, conflicts=None, voe=None):
    return {"campaign_id": "CP-test", "analysis": {"results": results, "voe": voe or {}, "conflicts": conflicts or []},
            "records": {}, "run_root": None, "_unchecked_logs": logs or {},
            "executions": {r["execution_id"]: {"error_class": (errors or {}).get(r["execution_id"], "TEST_FAILURE"),
                                               "error_evidence": [], "evidence": {"voe_state": "VALIDATED"}}
                           for r in results}}


SLTU_LOG = ("MISMATCH op=5 a=00000000 b=80000000 y=00000000 g=00000001\n"
            "MISMATCH op=5 a=00000000 b=ffffffff y=00000000 g=00000001\nSIM_RESULT FAIL n=21024 fails=2\n")


# ── triage ───────────────────────────────────────────────────────────────────

def test_triage_design_failures_by_objective_category_and_formal():
    v = view([res("alu-sim-run"), res("alu-fv-prove", errors=None)], logs={"X-alu-sim-run": SLTU_LOG},
             errors={"X-alu-fv-prove": "PROPERTY_VIOLATION"})
    t = TR.triage(v, CAT, MODEL)
    by = {f["stage"]: f for f in t["failures"]}
    assert (by["alu-sim-run"]["category"], by["alu-sim-run"]["subcategory"]) == ("DESIGN", "DATAPATH_MISMATCH")
    assert by["alu-sim-run"]["normalized_evidence"]["mismatches"][0]["op"] == 5
    assert by["alu-fv-prove"]["subcategory"] == "FORMAL_COUNTEREXAMPLE"
    assert by["alu-sim-run"]["uncertainty"]["level"] == "medium"          # no baseline to exclude the testbench
    assert by["alu-sim-run"]["modules"] == {"mc_alu": "declared"}


def test_triage_tool_and_infrastructure_failures_are_not_rtl_defects():
    rs = [res("alu-sim-build", "FAIL", eid="b1"), res("alu-sim-run", "NOT_RUN", eid=None, execution_id=None,
                                                         result_id="CP:alu-sim-run#stage", reason="blocked"),
          res("fifo-sim-run", "TIMEOUT", eid="t1"), res("ctrl-fv-prove", "NOT_RUN", eid="n1",
                                                       reason="tool unavailable: yosys not on PATH")]
    v = view(rs, errors={"b1": "COMPILE_ERROR", "t1": "TIMEOUT", "n1": "TOOL_NOT_FOUND"})
    t = TR.triage(v, CAT, MODEL)
    cats = {f["stage"]: (f["category"], f["subcategory"]) for f in t["failures"]}
    assert cats["alu-sim-build"] == ("INFRASTRUCTURE", "COMPILATION_FAILURE")
    assert cats["fifo-sim-run"] == ("INFRASTRUCTURE", "TIMEOUT")
    assert cats["ctrl-fv-prove"] == ("INFRASTRUCTURE", "MISSING_DEPENDENCY")
    assert [c["stage"] for c in t["consequences"]] == ["alu-sim-run"]      # blocked by its build, not a failure
    assert t["counts"]["DESIGN"] == 0


def test_triage_inconclusive_unknown_and_x_values():
    tam = res("alu-sim-run", eid="z1")
    v = view([tam, res("rf-sim-run", "ERROR", eid="u1"), res("top-rand-iv-run", eid="x1", kind="icarus_run")],
             logs={"x1": "MISMATCH op=3 a=00000001 b=00000002 y=xxxxxxxx g=00000003\n"},
             errors={"z1": "RECORD_TAMPERED", "u1": "UNKNOWN"})
    t = TR.triage(v, CAT, MODEL)
    by = {f["execution_id"]: f for f in t["failures"]}
    assert by["z1"]["category"] == "INCONCLUSIVE"
    assert by["u1"]["category"] == "UNKNOWN" and by["u1"]["uncertainty"]["level"] == "high"
    assert by["x1"]["subcategory"] == "RESET_INITIALIZATION"


def test_triage_exhaustive_proof_beside_failing_simulation_is_inconclusive():
    v = view([res("alu-sim-run", digest="same"), res("alu-fv-prove", "PASS", digest="same", strength="exhaustive")])
    f = TR.triage(v, CAT, MODEL)["failures"][0]
    assert f["category"] == "INCONCLUSIVE" and f["rationale"][0].startswith("T7")


def test_triage_verification_only_change_on_identical_rtl_is_a_verification_failure():
    base = view([res("alu-sim-run", "PASS", digest="same", eid="b")])
    diff = {"files": [{"path": "phase15/sim/tb_mc_alu.sv", "status": "modified", "added": ["4'd5: golden = 0;"]}]}
    v = view([res("alu-sim-run", digest="same")])
    f = TR.triage(v, CAT, MODEL, {"view": base, "diff": diff})["failures"][0]
    assert (f["category"], f["subcategory"]) == ("VERIFICATION", "INVALID_REFERENCE_MODEL")


# ── correlation and regression ───────────────────────────────────────────────

def _tri(results, logs=None, **kw):
    return TR.triage(view(results, logs=logs, **kw), CAT, MODEL)["failures"]


def test_correlation_relations_and_groups_keep_every_record():
    logs = {"a": SLTU_LOG, "b": SLTU_LOG, "c": SLTU_LOG, "r": "MISMATCH op=2 a=1 b=2\n"}
    fs = _tri([res("alu-sim-run", eid="a"), res("alu-sim-run", eid="b"), res("alu-cc-test", eid="c"),
               res("rf-sim-run", eid="r", digest="d1"), res("fifo-sim-run", "TIMEOUT", eid="t")], logs=logs,
              errors={"t": "TIMEOUT"})
    c = CO.correlate(fs)
    rel = {(r["a"], r["b"]): r["relation"] for r in c["relations"]}
    ids = {f["execution_id"]: f["failure_id"] for f in fs}
    get = lambda x, y: rel.get((ids[x], ids[y])) or rel.get((ids[y], ids[x]))  # noqa: E731
    assert get("a", "b") == "EXACT_DUPLICATE"
    assert get("a", "c") == "STRONGLY_CORRELATED"         # same operation and operands on the same RTL
    assert get("a", "r") == "UNRELATED"
    assert get("a", "t") == "UNRELATED"
    members = sorted(m for g in c["groups"] for m in g["members"])
    assert members == sorted(f["failure_id"] for f in fs)  # nothing merged or dropped
    assert any(len(g["members"]) == 3 for g in c["groups"])


def test_shared_module_alone_is_only_potentially_related():
    fs = _tri([res("alu-sim-run", eid="a", digest="d1"), res("alu-cc-test", eid="c", digest="d2")],
              logs={"a": SLTU_LOG, "c": "MISMATCH random_vectors op=1 a=00000001 b=00000002 got=0 want=1\n"})
    c = CO.correlate(fs)
    assert c["relations"][0]["relation"] == "POTENTIALLY_RELATED"
    assert len(c["groups"]) == 2


@pytest.mark.parametrize("base,dups,expect", [
    ({"design_digest": "old"}, 1, "CONFIRMED_REGRESSION"),
    ({"design_digest": "old"}, 0, "REGRESSION_CANDIDATE"),
    ({"design_digest": "d1", "tools": [{"name": "verilator", "version": "4.0"}]}, 0, "TOOLCHAIN_ASSOCIATED"),
    ({"design_digest": "d1", "seed": 99}, 0, "SEED_DEPENDENT"),
    ({"design_digest": "d1"}, 0, "INTERMITTENT"),
])
def test_regression_status(base, dups, expect):
    f = _tri([res("alu-sim-run", eid="a")], logs={"a": SLTU_LOG})[0]
    b = res("alu-sim-run", "PASS", eid="b0")
    b.update(base)
    h = [{"revision": "b" * 40, "results": [b], "voe": {"b0": {"overall": "SUPPORTED"}}}]
    assert CO.regression(f, h, dups)["status"] == expect


def test_regression_present_reappeared_and_no_baseline():
    f = _tri([res("alu-sim-run", eid="a")], logs={"a": SLTU_LOG})[0]
    assert CO.regression(f, [], 0)["status"] == "NO_BASELINE"
    old = res("alu-sim-run", "FAIL", eid="o", digest="d0")
    assert CO.regression(f, [{"revision": "1", "results": [old]}], 0)["status"] == "PRESENT_IN_BASELINE"
    ok = res("alu-sim-run", "PASS", eid="p", digest="d0")
    assert CO.regression(f, [{"revision": "1", "results": [old]}, {"revision": "2", "results": [ok]}],
                         0)["status"] == "REAPPEARED"


def test_weak_baseline_never_confirms_a_regression():
    f = _tri([res("alu-sim-run", eid="a")], logs={"a": SLTU_LOG})[0]
    b = res("alu-sim-run", "PASS", eid="b0", design_digest="old")
    h = [{"revision": "b", "results": [b], "voe": {"b0": {"overall": "WEAK"}}}]
    assert CO.regression(f, h, 3)["status"] == "REGRESSION_CANDIDATE"


# ── localisation ─────────────────────────────────────────────────────────────

def test_regions_and_operation_decode_localise_the_sltu_case_item():
    f = _tri([res("alu-sim-run", eid="a")], logs={"a": SLTU_LOG})[0]
    loc = LO.localize(f, FILES, "rev", MODEL, [])
    top = loc["candidates"][0]
    assert top["path"] == ALU and "MC_OP_SLTU" in top["text"] and top["level"] == "STRONG_STRUCTURAL_MATCH"
    assert loc["operation_macros"] == ["MC_OP_SLTU"]
    assert loc["file_sha256"][ALU] == LO.sha(FILES[ALU])


def test_x_observed_points_at_a_register_with_no_reset_value():
    txt = FILES["phase15/rtl/mc_fifo.sv"].replace("      count <= '0;\n", "")
    files = dict(FILES, **{"phase15/rtl/mc_fifo.sv": txt})
    f = _tri([res("fifo-sim-run", eid="x", kind="icarus_run")],
             logs={"x": "MISMATCH op=0 a=00000001 b=00000002 y=xxxxxxxx g=00000003\n"})[0]
    loc = LO.localize(f, files, "rev", MODEL, [])
    assert any(b["rule"] == "unreset_register" and "count" in b["detail"] for c in loc["candidates"]
               for b in c["basis"])


def test_reset_branch_ends_at_its_else():
    regs = LO.regions(FILES["phase15/rtl/mc_fifo.sv"], "phase15/rtl/mc_fifo.sv", "mc_fifo")
    rb = next(r for r in regs if r["kind"] == "reset_branch")
    assert set(rb["signals"]) == {"wptr", "rptr", "count"} and rb["last_line"] - rb["first_line"] <= 5
    blk = next(r for r in regs if r["kind"] == "block")
    assert blk["unreset"] == ["mem"]


@pytest.mark.skipif(not shutil.which("verilator"), reason="needs verilator")
def test_verilator_agrees_with_the_segmenter_on_module_locations():
    st = LO.verilator_structure(FILES, CAT["design"]["top"], CAT["design"]["sources"])
    assert st["ok"]
    f = _tri([res("alu-sim-run", eid="a")], logs={"a": SLTU_LOG})[0]
    loc = LO.localize(f, FILES, "rev", MODEL, [], st)
    assert loc["verilator_agrees"] == {"mc_alu": True}


# ── git fixture for diffs, hunks and patches ─────────────────────────────────

def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


@pytest.fixture
def frepo(tmp_path):
    r = tmp_path / "repo"
    shutil.copytree(ROOT / "phase15", r / "phase15", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    git(r, "init", "-q", "-b", "base")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    brev = git(r, "rev-parse", "HEAD")
    p = r / ALU
    p.write_text(p.read_text(encoding="utf-8").replace("(a_i < b_i)", "($signed(a_i) < $signed(b_i))")
                 .replace("a_i ^ b_i", "a_i ^ b_i  "), encoding="utf-8")   # a second, harmless hunk elsewhere
    git(r, "commit", "-qam", "fault")
    return r, brev, git(r, "rev-parse", "HEAD")


def _s01(frepo):
    r, brev, frev = frepo
    files = {p: (r / p).read_text(encoding="utf-8") for p in FILES}
    hk = LO.hunks(r, brev, frev)
    fs = _tri([res("alu-sim-run", eid="a"), res("alu-fv-prove", eid="f", kind="formal",
                                                  tool_specific={"counterexample": {"op": "00000005"}}),
               res("alu-cc-test", eid="c")],
              logs={"a": SLTU_LOG, "c": SLTU_LOG.replace("MISMATCH", "MISMATCH random_vectors")},
              errors={"f": "PROPERTY_VIOLATION"})
    for f in fs:
        if f["stage"] == "alu-fv-prove":
            f["normalized_evidence"]["counterexample"] = {"op": "00000005"}
    cor = CO.correlate(fs)
    locs = {f["failure_id"]: LO.localize(f, files, frev, MODEL, hk) for f in fs}
    ctx = {"view": view([]), "regression": cor["regression"], "baseline": {"diff": {"files": []}}, "hunks": hk,
           "model": MODEL, "owner": K.stage_owner(CAT)}
    assert len(cor["groups"]) == 1
    rep = RC.analyse(cor["groups"][0], {f["failure_id"]: f for f in fs}, locs, ctx)
    return r, brev, frev, files, hk, fs, locs, rep


def test_hunks_and_root_cause_rank_the_changed_region_over_the_testbench(frepo):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    assert len(hk) == 2 and {h["new_start"] for h in hk} == {14, 15}
    top = rep["hypotheses"][0]
    assert rep["status"] == "STRONGLY_SUPPORTED" and top["kind"] == "RTL_REGION" and top["path"] == ALU
    assert "SLTU" in top["region"]["text"]
    assert {e["weight"] for e in top["supporting"]} >= {"op_decode", "changed_since_baseline"}
    tb = next(h for h in rep["hypotheses"] if h["kind"] == "TESTBENCH_OR_REFERENCE")
    assert tb["tier"] == "insufficient_evidence" and any(e["weight"] == "strong" for e in tb["contradicting"])
    assert top["score"]["meaning"] == "ordinal ranking only"


def test_confirmed_needs_an_intervention_and_a_reproduction(frepo):
    *_, rep = _s01(frepo)
    hid = rep["top"]
    rev = {"experiment_id": "X-1", "type": "REVERT_REGION", "verdicts": {hid: "supports"}, "summary": "fixed"}
    r1 = RC.apply_experiment(copy.deepcopy(rep), rev)
    assert r1["status"] != "CONFIRMED"                       # not reproduced yet
    r2 = RC.apply_experiment(r1, {"experiment_id": "X-0", "type": "RERUN_IDENTICAL", "verdicts": {},
                                  "reproduced": True, "summary": "again"})
    assert r2["status"] == "CONFIRMED"
    bad = RC.apply_experiment(copy.deepcopy(rep), {"experiment_id": "X-2", "type": "REVERT_REGION",
                                                   "verdicts": {hid: "weakens"}, "summary": "still failing"})
    assert bad["hypotheses"][0]["hypothesis_id"] != hid or bad["status"] not in ("CONFIRMED", "STRONGLY_SUPPORTED")


def test_infrastructure_groups_get_no_rtl_diagnosis():
    fs = _tri([res("fifo-sim-run", "TIMEOUT", eid="t")], errors={"t": "TIMEOUT"})
    cor = CO.correlate(fs)
    rep = RC.analyse(cor["groups"][0], {f["failure_id"]: f for f in fs}, {}, {"view": view([]), "model": MODEL})
    assert rep["status"] == "NOT_APPLICABLE" and rep["hypotheses"] == []


def test_experiment_planner_states_what_each_run_would_show(frepo):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    props = XP.propose(rep, {f["failure_id"]: f for f in fs},
                       {"catalog": CAT, "revision": frev, "hunks": hk, "files": files, "ran": ["t_alu_sim"]})
    types = {p["type"] for p in props}
    assert {"RERUN_IDENTICAL", "REVERT_REGION"} <= types
    for p in props:
        assert p["supports_if"] and p["weakens_if"] and p["cost_s_estimate"] > 0 and not p["executed"]
    rv = next(p for p in props if p["type"] == "REVERT_REGION")
    changed = [ln for ln in rv["diff"].splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    assert len(changed) == 2 and all("SLTU" in ln for ln in changed)      # only the region's line
    assert XP.choose(props, 1)[0:1] == [] or XP.choose(props, 1000)[0]["type"] == "RERUN_IDENTICAL"


# ── repair generation, static checks, life cycle ─────────────────────────────

def test_weak_diagnosis_gets_no_patch(frepo, tmp_path):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    req["top_hypothesis"]["tier"] = "weak"
    out = RP.generate(req, r, tmp_path / "c", files)
    assert out["status"] == "INSUFFICIENT_EVIDENCE_FOR_REPAIR" and out["candidates"] == []
    req["top_hypothesis"].update(tier="confirmed", kind="TESTBENCH_OR_REFERENCE")
    assert RP.generate(req, r, tmp_path / "c", files)["status"] == "NO_RTL_REPAIR"


def test_restore_region_undoes_only_the_region_and_applies(frepo, tmp_path):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    out = RP.generate(req, r, tmp_path / "c", files)
    assert out["status"] == "CANDIDATES_GENERATED"
    d = Path(out["candidates"][0])
    rec = RP.load(d)
    assert rec["strategy"] == "RESTORE_REGION" and rec["state"] == "GENERATED" and rec["changed_files"] == [ALU]
    assert "no language model" in rec["engine"]
    diff = (d / "patch.diff").read_text(encoding="utf-8")
    changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    assert changed == ["-      `MC_OP_SLTU: y_o = {31'b0, ($signed(a_i) < $signed(b_i))};",
                       "+      `MC_OP_SLTU: y_o = {31'b0, (a_i < b_i)};"]          # the XOR edit is kept
    subprocess.run(["git", "-C", str(r), "apply", "--check", str(d / "patch.diff")], check=True)


def test_single_edit_search_finds_the_unsigned_comparison():
    text = FILES[ALU].replace("(a_i < b_i)", "($signed(a_i) < $signed(b_i))")
    reg = next(x for x in LO.regions(text, ALU, "mc_alu") if x["kind"] == "case_item" and "SLTU" in x["text"])
    edits = RP.single_edits(reg, text, [], [])
    assert any(e["edit"] == "remove_signed" for e in edits)
    assert all(e["text"].count("\n") == text.count("\n") for e in edits)   # one-line edits only


def test_static_check_refuses_test_weakening_and_out_of_scope_edits(frepo):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    fv = "phase15/formal/mc_alu_fv.sv"
    t = files[fv]
    line = next(ln for ln in t.splitlines() if "assert" in ln)
    bad = RP.unified(fv, t, t.replace(line + "\n", ""))
    probs = RP.static_check(bad, r, frev, req, files)
    assert any("outside the request" in p for p in probs) and any("assertion" in p for p in probs)
    esc = RP.unified(ALU, files[ALU], files[ALU].replace("  always_comb begin", "  // synthesis translate_off\n"
                                                                              "  always_comb begin"))
    assert any("escape" in p for p in RP.static_check(esc, r, frev, req, files))
    out = RP.unified(ALU, files[ALU], files[ALU] + "module extra; endmodule\n")
    assert any("outside module" in p for p in RP.static_check(out, r, frev, req, files))


def test_lifecycle_system_cannot_approve_and_tampering_is_caught(frepo, tmp_path):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    d = Path(RP.generate(req, r, tmp_path / "c", files)["candidates"][0])
    with pytest.raises(RP.RepairError):
        RP.transition(d, "system", "approve")                  # not in review, and system is not an engineer
    RP.transition(d, "system", "validation_passed")
    with pytest.raises(RP.RepairError):
        RP.transition(d, "Pavan", "approve")                   # VALIDATION_PASSED is not REQUIRES_HUMAN_REVIEW
    RP.transition(d, "system", "ready_for_review")
    with pytest.raises(RP.RepairError):
        RP.transition(d, "ava-bot", "approve")
    with pytest.raises(RP.RepairError):
        AS.decide(d, "Pavan", "approve")                       # approval must re-run VOE
    (d / "patch.diff").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(RP.RepairError):
        RP.load(d)


def test_validation_needs_a_named_engineer(frepo, tmp_path):
    from ava_graph.repair import validate as VA
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    d = Path(RP.generate(req, r, tmp_path / "c", files)["candidates"][0])
    with pytest.raises(RP.RepairError):
        VA.validate(d, r, "phase15/catalog.json", tmp_path / "v", "e", ["t_alu_sim"], approved_by="system")


def test_compare_flags_regressions_and_unfixed_failures():
    from ava_graph.repair import validate as VA
    c = VA.compare({"a": "fail", "b": "pass", "c": "pass"}, {"a": "pass", "b": "fail", "c": "pass"}, ["a"])
    assert c["original_fixed"] and c["newly_failing"] == ["b"]
    out, why = VA.decide({"comparison": c, "lint": {"executed": True}, "synthesis": {"executed": True},
                          "formal": {"applicable": False, "tests": [], "executed": []}},
                         {"stop": "OBJECTIVES_MET"})
    assert out == "PATCH_REJECTED" and "newly failing" in why[0]
    c2 = VA.compare({"a": "fail"}, {"a": "pass"}, ["a"])
    out2, _ = VA.decide({"comparison": c2, "lint": {"executed": True}, "synthesis": {"executed": True},
                         "formal": {"applicable": True, "tests": ["t_alu_formal"], "executed": []}},
                        {"stop": "OBJECTIVES_MET"})
    assert out2 == "PATCH_REQUIRES_ADDITIONAL_TESTING"


def test_available_engines_is_honest_about_models():
    e = RP.available_engines({"OLLAMA_HOST": "http://127.0.0.1:9"})
    assert e["language_models"] == [] and e["ollama"]["reachable"] is False and "no language model" in e["used"]
    k = RP.available_engines({"ANTHROPIC_API_KEY": "x", "OLLAMA_HOST": "http://127.0.0.1:9"})
    assert k["language_models"][0]["integrated"] is False


def test_api_has_reader_and_admin_ops_and_no_run_op():
    assert api.OPS["repair_case"][0] == "reader" and api.OPS["repair_candidate"][0] == "reader"
    assert api.OPS["repair_decision"][0] == "admin"
    assert not [o for o in api.OPS if o.startswith("repair_") and any(w in o for w in ("run", "validate", "exec"))]


# ── real tools: the whole loop ───────────────────────────────────────────────

REAL = all(shutil.which(t) for t in ("verilator", "iverilog", "yosys", "yosys-smtbmc", "z3"))
try:
    import cocotb  # noqa: F401
except ImportError:
    REAL = False


@pytest.mark.skipif(not REAL, reason="needs verilator, iverilog, yosys, yosys-smtbmc, z3 and cocotb")
def test_real_tools_closed_loop(tmp_path):
    from ava_graph.planning import engine as E
    from ava_graph.repair import graph as RG
    from ava_graph.repair import service as SV
    from ava_graph.store import GraphStore
    repo = tmp_path / "repo"
    for src in ("phase15", "ava_graph/vcampaign/drivers"):
        shutil.copytree(ROOT / src, repo / src, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (repo / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    git(repo, "init", "-q", "-b", "base")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    eng = "Pavan (test)"
    tests = ["t_alu_sim", "t_alu_formal"]

    def run(name):
        ex = E.day14_executor(tmp_path / "camps", repo, eng)
        return ex(E.vspec_for(tests, CAT, name, []), name)["cdir"]
    base = run("base")
    p = repo / ALU
    p.write_text(p.read_text(encoding="utf-8").replace("a_i << b_i[4:0]", "a_i << b_i[3:0]"), encoding="utf-8")
    git(repo, "commit", "-qam", "fault")
    bad = run("bad")
    git(repo, "checkout", "-q", "base")
    case = SV.diagnose(repo, "phase15/catalog.json", bad, tmp_path / "cases", baseline_cdir=base)
    tri = json.loads((case / "triage.json").read_text(encoding="utf-8"))
    assert {f["category"] for f in tri["failures"]} == {"DESIGN"}
    x = SV.run_experiments(case, repo, eng, budget_s=200)
    assert x["groups"][0]["status"] == "CONFIRMED"
    out = SV.repair_group(case, x["groups"][0]["group_id"], repo, eng, approved_by=eng)
    assert out["for_review"], out
    d = case / "candidates" / out["for_review"]
    v = json.loads((d / "validation.json").read_text(encoding="utf-8"))
    assert v["outcome"] == "PATCH_VALIDATED_FOR_REVIEW" and v["steps"]["comparison"]["newly_failing"] == []
    assert RP.state(d) == "REQUIRES_HUMAN_REVIEW"
    assert AS.verify(case, d, repo)["vstate"] == "VALIDATED"
    assert AS.decide(d, eng, "approve", repo=repo, case_dir=case)["state"] == "APPROVED"
    assert git(repo, "status", "--porcelain") == "" and "ava-" not in git(repo, "branch", "--list")
    g = GraphStore()
    RG.export_case(g, case, "https://example.invalid/repo")
    q = RG.queries(g)
    assert q["q10_human_approval"][out["for_review"]][0]["decision"] == "approve"
    assert q["q5_patch_changes"][out["for_review"]]["modules"] == ["mc_alu"]


def test_failed_build_is_infrastructure_even_when_day13_compares_sources_to_another_checkout():
    # Day 13's VOE view hashes repo sources against the checkout it is given; a campaign run at another
    # revision reads as "artifact_modified" there.  Day 14's own intake (FAILED) is what triage trusts.
    v = view([res("rst-sim-build", "FAIL", eid="b1")], errors={"b1": "COMPILE_ERROR"},
             voe={"b1": {"overall": "FAILED"}})
    v["executions"]["b1"]["evidence"] = {"voe_state": "INVALID", "findings": ["invalid:artifact_modified:x"]}
    f = TR.triage(v, CAT, MODEL)["failures"][0]
    assert (f["category"], f["subcategory"]) == ("INFRASTRUCTURE", "COMPILATION_FAILURE")


def test_an_inconclusive_group_stays_unresolved_after_an_experiment(frepo):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    for f in fs:
        f["category"] = "INCONCLUSIVE"
    cor = CO.correlate(fs)
    ctx = {"view": view([]), "regression": cor["regression"], "baseline": None, "hunks": hk, "model": MODEL,
           "owner": K.stage_owner(CAT)}
    g = max(cor["groups"], key=lambda x: len(x["members"]))
    rep = RC.analyse(g, {f["failure_id"]: f for f in fs}, locs, ctx)
    hid = rep["hypotheses"][0]["hypothesis_id"]
    for x in ({"experiment_id": "X-0", "type": "RERUN_IDENTICAL", "verdicts": {}, "reproduced": True, "summary": ""},
              {"experiment_id": "X-1", "type": "REVERT_REGION", "verdicts": {hid: "supports"}, "summary": ""}):
        rep = RC.apply_experiment(rep, x)
    assert rep["status"] in ("UNRESOLVED", "MULTIPLE_PLAUSIBLE")
