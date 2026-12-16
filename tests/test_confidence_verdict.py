"""The confidence band never claims more than the run did.

Before this, a run that could not verify (exit 3) with ten clean commits scored
1.0 VERIFIED, because the score read only the mismatch rate and never the
verdict -- and the README called VERIFIED "Ready for sign-off".
"""
import json

import pytest

from AGENT_H import confidence_scorer as cs
from AGENT_H.confidence_scorer import ConfidenceScorer, apply_verdict, verdict_of

import ava_patched


def _score(tmp_path, manifest, verdict=None):
    return ConfidenceScorer(tmp_path, manifest, verdict).compute()


def _clean_reports(run_dir):
    """Two more clean sources, so three are active with the mismatch rate."""
    (run_dir / "intent_report.json").write_text(
        json.dumps({"specs_run": 4, "total_violations": 0}), encoding="utf-8")
    (run_dir / "cdc_report.json").write_text(
        json.dumps({"paths": []}), encoding="utf-8")


CLEAN = {"total_commits": 10, "total_mismatches": 0}


# ── the four cases from the audit probe ────────────────────────────────────

def test_incomplete_run_is_never_verified(tmp_path):
    _clean_reports(tmp_path)
    r = _score(tmp_path, {"status": "incomplete", "metrics": dict(CLEAN)})
    assert r["evidence_band"] == "VERIFIED"      # the evidence alone is clean
    assert r["band"] == cs.BAND_INCOMPLETE       # but the run could not verify
    assert r["verdict"] == "incomplete"


def test_one_clean_source_is_insufficient(tmp_path):
    r = _score(tmp_path, {"metrics": dict(CLEAN)})
    assert r["active_sources"] == 1
    assert r["evidence_band"] == "VERIFIED"
    assert r["band"] == cs.BAND_INSUFFICIENT


def test_no_commits_means_no_mismatch_source(tmp_path):
    r = _score(tmp_path, {"metrics": {}})
    mm = next(s for s in r["sources"] if s["name"] == "mismatch_rate")
    assert mm["active"] is False
    assert r["active_sources"] == 0
    assert r["band"] == cs.BAND_INSUFFICIENT


def test_bad_news_stands_on_thin_evidence(tmp_path):
    r = _score(tmp_path, {"metrics": {"total_commits": 10, "total_mismatches": 1}})
    assert r["band"] == "CRITICAL"


# ── verdict and evidence caps ──────────────────────────────────────────────

def test_failed_run_is_critical_whatever_the_evidence(tmp_path):
    _clean_reports(tmp_path)
    r = _score(tmp_path, {"status": "failed", "metrics": dict(CLEAN)})
    assert r["evidence_band"] == "VERIFIED"
    assert r["band"] == "CRITICAL"


def _equiv_report(run_dir):
    """Formal and equivalence evidence, so active sources carry over half the weight."""
    (run_dir / "equiv_report.json").write_text(
        json.dumps({"combinational_result": "PASS", "sequential_result": "PASS",
                    "bmc_depth_achieved": 20}), encoding="utf-8")


def test_completed_run_with_enough_clean_evidence_keeps_its_band(tmp_path):
    _clean_reports(tmp_path)
    _equiv_report(tmp_path)
    r = _score(tmp_path, {"status": "completed", "metrics": dict(CLEAN)})
    assert r["active_sources"] == 5
    assert r["band"] == r["evidence_band"] == "VERIFIED"
    assert r["cap_reason"] is None


def test_three_clean_sources_on_too_little_weight_are_insufficient(tmp_path):
    # mismatch 0.25 + intent 0.15 + cdc 0.05 = 0.45 of 1.10 (#161).
    _clean_reports(tmp_path)
    r = _score(tmp_path, {"status": "completed", "metrics": dict(CLEAN)})
    assert r["active_sources"] == 3
    assert r["evidence_band"] == "VERIFIED"
    assert r["band"] == cs.BAND_INSUFFICIENT
    assert "of the weight" in r["cap_reason"]


def test_a_skipped_report_is_not_a_source(tmp_path):
    (tmp_path / "cdc_report.json").write_text(
        json.dumps({"status": "skipped", "reason": "no cdc_trace", "pass": True}),
        encoding="utf-8")
    r = _score(tmp_path, {"metrics": dict(CLEAN)})
    cdc = next(s for s in r["sources"] if s["name"] == "cdc_clean")
    assert cdc["active"] is False
    assert cdc["detail"] == "skipped: no cdc_trace"


def test_explicit_verdict_overrides_the_manifest(tmp_path):
    _clean_reports(tmp_path)
    r = _score(tmp_path, {"status": "completed", "metrics": dict(CLEAN)},
               verdict="incomplete")
    assert r["band"] == cs.BAND_INCOMPLETE


@pytest.mark.parametrize("status,verdict", [
    ("completed", "completed"), ("passed", "completed"), ("failed", "failed"),
    ("incomplete", "incomplete"), ("timeout", "incomplete"),
    ("infra_error", "incomplete"), ("running_extended", None), ("", None),
])
def test_verdict_of_manifest_status(status, verdict):
    assert verdict_of({"status": status}) == verdict


def test_apply_verdict_recaps_from_the_evidence_band():
    r = {"score": 0.95, "band": "VERIFIED", "evidence_band": "VERIFIED",
         "active_sources": 5}
    once = apply_verdict(r, "incomplete")
    assert once["band"] == cs.BAND_INCOMPLETE
    again = apply_verdict(once, "completed")         # re-cap, not stack
    assert again["band"] == "VERIFIED"
    assert apply_verdict(again, "completed") == again


def test_apply_verdict_on_a_report_without_evidence_band():
    r = apply_verdict({"score": 0.5, "band": "MEDIUM"}, "completed")
    assert r["band"] == "MEDIUM" and r["evidence_band"] == "MEDIUM"
    assert apply_verdict({"score": 0.5, "band": "MEDIUM"}, "failed")["band"] == "CRITICAL"


def test_run_from_manifest_records_the_capped_band(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _clean_reports(run_dir)
    mpath = run_dir / "run_manifest.json"
    mpath.write_text(json.dumps({
        "run_id": "r1", "run_dir": str(run_dir), "status": "incomplete",
        "metrics": dict(CLEAN)}), encoding="utf-8")
    assert cs.run_from_manifest(mpath) == 0
    m = json.loads(mpath.read_text(encoding="utf-8"))
    assert m["metrics"]["confidence_band"] == cs.BAND_INCOMPLETE


# ── the orchestrator caps with the run's final verdict ─────────────────────

def _extended(tmp_path, results):
    ava = ava_patched.AVA(enable_llm=False, timeout=30, target_coverage=90.0,
                          run_base_dir=str(tmp_path / "d"), enable_database=False)
    ava.rtl_sources = ["module m; endmodule"]
    run_dir = tmp_path / "ext"
    run_dir.mkdir()
    reports = ava._run_extended_pipeline(
        run_dir, results, ava_patched.SemanticMap(dut_module="riscv_core"))
    return run_dir, reports


@pytest.mark.skipif(ava_patched._confidence is None, reason="confidence scorer not importable")
def test_orchestrator_band_is_incomplete_when_the_run_is(tmp_path):
    results = ava_patched.VerificationResult(metadata={"unobserved": ["rtl"]})
    run_dir, reports = _extended(tmp_path, results)
    assert ava_patched.verdict_from_reports(reports, results.bugs) == "incomplete"
    assert reports["confidence"]["band"] == cs.BAND_INCOMPLETE
    on_disk = json.loads((run_dir / "confidence_report.json").read_text(encoding="utf-8"))
    assert on_disk["band"] == cs.BAND_INCOMPLETE and on_disk["verdict"] == "incomplete"


@pytest.mark.skipif(ava_patched._confidence is None, reason="confidence scorer not importable")
def test_orchestrator_band_is_critical_when_the_run_failed(tmp_path):
    results = ava_patched.VerificationResult(
        bugs=[{"severity": "critical", "kind": "pc_mismatch"}])
    _, reports = _extended(tmp_path, results)
    assert reports["confidence"]["band"] == "CRITICAL"
