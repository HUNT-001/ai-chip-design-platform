"""Day 12: the three trust-model holes Day 11's E1 found (docs/day11/VOE_TRUST_AND_EVIDENCE_EVALUATION.md).

1. A human attestation nobody authenticates must not make a record VERIFIED.
2. An "independent" tool check must run a different program, not the same
   program under another tool name.
3. A record naming a commit the given repository doesn't contain must not be
   SUPPORTED.

Each case mirrors the E1 attack of the same name (research/day11/exp_trust.py).
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import make_repo, make_run, reseal  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_evidence import repro  # noqa: E402
from ava_evidence import trust as t  # noqa: E402
from ava_evidence import validate as v  # noqa: E402
from ava_evidence.store import EvidenceStore  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
SPIKE = {"name": "spike", "version": "1.1.1-dev"}
VERILATOR = m.tool_version("git")

# A second program that computes the same output as the stand-in tool, so a
# check by it is a genuinely different program (the honest control).
REF = ("import sys\n"
       "seed = int(sys.argv[1])\n"
       "text = open('in.txt', encoding='utf-8').read()\n"
       "with open('out.txt', 'w', encoding='utf-8', newline='\\n') as f:\n"
       "    f.write(text.upper() + 'seed=' + str(seed) + '\\n')\n")


@pytest.fixture
def env(tmp_path):
    repo = make_repo(tmp_path)
    store = EvidenceStore(tmp_path / "store")
    return tmp_path, repo, store


def _reproduce(tmp, repo, store, rec, work):
    store.put(rec)
    pkg = tmp / f"pkg-{rec['execution_id']}"
    assert repro.build_package(rec, work, pkg)["status"] == "READY"
    res = repro.reproduce(pkg, tmp / f"att-{rec['execution_id']}", repo=repo, store=store, confirm=True)
    assert res["ran"], res
    return res


def _ref_run(tmp, repo, seed=7, tool=SPIKE):
    work = tmp / f"ref-{m.new_execution_id()}"
    work.mkdir(parents=True)
    (work / "in.txt").write_text("hello\n", encoding="utf-8")
    (work / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    (work / "ref.py").write_text(REF, encoding="utf-8")
    rec = m.new_record(activity="simulation", test_id="t-upper", seed=seed, test_config={"isa": "rv32imc"})
    rec = m.run_and_record(rec, ["{python}", "ref.py", str(seed)], work, inputs=["in.txt", "ref.py"],
                           sources=["core.sv"], outputs=["out.txt"], repo=repo, tools=[tool])
    return rec


def _with_check(tmp, repo, store, check):
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    rec = reseal({**rec, "independent_checks": [check]})
    _reproduce(tmp, repo, store, rec, work)
    return rec, work


# ── 1. human attestation ────────────────────────────────────────────────────

def test_human_attestation_fabricated_is_not_verified(env):
    tmp, repo, store = env
    rec, work = _with_check(tmp, repo, store, {"kind": "human", "checker": "anyone",
                                               "evidence": "looked at it", "result": "pass"})
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.SUPPORTED, a.rule
    assert a.independent_verification == "NOT_INDEPENDENT"
    assert any("not authenticated" in r for r in a.reasons)


def test_human_attestation_that_disagrees_still_disputes(env):
    # a downgrade needs no authentication: a reviewer saying "fail" must still count
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, producer_tool=VERILATOR)
    rec = reseal({**rec, "independent_checks": [{"kind": "human", "checker": "reviewer",
                                                 "evidence": "waveform.png", "result": "fail"}]})
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.CONTRADICTORY


# ── 2. independent run that is the same program ─────────────────────────────

def test_independent_is_same_program_is_not_verified(env):
    tmp, repo, store = env
    other, _ = make_run(tmp, repo=repo, producer_tool={"name": "renamed", "version": "1"})
    store.put(other)
    rec, work = _with_check(tmp, repo, store, {"kind": "tool", "checker": "renamed",
                                               "execution_id": other["execution_id"]})
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.SUPPORTED, a.rule
    assert a.independent_verification == "NOT_INDEPENDENT"
    assert any("same program" in r for r in a.reasons)


def test_independent_check_by_a_different_program_still_verifies(env):
    # the honest control: without it, fix 2 could pass by refusing every check
    tmp, repo, store = env
    other = _ref_run(tmp, repo)
    store.put(other)
    rec, work = _with_check(tmp, repo, store, {"kind": "tool", "checker": "spike",
                                               "execution_id": other["execution_id"]})
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall == t.VERIFIED, (a.rule, a.reasons)
    assert a.independent_verification == "CONFIRMED"


def test_independent_check_without_a_recorded_command_does_not_confirm(env):
    tmp, repo, store = env
    other = _ref_run(tmp, repo)
    other = reseal({**other, "execution": {**other["execution"], "command": None}})
    store.put(other)
    rec, work = _with_check(tmp, repo, store, {"kind": "tool", "checker": "spike",
                                               "execution_id": other["execution_id"]})
    a = t.assess(rec, base_dir=work, store=store)
    assert a.overall != t.VERIFIED


def test_program_fingerprint_ignores_data_inputs_and_tool_names():
    base = {"execution": {"command": ["{python}", "gen.py", "7", "0"]},
            "artifacts": [{"role": "input", "path": "gen.py", "sha256": "a" * 64},
                          {"role": "input", "path": "in.txt", "sha256": "b" * 64}],
            "tools": [{"name": "verilator"}]}
    other = {**base, "tools": [{"name": "spike"}],
             "artifacts": [{"role": "input", "path": "gen.py", "sha256": "a" * 64},
                           {"role": "input", "path": "in.txt", "sha256": "c" * 64}]}
    assert t.program_fingerprint(base) == t.program_fingerprint(other)
    changed = {**base, "artifacts": [{"role": "input", "path": "gen.py", "sha256": "d" * 64}]}
    assert t.program_fingerprint(base) != t.program_fingerprint(changed)
    assert t.program_fingerprint({"execution": {"command": None}}) is None


# ── 3. commit that is not in the repository ─────────────────────────────────

def _fake_commit(rec):
    return reseal({**rec, "source": {**rec["source"], "commit": "0123456789abcdef" * 2 + "01234567"}})


def test_commit_not_in_repository_is_incomplete_when_repo_given(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    bad = _fake_commit(rec)
    a = t.assess(bad, base_dir={"run": work, "repo": repo}, store=store)
    assert a.overall == t.INCOMPLETE, a.rule
    assert "missing:source.commit_in_repository" in a.reasons


def test_real_commit_with_repo_given_stays_supported(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    a = t.assess(rec, base_dir={"run": work, "repo": repo}, store=store)
    assert a.overall == t.SUPPORTED, (a.rule, a.reasons)


def test_commit_unchecked_without_a_repository(env):
    # no repository given: nothing to check against, so the state is unchanged
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    res = v.validate(_fake_commit(rec), base_dir=work)
    assert "missing:source.commit_in_repository" not in res.codes()


def test_commit_unchecked_when_repo_base_is_not_a_git_checkout(env, tmp_path):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    plain = tmp_path / "plain-copy"
    plain.mkdir()
    res = v.validate(_fake_commit(rec), base_dir={"run": work, "repo": plain})
    assert "missing:source.commit_in_repository" not in res.codes()
    assert "unchecked:source.commit_in_repository" in res.codes()


def test_commit_unchecked_in_a_shallow_clone(env, tmp_path):
    # a shallow clone may simply not have the commit: that is not evidence it doesn't exist
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid", "add", "b.txt"],
                   cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid", "commit", "-q", "-m", "b"],
                   cwd=repo, check=True)
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)], check=True)
    res = v.validate(rec, base_dir={"run": work, "repo": shallow})
    assert "missing:source.commit_in_repository" not in res.codes()
    assert "unchecked:source.commit_in_repository" in res.codes()
