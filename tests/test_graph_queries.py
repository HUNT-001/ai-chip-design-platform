"""Verification graph: multi-hop queries and the root-cause report.

Each scenario is built from real sealed records (see graph_helpers).  The
checks are on what the graph may and may not conclude, not only on shapes.
"""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import graph_helpers as H  # noqa: E402
from evidence_helpers import HAVE_GIT  # noqa: E402

from ava_graph import queries as Q, rootcause as R, schema as S  # noqa: E402

pytestmark = pytest.mark.skipif(not HAVE_GIT, reason="git not installed")


def _fail(g, rec):
    x = g.find("Execution", id=rec["execution_id"])
    return g.inn(x, "FAILURE_OCCURS_IN_EXECUTION")[0]


def _verdict(rc, q):
    return rc["11_ranking_method"]["verdict"][q]


@pytest.fixture
def scen(tmp_path):
    return H.scenario(tmp_path)


# ── Q1 failure to RTL ───────────────────────────────────────────────────
def test_trace_separates_confirmed_from_missing(scen):
    g, _, runs, c = scen
    t = Q.trace_failure_to_rtl(g, _fail(g, runs["bad"][0]))
    assert t["confirmed"]["execution"]["outcome"] == "fail"
    assert t["confirmed"]["revision"]["sha"] == c["c2"]
    assert t["inferred"] in ({}, [], None) or not t["inferred"].get("modules")
    assert any("no module link" in m for m in t["missing"])
    assert t["authority"] == "FAILED"


def test_an_inferred_module_link_is_reported_as_inferred(scen):
    g, _, runs, _ = scen
    f = _fail(g, runs["bad"][0])
    alu = g.find("Module", repo=H.REPO_URL, path="rtl/alu.sv", name="alu")
    g.upsert_edge("FAILURE_AFFECTS_MODULE", f, alu, strength=S.INFERRED,
                  provenance=["annotation:test@1"], props={"basis": "mul executes in alu"})
    t = Q.trace_failure_to_rtl(g, f)
    text = repr(t["inferred"])
    assert "alu" in text and "inferred" in text
    assert "alu" not in repr(t["confirmed"].get("modules", ""))


def test_an_injected_fault_is_named_as_the_origin(tmp_path):
    repo = H.make_repo(tmp_path)
    H.commit_alu_change(repo)
    inj = H.run(tmp_path, repo, name="inj", config={"isa": "rv32imc", "mutation": "extra_write"})
    g = H.build(repo, [inj])
    f = _fail(g, inj[0])
    assert "injected" in repr(Q.trace_failure_to_rtl(g, f)).lower()
    rc = R.report(g, f)
    v = _verdict(rc, "why_it_fails")
    assert v["established"] and "injected trace fault" in v["leading"][0]
    assert not _verdict(rc, "why_it_changed")["established"]


# ── Q2 regression ───────────────────────────────────────────────────────
def test_regression_finds_the_passing_baseline_and_the_commit(scen):
    g, _, runs, c = scen
    r = Q.investigate_regression(g, _fail(g, runs["bad"][0]))
    assert r["status"] == "compared"
    assert r["baseline"]["execution_id"] == runs["good"][0]["execution_id"]
    top = r["candidate_causes"][0]
    assert top["commit"]["sha"] == c["c2"]
    assert top["criteria"][0]["criterion"].startswith("C1")
    assert top["criteria"][0]["files"] == ["rtl/alu.sv"]
    assert "not a proven cause" in r["note"]


def test_regression_with_no_earlier_good_run_says_so(tmp_path):
    repo = H.make_repo(tmp_path)
    H.commit_alu_change(repo)
    bad = H.run(tmp_path, repo, name="bad")
    g = H.build(repo, [bad])
    r = Q.investigate_regression(g, _fail(g, bad[0]))
    assert r["status"] == "no_baseline" and not r.get("candidate_causes")
    rc = R.report(g, _fail(g, bad[0]))
    assert not _verdict(rc, "why_it_changed")["established"]


# ── root cause ──────────────────────────────────────────────────────────
def test_root_cause_report_has_the_twelve_parts_and_no_percentages(scen):
    g, _, runs, _ = scen
    rc = R.report(g, _fail(g, runs["bad"][0]))
    parts = [k for k in rc if k[0].isdigit()]
    assert len(parts) == 12 and parts[0].startswith("1_") and parts[-1].startswith("12_")
    assert "%" not in repr(rc)


def test_one_clean_commit_hypothesis_is_the_best_supported_not_a_proof(scen):
    g, _, runs, c = scen
    v = _verdict(R.report(g, _fail(g, runs["bad"][0])), "why_it_changed")
    assert v["established"]
    assert c["c2"][:12] in v["leading"][0]
    assert "not a proof" in v["why"]


def test_a_contradicting_run_stops_the_commit_being_established(tmp_path):
    repo = H.make_repo(tmp_path)
    good = H.run(tmp_path, repo, name="good")
    H.commit_alu_change(repo)
    bad = H.run(tmp_path, repo, name="bad")
    # the same test and setup, at the same commit, passed
    odd = H.run(tmp_path, repo, name="odd", alu=H.ALU_1)
    g = H.build(repo, [good, bad, odd])
    rc = R.report(g, _fail(g, bad[0]))
    assert any(x.get("execution") == odd[0]["execution_id"] for x in rc["8_contradictory_evidence"])
    assert not _verdict(rc, "why_it_changed")["established"]


def test_two_equal_explanations_are_not_resolved_by_guessing(tmp_path):
    repo = H.make_repo(tmp_path)
    good = H.run(tmp_path, repo, name="good")
    H.commit_alu_change(repo)
    bad = H.run(tmp_path, repo, name="bad", fail="bug_report_mem.json")   # its inputs differ too
    g = H.build(repo, [good, bad])
    v = _verdict(R.report(g, _fail(g, bad[0])), "why_it_changed")
    assert not v["established"] and "equal on the evidence" in v["why"]
    assert len(v["leading"]) == 2


@pytest.mark.parametrize("authority", ["INCOMPLETE", "UNVERIFIED", "CONTRADICTORY"])
def test_weak_source_records_never_give_an_established_cause(authority):
    h = {"kind": "commit", "statement": "s", "rests_on": "derived", "support": [{"fact": "f"}],
         "contradictions": [], "rank": 1, "distance": 0}
    assert not R._verdict([h], authority)["established"]
    assert R._verdict([h], "SUPPORTED")["established"]


def test_the_report_is_deterministic(scen):
    g, _, runs, _ = scen
    f = _fail(g, runs["bad"][0])
    assert R.report(g, f) == R.report(g, f)


# ── Q3, Q5, commit impact, evidence ─────────────────────────────────────
def test_failures_with_the_same_signature_correlate_as_the_same_bug(tmp_path):
    repo = H.make_repo(tmp_path)
    H.commit_alu_change(repo)
    a = H.run(tmp_path, repo, name="a")
    b = H.run(tmp_path, repo, name="b", test_id="t-other")
    g = H.build(repo, [a, b])
    r = Q.correlate_failures(g, [_fail(g, a[0]), _fail(g, b[0])])
    assert r["groups"]["same_bug"] and r["groups"]["same_commit"]
    assert r["groups"]["same_bug"][0]["strength"] == "derived"
    assert "causes" in r["note"]                 # correlation is not causation


def test_module_impact_walks_to_dependents(scen):
    g = scen[0]
    r = Q.module_impact(g, "alu", repo=H.REPO_URL)
    assert "core" in repr(r["dependents"])


def test_an_ambiguous_module_name_lists_the_choices(tmp_path):
    from ava_graph.ingest import rtl
    from ava_graph.store import GraphStore
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "alu.sv").write_text("module alu; endmodule\n", encoding="utf-8")
    g = GraphStore()
    rtl.ingest_rtl(g, "r", rtl.scan_tree(tmp_path))
    with pytest.raises(Q.QueryError, match="a/alu.sv"):
        Q.module_impact(g, "alu")
    assert Q.module_impact(g, "alu", path="b/alu.sv")


def test_commit_impact_finds_the_tests_that_read_the_changed_file(scen):
    g, _, _, c = scen
    r = Q.commit_impact(g, c["c2"])
    assert "alu" in repr(r["modules"])
    assert "t-add" in repr(r["tests_that_read_a_changed_file"])


def test_evidence_trace_lists_what_supports_the_assessment(scen):
    g, _, runs, _ = scen
    r = Q.evidence_trace(g, runs["bad"][0]["execution_id"])
    assert r["authority"] == "FAILED" and r["assessment"]["overall"] == "FAILED"
    report = [a for a in r["artifact_list"] if a["path"] == "bug_report.json"]
    assert report and report[0]["role"] == "output"


def test_a_budget_stops_a_traversal_that_is_too_large(scen):
    g, _, runs, _ = scen
    with pytest.raises(Q.QueryLimit):
        R.report(g, _fail(g, runs["bad"][0]), budget=Q.Budget(max_nodes=3))


def test_an_unknown_subject_is_a_query_error(scen):
    g = scen[0]
    with pytest.raises(Q.QueryError):
        Q.trace_failure_to_rtl(g, "Failure:" + "0" * 20)
    with pytest.raises(Q.QueryError):
        Q.commit_impact(g, "f" * 40)


def test_authority_is_the_weakest_source():
    assert Q.weakest_authority(["SUPPORTED", "INCOMPLETE"]) == "INCOMPLETE"
    assert Q.weakest_authority(["VERIFIED", "FAILED"]) == "FAILED"
    assert Q.weakest_authority([]) == "UNKNOWN"
