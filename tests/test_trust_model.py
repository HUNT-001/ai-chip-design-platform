"""C. Trust model: categorical assessments, and attempts to manufacture VERIFIED."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import make_ref_run, make_repo, make_run, reseal  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_evidence import repro  # noqa: E402
from ava_evidence import trust as t  # noqa: E402
from ava_evidence.store import EvidenceStore  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
SPIKE = {"name": "spike", "version": "1.1.1-dev"}
# The producing run's own tool must be re-measurable by the reproduction
# attempt on this machine, so a real executable stands in for the simulator.
VERILATOR = m.tool_version("git")


@pytest.fixture
def env(tmp_path):
    repo = make_repo(tmp_path)
    store = EvidenceStore(tmp_path / "store")
    return tmp_path, repo, store


def _reproduced(tmp, repo, store, rec, work):
    """Package and re-run ``rec``; the attempt lands in ``store``."""
    store.put(rec)
    pkg = tmp / f"pkg-{rec['execution_id']}"
    assert repro.build_package(rec, work, pkg)["status"] == "READY"
    res = repro.reproduce(pkg, tmp / f"att-{rec['execution_id']}", repo=repo, store=store,
                          confirm=True)
    assert res["ran"], res
    return res


def _independent(tmp, repo, store, outcome_code=0):
    # a different program (Day 12: the same program under another tool name is not independent)
    other, _ = make_ref_run(tmp, repo=repo, producer_tool=SPIKE, exit_code=outcome_code)
    store.put(other)
    return {"kind": "tool", "checker": "spike", "execution_id": other["execution_id"]}


def _verified(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    rec = reseal({**rec, "independent_checks": [_independent(tmp, repo, store)]})
    _reproduced(tmp, repo, store, rec, work)
    return rec, work


def test_pass_with_complete_intact_evidence_is_only_supported(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.SUPPORTED and a.execution_outcome == "PASSED"
    assert a.reproducibility == "READY" and a.independent_verification == "NONE"


def test_full_evidence_chain_reaches_verified(env):
    rec, work = _verified(env)
    a = t.assess(rec, base_dir=work, store=env[2])
    assert a.overall == t.VERIFIED, a.to_dict()
    assert (a.reproducibility, a.independent_verification, a.evidence_integrity) == \
        ("SUCCEEDED", "CONFIRMED", "INTACT")


def test_verified_needs_files_rehashed(env):
    rec, _ = _verified(env)
    a = t.assess(rec, store=env[2])                 # no base_dir: integrity unchecked
    assert a.overall == t.SUPPORTED and a.evidence_integrity == "UNCHECKED"


def test_pass_with_incomplete_evidence(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    (work / "out.txt").unlink()
    assert t.assess(rec, base_dir=work, store=store).overall == t.INCOMPLETE


def test_pass_with_invalid_evidence(env):
    rec, work = _verified(env)
    (work / "in.txt").write_text("tampered\n", encoding="utf-8")
    a = t.assess(rec, base_dir=work, store=env[2])
    assert a.overall == t.INVALID and a.evidence_integrity == "BROKEN"


def test_failed_run(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, exit_code=1)
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.FAILED and a.execution_outcome == "FAILED"


def test_missing_provenance(env):
    tmp, _, store = env
    rec, work = make_run(tmp, repo=None)                  # no source commit
    assert t.assess(rec, base_dir=work, store=store).overall == t.INCOMPLETE
    blind = reseal({**rec, "execution": {**rec["execution"], "exit_status": None,
                                          "observed_by": None}})
    assert t.assess(blind, base_dir=work, store=store).overall == t.UNVERIFIED


def test_contradictory_evidence(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    rec = reseal({**rec, "independent_checks": [_independent(tmp, repo, store, outcome_code=1)]})
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.CONTRADICTORY and a.independent_verification == "DISPUTED"


@pytest.mark.parametrize("target", [t.VERIFIED])
def test_unsupported_verified_transition_is_refused(env, target):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    supported = t.assess(rec, base_dir=work, store=store)
    with pytest.raises(t.TrustViolation):
        t.transition(t.SUPPORTED, target, supported)
    failed = t.assess(make_run(tmp, repo=repo, exit_code=1)[0], store=store)
    for up in (t.SUPPORTED, t.VERIFIED):
        with pytest.raises(t.TrustViolation):
            t.transition(t.FAILED, up, failed)
    assert t.transition(t.SUPPORTED, t.UNVERIFIED, supported) == t.UNVERIFIED  # downgrade ok


def test_verified_record_can_be_downgraded(env):
    rec, work = _verified(env)
    a = t.assess(rec, base_dir=work, store=env[2])
    assert t.transition(t.VERIFIED, t.SUPPORTED, a) == t.SUPPORTED


# ── adversarial: each of these tries to get VERIFIED without the evidence ────

def test_ai_report_is_not_independent(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    rec = reseal({**rec, "independent_checks": [
        {"kind": "ai", "checker": "gpt-reviewer", "result": "pass", "evidence": "report.md"}]})
    _reproduced(tmp, repo, store, rec, work)
    a = t.assess(rec, base_dir=work, store=store)
    assert a.independent_verification == "AI_ONLY" and a.overall == t.SUPPORTED


def test_self_check_is_not_independent(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    same_tool, _ = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    store.put(same_tool)
    for chk in ({"kind": "tool", "checker": "x", "execution_id": same_tool["execution_id"]},
                {"kind": "tool", "checker": "x", "execution_id": rec["execution_id"]},
                {"kind": "human", "checker": rec["producer"], "result": "pass", "evidence": "e"},
                {"kind": "human", "checker": "me", "independent": False, "result": "pass",
                 "evidence": "e"}):
        r2 = reseal({**rec, "independent_checks": [chk]})
        store_r = t.assess(r2, base_dir=work, store=store)
        assert store_r.independent_verification in ("NOT_INDEPENDENT", "NONE"), chk
        assert store_r.overall != t.VERIFIED


def test_check_citing_missing_or_incomplete_record_does_not_count(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    weak, _ = make_run(tmp, repo=None, producer_tool=SPIKE)       # no commit: INCOMPLETE
    store.put(weak)
    for eid in ("nowhere-000001", weak["execution_id"]):
        r2 = reseal({**rec, "independent_checks": [{"kind": "tool", "checker": "spike",
                                                    "execution_id": eid}]})
        assert t.assess(r2, base_dir=work, store=store).independent_verification == "NONE"


def test_labels_and_bands_carry_no_weight(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    rec = reseal({**rec, "trust": "VERIFIED", "confidence": {"band": "VERIFIED", "score": 1.0}})
    rec = m.add_claim(rec, "pass", by="user", kind="declared", note="VERIFIED")
    assert t.assess(rec, base_dir=work, store=store).overall == t.SUPPORTED


def test_declared_exit_cannot_be_verified_by_anything(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    rec = reseal({**rec, "execution": {**rec["execution"], "observed_by": "declared"},
                  "independent_checks": [_independent(tmp, repo, store)]})
    assert t.assess(rec, base_dir=work, store=store).overall == t.UNVERIFIED


def test_forged_reproduction_attempts_do_not_count(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    store.put(rec)
    twin, _ = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    forged = [
        {**twin, "reproduction": {"of": rec["execution_id"], "of_digest": "0" * 64}},
        {**twin, "execution_id": "forged-seed-01", "seed": 99,
         "reproduction": {"of": rec["execution_id"], "of_digest": rec["record_digest"]}},
    ]
    for f in forged:
        store.put(reseal(f))
    assert repro.reproduction_status(rec, store) == "ATTEMPTED"
    assert t.assess(rec, base_dir=work, store=store).overall == t.SUPPORTED


def test_attempt_that_disagrees_makes_the_record_contradictory(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    store.put(rec)
    bad = json.loads(m.dumps(rec))
    bad.update(execution_id="attempt-fails-1",
               reproduction={"of": rec["execution_id"], "of_digest": rec["record_digest"]})
    bad["execution"].update(exit_status=1, outcome="fail")
    store.put(reseal(bad))
    assert repro.reproduction_status(rec, store) == "FAILED"
    assert t.assess(rec, base_dir=work, store=store).overall == t.CONTRADICTORY


def test_resealed_forgery_is_a_documented_limit(env):
    """A hash proves integrity against a reference, not authorship: someone
    who can rewrite a record can reseal it.  What catches the forgery is an
    independent re-run, which observes the real outcome."""
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, exit_code=1, producer_tool=VERILATOR)
    forged = json.loads(m.dumps(rec))
    forged["execution"].update(exit_status=0, outcome="pass")
    forged = reseal(forged)
    assert t.assess(forged, base_dir=work, store=store).overall == t.SUPPORTED   # undetected
    store.put(forged)
    pkg = tmp / "pkg-forged"
    repro.build_package(forged, work, pkg)
    res = repro.reproduce(pkg, tmp / "att-forged", repo=repo, store=store, confirm=True)
    assert res["comparison"] == "mismatch"
    assert t.assess(forged, base_dir=work, store=store).overall == t.CONTRADICTORY  # caught


def test_assessment_is_categorical(env):
    rec, work = _verified(env)
    d = t.assess(rec, base_dir=work, store=env[2]).to_dict()

    def floats(x):
        if isinstance(x, float):
            yield x
        elif isinstance(x, dict):
            for y in x.values():
                yield from floats(y)
        elif isinstance(x, list):
            for y in x:
                yield from floats(y)
    assert not list(floats(d))
    assert "design correctness" in d["not_claimed"]


def test_missing_files_mean_not_reproduction_ready(tmp_path):
    repo = make_repo(tmp_path)
    rec, work = make_run(tmp_path, repo=repo)
    assert t.assess(rec, base_dir=work).reproducibility == "READY"
    (work / "in.txt").unlink()
    a = t.assess(rec, base_dir=work)
    assert a.reproducibility == "NOT_VERIFIED" and a.overall == t.INCOMPLETE
