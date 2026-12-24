"""Day 18: requirement traceability, coverage ingestion, gaps, closure, gates, waivers and the readiness dossier.

Tool-free: everything here runs on fixtures (synthetic evidence indexes in the shape
``readiness.evidence.load`` produces, and hand-written coverage files in Verilator's
format).  tests/test_day18_readiness_realtools.py runs the same code on real tools.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ava_graph import schema as SCH  # noqa: E402
from ava_graph.readiness import closure as CL  # noqa: E402
from ava_graph.readiness import coverage as CV  # noqa: E402
from ava_graph.readiness import dossier as DS  # noqa: E402
from ava_graph.readiness import formal as FM  # noqa: E402
from ava_graph.readiness import graph as RG  # noqa: E402
from ava_graph.readiness import mutation as MT  # noqa: E402
from ava_graph.readiness import policy as PO  # noqa: E402
from ava_graph.readiness import requirements as RQ  # noqa: E402
from ava_graph.readiness import scenarios as SC  # noqa: E402
from ava_graph.readiness import waivers as WV  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402
from ava_graph.vcampaign import stages as ST  # noqa: E402

INS = SC.load_inputs(ROOT)


# ── fixtures and requirement mapping ─────────────────────────────────────────

def test_phase18_catalog_is_the_day15_catalog_with_coverage_switched_on():
    a = json.loads((ROOT / "phase15/catalog.json").read_text(encoding="utf-8"))
    b = json.loads((ROOT / "phase18/catalog.json").read_text(encoding="utf-8"))
    for t in b["tests"]:
        for s in t["stages"]:
            if s["kind"] in ("verilator_build", "verilator_run"):
                assert s["args"].pop("coverage") is True
                if not s["args"]:
                    del s["args"]      # the Day 15 run stages have no args of their own
    b.pop("notes")
    assert a == b


def test_requirement_file_validates_and_maps_through_catalog_links_only():
    assert RQ.validate(INS["requirements"], INS["catalog"]) == []
    mp = RQ.mapping(INS["requirements"], INS["catalog"])
    assert mp["REQ-FIFO-01"]["state"] == "MAPPED"
    assert mp["REQ-FIFO-01"]["tests"]["mc.fifo.protocol"] == ["t_fifo_formal", "t_fifo_sim"]
    assert mp["REQ-TOP-02"]["state"] == "UNMAPPED"          # names an objective the catalog lacks
    assert mp["REQ-TOP-02"]["missing_objectives"] == ["mc.top.throughput"]


def test_a_requirement_naming_one_missing_objective_is_partially_mapped():
    r = json.loads(json.dumps(INS["requirements"]))
    r["requirements"][0]["objectives"].append("mc.alu.overflow")
    assert RQ.mapping(r, INS["catalog"])["REQ-ALU-01"]["state"] == "PARTIALLY_MAPPED"


def test_policy_file_validates():
    assert PO.validate(INS["policy"], INS["catalog"]) == []
    bad = json.loads(json.dumps(INS["policy"]))
    bad["mandatory_tests"].append("t_nope")
    bad["version"] = "1"
    assert len(PO.validate(bad, INS["catalog"])) == 2


# ── coverage ─────────────────────────────────────────────────────────────────

DAT = ("# SystemC::Coverage-3\n"
       "C '\x01f\x02phase15/rtl/mc_fifo.sv\x01l\x0220\x01n\x024\x01page\x02v_line/mc_fifo\x01o\x02if\x01h\x02TOP.tb.dut' 5\n"
       "C '\x01f\x02phase15/rtl/mc_fifo.sv\x01l\x0221\x01n\x024\x01page\x02v_line/mc_fifo\x01o\x02else\x01h\x02TOP.tb.dut' 0\n"
       "C '\x01f\x02phase15/rtl/mc_fifo.sv\x01l\x0222\x01n\x024\x01page\x02v_line/mc_fifo\x01o\x02block\x01h\x02TOP.tb.dut' 3\n"
       "C '\x01f\x02phase15/rtl/mc_fifo.sv\x01l\x0230\x01n\x024\x01page\x02v_toggle/mc_fifo\x01o\x02count[0]\x01h\x02TOP.tb.dut' 0\n")


def test_coverage_dat_points_keep_their_own_type():
    pts = CV.parse_coverage_dat(DAT.encode())
    assert [CV.point_type(p) for p in pts] == ["line", "line", "line", "toggle"]
    assert pts[0]["module"] == "mc_fifo" and pts[0]["line"] == 20 and pts[0]["count"] == 5


@pytest.mark.parametrize("bad", [b"C 'x' 1\n", b"# SystemC::Coverage-3\nC '\x01f' 1\n",
                                 b"# SystemC::Coverage-3\nnot a point\n"])
def test_malformed_coverage_files_are_refused(bad):
    with pytest.raises(CV.CoverageError):
        CV.parse_coverage_dat(bad)


def _cov_idx(tmp_path, data=DAT, sources=None):
    idx = SC.synthetic_index(ROOT, INS["catalog"], tmp_path)
    SC._cov(idx, "fifo-sim-run", tmp_path, "h")
    d = Path(idx["executions"]["X-fifo-sim-run"]["work"])
    (d / "coverage.dat").write_bytes(data.encode())
    import hashlib
    idx["executions"]["X-fifo-sim-run"]["outputs"]["coverage.dat"] = hashlib.sha256(data.encode()).hexdigest()
    return idx


def test_observations_count_each_type_separately_and_never_average(tmp_path):
    idx = _cov_idx(tmp_path)
    cov = CV.observations(idx, INS["catalog"]["design"]["sources"], {"phase15/rtl/mc_fifo.sv": ["mc_fifo"]},
                          {"mc_fifo": ["mc.fifo.order"]})
    by = {o["coverage_type"]: o for o in cov["observations"]}
    assert (by["line"]["numerator"], by["line"]["denominator"]) == (2, 3)
    assert "branch" not in by                                 # v_branch points only; none in this file
    assert (by["toggle"]["numerator"], by["toggle"]["denominator"]) == (0, 1)
    assert "design" not in by and all(o["scope"] == "module" for o in cov["observations"])
    av = CV.availability(["mc_fifo", "mc_alu"], cov["observations"])
    assert av["mc_alu"]["line"] == "NOT_MEASURED" and av["mc_fifo"]["fsm_state"] == "NOT_MEASURED"
    assert {u["label"] for u in cov["uncovered"]} == {"else", "count[0]"}


def test_coverage_compare_refuses_different_denominators():
    o = {"module": "m", "coverage_type": "line", "observation_id": "a", "unit": "u", "tool_version": "5",
         "adapter_version": "1", "numerator": 5, "denominator": 10}
    n = dict(o, observation_id="b", numerator=6, denominator=12)
    assert CV.compare([o], [n])[0]["change"] == "NOT_COMPARABLE"
    assert CV.compare([o], [dict(o, observation_id="c", numerator=4)])[0]["change"] == "REGRESSED"


def test_stage_command_adds_coverage_only_when_asked():
    st = {"id": "b", "kind": "verilator_build", "args": {"top": "t", "sources": ["a.sv"]}}
    assert "--coverage" not in ST.command_for(st)["command"]
    st["args"]["coverage"] = True
    assert "--coverage" in ST.command_for(st)["command"]
    run = {"id": "r", "kind": "verilator_run", "seed": 1, "args": {"coverage": True}}
    assert ST.command_for(run)["optional_outputs"] == ["coverage.dat"]
    from ava_graph.eda import config as CFG
    assert CFG.check_args("verilator_build", {"coverage": "yes"})


# ── formal ───────────────────────────────────────────────────────────────────

def test_scan_finds_assertions_and_marks_inactive_ifdef_blocks():
    txt = "module m;\n assert (a);\n`ifdef X\n assert (b);\n`endif\n // assert (c);\n assume (d);\nendmodule\n"
    rows = FM.scan(txt, {})
    assert [(r["kind"], r["line"], r["active"]) for r in rows] == [("assert", 2, True), ("assert", 4, False),
                                                                   ("assume", 7, True)]
    assert FM.scan(txt, {"X": 1})[1]["active"] is True


@pytest.mark.parametrize("res,want", [
    ({"classification": "PASS", "strength": "exhaustive", "tool_specific": {"mode": "prove", "depth": 2}}, "PROVEN"),
    ({"classification": "PASS", "strength": "bounded", "tool_specific": {"mode": "bmc", "depth": 9}}, "BOUNDED_PROVEN"),
    ({"classification": "UNPROVEN", "strength": "bounded", "tool_specific": {"mode": "prove"}}, "UNPROVEN"),
    ({"classification": "FAIL", "tool_specific": {"mode": "bmc", "failed_assertions": ["h:h.sv:7.5-7.20"]}},
     "BOUNDED_COUNTEREXAMPLE"),
    ({"classification": "FAIL", "tool_specific": {"mode": "bmc", "failed_assertions": ["h:h.sv:30.5-30.9"]}},
     "INCONCLUSIVE"),
    (None, "NOT_RUN")])
def test_property_results_keep_formal_semantics(res, want):
    p = {"kind": "assert", "active": True, "harness": "x/h.sv", "line": 7}
    assert FM.property_result(p, res)["result"] == want


# ── waivers ──────────────────────────────────────────────────────────────────

def _req(log, **kw):
    a = dict(scope={"objectives": ["mc.rst.sync"]}, justification="j", risk="r", evidence=["e"],
             policy_version="1.0.0", review_by="2027-01-31")
    a.update(kw)
    return log.request("Asha", **a)


def test_waiver_lifecycle_and_separation_of_duties(tmp_path):
    log = WV.WaiverLog(tmp_path / "w.jsonl")
    wid = _req(log)
    with pytest.raises(WV.WaiverError):
        log.approve(wid, "Asha")
    assert log.approve(wid, "Ravi", "ok") == "APPROVED"
    st = log.states("2026-12-24", "1.0.0")[wid]
    assert st["in_force"] and st["approved_by"] == "Ravi"
    assert log.states("2027-02-01", "1.0.0")[wid]["state"] == "EXPIRED"
    assert not log.states("2026-12-24", "2.0.0")[wid]["in_force"]
    assert log.revoke(wid, "Ravi") == "REVOKED"
    assert not log.states("2026-12-24", "1.0.0")[wid]["in_force"]


def test_a_tampered_waiver_log_puts_nothing_in_force(tmp_path):
    log = WV.WaiverLog(tmp_path / "w.jsonl")
    wid = _req(log)
    log.approve(wid, "Ravi")
    p = tmp_path / "w.jsonl"
    p.write_text(p.read_text(encoding="utf-8").replace('"risk": "r"', '"risk": "none"'), encoding="utf-8")
    assert not log.states("2026-12-24", "1.0.0")[wid]["in_force"]
    with pytest.raises(WV.WaiverError):
        _req(log, review_by="2027-02-01")


# ── gates, readiness, closure ────────────────────────────────────────────────

def test_readiness_order_fail_then_blocked_then_incomplete_then_waived():
    g = lambda *o: [{"gate_id": str(i), "outcome": x} for i, x in enumerate(o)]  # noqa: E731
    assert PO.readiness(g("PASS", "FAIL", "BLOCKED"), True)["state"] == "NOT_READY"
    assert PO.readiness(g("PASS", "BLOCKED", "INCOMPLETE"), True)["state"] == "BLOCKED"
    assert PO.readiness(g("PASS", "UNKNOWN", "WAIVED"), True)["state"] == "INCOMPLETE"
    assert PO.readiness(g("PASS", "WAIVED", "NOT_APPLICABLE"), True)["state"] == "CONDITIONALLY_READY"
    assert PO.readiness(g("PASS", "NOT_APPLICABLE"), True)["state"] == "READY_FOR_ENGINEERING_REVIEW"
    assert PO.readiness(g("PASS"), False)["state"] == "NOT_ASSESSED"
    assert "tapeout or silicon signoff readiness" in PO.readiness(g("PASS"), True)["not_claimed"]


def test_closure_plan_keeps_mandatory_work_whatever_the_budget(tmp_path):
    s = next(x for x in SC.SCENARIOS if x["id"] == "S03")
    a = SC.run_scenario(s, ROOT, tmp_path)["assessment"]
    p = CL.plan(a["gaps"], INS["catalog"], a["mandatory_tests"], budget_s=0.0)
    assert "t_rst_sim" in p["run_tests"] and p["protected_actions"]
    assert all(x["type"] in CL.ACTION_TYPES for x in p["actions"] + p["deferred"])


def test_closure_evaluation_reports_closed_and_new_gaps(tmp_path):
    before = SC.run_scenario(next(x for x in SC.SCENARIOS if x["id"] == "S03"), ROOT, tmp_path / "a")["assessment"]
    after = SC.run_scenario(next(x for x in SC.SCENARIOS if x["id"] == "S01"), ROOT, tmp_path / "b")["assessment"]
    ev = CL.evaluate(before["closure_plan"], before["gaps"], after["gaps"])
    assert ev["expected_and_closed"] and not ev["new"]
    assert ev["actions"][0]["effective"] == "yes"


def test_a_failed_test_never_gets_an_rtl_change_action(tmp_path):
    a = SC.run_scenario(next(x for x in SC.SCENARIOS if x["id"] == "S04"), ROOT, tmp_path)["assessment"]
    acts = [x for x in a["closure_plan"]["actions"] if "TEST_FAILED" in x["gap_classes"]]
    assert acts and {x["type"] for x in acts} == {"request_human_review"}


# ── the controlled scenarios (expected outcomes fixed in readiness/scenarios.py) ─

@pytest.mark.parametrize("sid", [s["id"] for s in SC.SCENARIOS if s["id"] != "S23"])
def test_controlled_scenario(sid, tmp_path):
    s = next(x for x in SC.SCENARIOS if x["id"] == sid)
    a = SC.run_scenario(s, ROOT, tmp_path)["assessment"]
    c = SC.check(s, a)
    assert c["ok"], c


def test_no_scenario_with_an_open_failure_or_missing_evidence_is_ready(tmp_path):
    for sid in ("S02", "S03", "S04", "S05", "S07", "S09", "S15", "S16", "S17", "S21", "S22", "S25"):
        s = next(x for x in SC.SCENARIOS if x["id"] == sid)
        st = SC.run_scenario(s, ROOT, tmp_path / sid)["assessment"]["readiness"]["state"]
        assert st not in ("READY_FOR_ENGINEERING_REVIEW", "CONDITIONALLY_READY"), (sid, st)


def test_waived_requirement_is_shown_apart_from_verified(tmp_path):
    a = SC.run_scenario(next(x for x in SC.SCENARIOS if x["id"] == "S14"), ROOT, tmp_path)["assessment"]
    assert a["requirements"]["REQ-RST-01"]["state"] == "WAIVED"
    g = next(g for g in a["gaps"] if g["class"] == "TEST_FAILED")
    assert g["waived"] and g["waivers"]                      # the gap is still there


# ── dossier, graph, reproducibility ──────────────────────────────────────────

def _dossier(tmp_path):
    a = SC.run_scenario(SC.SCENARIOS[0], ROOT, tmp_path)["assessment"]
    return a, DS.build(a, reproduce=["cmd"], toolchain={})


def test_dossier_verifies_against_a_rebuild_and_detects_an_edit(tmp_path):
    a, d = _dossier(tmp_path / "1")
    again = SC.run_scenario(SC.SCENARIOS[0], ROOT, tmp_path / "2")["assessment"]
    assert DS.verify(d, again)["ok"]
    d2 = json.loads(json.dumps(d))
    d2["assessment"]["readiness"]["state"] = "READY_FOR_ENGINEERING_REVIEW"
    d2["results"]["tests"]["t_alu_sim"] = "PASS"
    d2["closure"]["open_gaps"] = []
    assert not DS.verify(d2, again)["ok"]
    md = DS.markdown(d)
    assert "It is not tapeout" in md and "never averaged" in md


def test_readiness_facts_go_into_the_existing_graph(tmp_path):
    a = SC.run_scenario(next(x for x in SC.SCENARIOS if x["id"] == "S14"), ROOT, tmp_path)["assessment"]
    g = GraphStore()
    out = RG.export(g, a, INS["requirements"], "https://example.invalid/repo", "phase18/requirements.json")
    assert out["requirements"] == 9 and out["gaps"] >= 1
    assert g.of_kind("Waiver") and g.of_kind("ReadinessAssessment")
    for k in ("REQUIREMENT_DEFINES_OBJECTIVE", "WAIVER_EXEMPTS_OBJECTIVE", "ASSESSMENT_EVALUATES_REQUIREMENT",
              "PROPERTY_VERIFIES_OBJECTIVE", "EXECUTION_PRODUCES_COVERAGE", "COVERAGE_SUPPORTS_OBJECTIVE"):
        assert k in SCH.EDGE_KINDS


# ── mutation (generation only; execution needs the tools) ────────────────────

def test_mutants_are_generated_from_the_existing_operators_and_sampled_by_operator():
    paths = INS["catalog"]["design"]["sources"]
    files = {p: (ROOT / p).read_text(encoding="utf-8") for p in paths}
    ms = MT.generate(files, paths)
    assert len(ms) > 100 and len({m["mutant_id"] for m in ms}) == len(ms)
    assert all(m["text"] != files[m["path"]] for m in ms)
    pick = MT.sample(ms, 6, 18)
    assert pick == MT.sample(ms, 6, 18)
    assert max(sum(1 for m in pick if m["module"] == mod) for mod in {m["module"] for m in pick}) <= 6


def test_mutation_refuses_to_write_inside_the_checkout(tmp_path):
    with pytest.raises(ValueError):
        MT.run([], ROOT, INS["catalog"], ROOT / "tmp_mutation")


def test_mutation_score_excludes_invalid_and_equivalent():
    rows = [{"mutant_id": str(i), "class": c} for i, c in enumerate(
        ["VALID_AND_KILLED", "VALID_AND_KILLED", "VALID_AND_SURVIVED", "INVALID_MUTANT",
         "EQUIVALENT_OR_POTENTIALLY_EQUIVALENT", "EXECUTION_INCOMPLETE"])]
    s = MT.score(rows)
    assert (s["valid"], s["killed"], s["score"]) == (3, 2, round(2 / 3, 4))
    assert s["excluded"]["INVALID_MUTANT"] == ["3"]
    assert MT.classify({"t": {"outcome": "fail"}}, False, None) == "INVALID_MUTANT"
    assert MT.classify({"t": {"outcome": "pass"}}, True, {"verdict": "EQUIVALENT"}) == \
        "EQUIVALENT_OR_POTENTIALLY_EQUIVALENT"


def test_verilator_absolute_paths_and_parameter_suffixes_are_normalised():
    pts = [{"file": "/abs/checkout/phase15/rtl/mc_fifo.sv", "module": "mc_fifo__W1c"},
           {"file": "phase15/sim/tb_mc_fifo.sv", "module": "tb_mc_fifo"}, {"file": "/x/y.sv", "module": "q__Z"}]
    CV.normalize_points(pts, ["phase15/rtl/mc_fifo.sv"], ["mc_fifo", "tb_mc_fifo"])
    assert pts[0]["file"] == "phase15/rtl/mc_fifo.sv" and pts[0]["module"] == "mc_fifo"
    assert pts[0]["variant"] == "mc_fifo__W1c" and pts[0]["raw_file"].startswith("/abs/")
    assert pts[2]["file"] == "/x/y.sv" and pts[2]["module"] == "q__Z"      # unknown: kept raw


def test_a_mutation_run_of_other_design_bytes_does_not_count(tmp_path):
    s = next(x for x in SC.SCENARIOS if x["id"] == "S20")
    out = SC.run_scenario(s, ROOT, tmp_path)
    assert {g["gate_id"]: g["outcome"] for g in out["assessment"]["gates"]}["G14-mutation"] == "PASS"
    ctx = out["ctx"]
    m = dict(ctx["mutation"], design_sources=dict(ctx["mutation"]["design_sources"],
                                                  **{"phase15/rtl/mc_alu.sv": "0" * 64}))
    from ava_graph.readiness import assess as AS
    a = AS.assess(repo=ctx["repo"], catalog=ctx["catalog"], requirements=ctx["requirements"], policy=ctx["policy"],
                  evidence=ctx["idx"], waivers={}, as_of=SC.AS_OF, mutation=m)
    assert {g["gate_id"]: g["outcome"] for g in a["gates"]}["G14-mutation"] == "INCOMPLETE"
