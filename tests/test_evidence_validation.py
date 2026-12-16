"""B. Evidence validation: missing, modified, contradictory and unsupported evidence."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import make_repo, make_run, needs_git, reseal  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_evidence import validate as v  # noqa: E402
from ava_evidence.store import EvidenceStore  # noqa: E402


@pytest.fixture
def run(tmp_path):
    if not __import__("shutil").which("git"):
        pytest.skip("git not installed")
    return make_run(tmp_path, repo=make_repo(tmp_path))


def _with_exec(rec, **kw):
    return reseal({**rec, "execution": {**rec["execution"], **kw}})


def test_valid_evidence_is_complete(run):
    rec, work = run
    res = v.validate(rec, base_dir=work)
    assert res.state == v.COMPLETE
    assert not res.codes("missing") and not res.codes("invalid")


def test_missing_artifact_file_is_incomplete_not_invalid(run):
    rec, work = run
    (work / "out.txt").unlink()
    res = v.validate(rec, base_dir=work)
    assert res.state == v.INCOMPLETE
    assert "missing:artifact_file:out.txt" in res.codes("missing")
    assert res.integrity == "incomplete"


def test_missing_optional_log_file_changes_nothing(run):
    rec, work = run
    for p in (work / ".evidence_logs").rglob("stdout.txt"):
        p.unlink()
    assert v.validate(rec, base_dir=work).state == v.COMPLETE


def test_activity_needs_its_artifact_roles(run):
    rec, _ = run
    no_outputs = reseal({**rec, "artifacts": [a for a in rec["artifacts"] if a["role"] != "output"]})
    assert "missing:artifacts.output" in v.validate(no_outputs).codes("missing")
    no_rtl = reseal({**rec, "artifacts": [a for a in rec["artifacts"] if a["role"] != "source"]})
    assert "missing:artifacts.source" in v.validate(no_rtl).codes("missing")


def test_unhashed_required_artifact_is_missing(run):
    rec, _ = run
    arts = [dict(a, sha256=None) if a["path"] == "out.txt" else a for a in rec["artifacts"]]
    res = v.validate(reseal({**rec, "artifacts": arts}))
    assert res.state == v.INCOMPLETE and "missing:artifact_hash:out.txt" in res.codes()


def test_modified_artifact_is_invalid(run):
    rec, work = run
    (work / "out.txt").write_text("HELLO\nseed=8\n", encoding="utf-8")
    res = v.validate(rec, base_dir=work)
    assert res.state == v.INVALID and "invalid:artifact_modified:out.txt" in res.codes()


def test_outcome_contradicting_exit_status(run):
    rec, _ = run
    res = v.validate(_with_exec(rec, exit_status=1))
    assert res.state == v.CONTRADICTORY and "contradiction:outcome_vs_exit" in res.codes()


def test_observations_that_disagree_are_contradictory(run):
    rec, _ = run
    res = v.validate(_with_exec(rec, observations=[{"source": "bug_report", "result": "fail"}]))
    assert res.state == v.CONTRADICTORY
    assert "contradiction:observation:bug_report" in res.codes()


def test_one_path_two_hashes_is_contradictory(run):
    rec, _ = run
    dup = dict(next(a for a in rec["artifacts"] if a["path"] == "out.txt"), sha256="1" * 64)
    res = v.validate(reseal({**rec, "artifacts": rec["artifacts"] + [dup]}))
    assert "contradiction:artifact:out.txt" in res.codes()


def test_independent_tool_check_disagreeing_is_contradictory(run):
    rec, _ = run
    chk = {"kind": "tool", "checker": "spike", "result": "fail"}
    res = v.validate(reseal({**rec, "independent_checks": [chk]}))
    assert res.state == v.CONTRADICTORY


def test_ai_opinion_disagreeing_is_only_a_warning(run):
    rec, _ = run
    chk = {"kind": "ai", "checker": "llm-reviewer", "result": "fail"}
    res = v.validate(reseal({**rec, "independent_checks": [chk]}))
    assert res.state == v.COMPLETE and "contradiction:independent_check" in res.codes("warning")


def test_success_claim_without_execution_evidence_is_unverified(tmp_path):
    rec = m.new_record(activity="replay", test_id="x")
    rec = m.add_claim(rec, "pass", by="user", note="it worked on my machine")
    res = v.validate(rec)
    assert res.state in (v.UNVERIFIED, v.INCOMPLETE)
    assert "unsupported:claim" in res.codes("unsupported")
    assert res.state == v.UNVERIFIED


def test_declared_outcome_without_observed_exit_is_unverified(run):
    rec, _ = run
    assert v.validate(_with_exec(rec, observed_by="declared")).state == v.UNVERIFIED
    assert v.validate(_with_exec(rec, exit_status=None, observed_by=None)).state == v.UNVERIFIED


def test_claim_contradicting_observed_outcome(tmp_path):
    rec, _ = make_run(tmp_path, exit_code=1)
    res = v.validate(m.add_claim(rec, "pass", by="user"))
    assert res.state == v.CONTRADICTORY and "contradiction:claim" in res.codes()


def test_profiles_decide_what_is_required(run):
    rec, _ = run
    replay = reseal({**rec, "activity": "replay", "seed": None})
    assert "missing:seed" not in v.validate(replay).codes()
    sim = reseal({**rec, "seed": None})
    assert "missing:seed" in v.validate(sim).codes("missing")
    report = reseal({**rec, "activity": "report"})
    assert "missing:evidence_refs" in v.validate(report).codes("missing")
    assert v.validate(reseal({**rec, "activity": "dance"})).state == v.INVALID


def test_evidence_references_are_resolved(tmp_path, run):
    rec, _ = run
    store = EvidenceStore(tmp_path / "s")
    store.put(rec)
    report = m.new_record(activity="report", test_id="weekly")
    report["evidence_refs"] = [{"execution_id": rec["execution_id"],
                                "record_digest": rec["record_digest"]},
                               {"execution_id": "not-in-store-0001"}]
    res = v.validate(m.seal(report), lookup=store.get)
    assert "missing:evidence_ref:not-in-store-0001" in res.codes("missing")
    report["evidence_refs"][1] = {"execution_id": rec["execution_id"], "record_digest": "0" * 64}
    res = v.validate(m.seal(report), lookup=store.get)
    assert any(c.startswith("invalid:evidence_ref:") for c in res.codes("invalid"))


def test_invalid_outranks_contradiction(run):
    rec, _ = run
    both = reseal({**rec, "seed": -1,
                   "execution": {**rec["execution"], "exit_status": 1}})
    res = v.validate(both)
    assert res.state == v.INVALID
    assert res.codes("contradiction")             # still reported


@pytest.mark.parametrize("garbage", [None, [], "x", 3])
def test_non_object_records_are_invalid(garbage):
    assert v.validate(garbage).state == v.INVALID


def test_unknown_schema_is_invalid(run):
    rec, _ = run
    assert v.validate(reseal({**rec, "schema": "ava-evidence/9.0"})).state == v.INVALID
    assert v.validate(reseal({k: x for k, x in rec.items() if k != "schema"})).state == v.INVALID


def test_directed_simulation_needs_no_seed(tmp_path):
    rec, work = make_run(tmp_path, seed=None)
    assert "missing:seed" in v.validate(rec, base_dir=work).codes("missing")
    cfg = {**rec["test"]["config"], "directed": True}
    rec2 = reseal({**rec, "test": {**rec["test"], "config": cfg,
                                    "config_sha256": m.config_digest(cfg)}})
    res = v.validate(rec2, base_dir=work)
    assert "missing:seed" not in res.codes("missing")
    assert "info:seed_not_applicable" in res.codes("info")
