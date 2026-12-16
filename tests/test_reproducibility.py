"""E. Reproducibility: packages, attempts and status transitions.

The "tool" re-run here is the Python stand-in from evidence_helpers.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence_helpers import ROOT, git, make_repo, make_run, reseal  # noqa: E402

from ava_evidence import manifest as m, repro, trust as t  # noqa: E402
from ava_evidence.store import EvidenceStore  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


@pytest.fixture
def env(tmp_path):
    return tmp_path, make_repo(tmp_path), EvidenceStore(tmp_path / "store")


def _package(tmp, rec, work, name="pkg"):
    return repro.build_package(rec, work, tmp / name), tmp / name


def test_package_reconstructs_the_manifest(env):
    tmp, repo, _ = env
    rec, work = make_run(tmp, repo=repo, seed=11)
    pkg, d = _package(tmp, rec, work)
    assert (d / "record.json").read_bytes() == m.dumps(rec)
    assert pkg["status"] == "READY" and pkg["gaps"] == []
    assert pkg["seed"] == 11 and pkg["command"] == rec["execution"]["command"]
    assert pkg["source"]["commit"] == rec["source"]["commit"]
    assert pkg["expected"]["outcome"] == "pass"
    assert pkg["expected"]["outputs"]["run:out.txt"] == m.sha256_file(work / "out.txt")
    assert sorted(pkg["inputs"]) == ["core.sv", "gen.py", "in.txt"]


def test_scripts_for_linux_and_windows(env):
    tmp, repo, _ = env
    rec, work = make_run(tmp, repo=repo)
    _, d = _package(tmp, rec, work)
    sh, ps1 = (d / "reproduce.sh").read_bytes(), (d / "reproduce.ps1").read_bytes()
    assert b"\r\n" not in sh and b"\r\n" in ps1
    assert b"--yes" in sh and b"--yes" in ps1
    if os.name != "nt":
        assert os.access(d / "reproduce.sh", os.X_OK)
        if shutil.which("bash"):
            subprocess.run(["bash", "-n", str(d / "reproduce.sh")], check=True)


def test_status_ready_then_succeeded(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    assert repro.reproduction_status(rec, store) == "READY"
    store.put(rec)
    _, d = _package(tmp, rec, work)
    res = repro.reproduce(d, tmp / "att", repo=repo, store=store, confirm=True)
    assert res["comparison"] == "match", res["reasons"]
    assert repro.reproduction_status(rec, store) == "SUCCEEDED"
    att = store.get(res["attempt"])
    assert att["seed"] == rec["seed"]                                     # seed preserved
    assert att["test"]["config_sha256"] == rec["test"]["config_sha256"]   # config preserved


def test_metadata_alone_never_reaches_succeeded(env):
    tmp, repo, store = env
    rec, _ = make_run(tmp, repo=repo)
    claimed = reseal({**rec, "reproduction": {"of": None, "attempts": ["x"], "status": "SUCCEEDED"}})
    assert repro.reproduction_status(claimed, store) == "READY"


def test_dirty_or_unknown_source_is_not_ready(env):
    tmp, repo, store = env
    rec, _ = make_run(tmp, repo=None)
    assert repro.reproduction_status(rec, store) == "NOT_VERIFIED"
    (repo / "core.sv").write_text("changed\n", encoding="utf-8")
    dirty, _ = make_run(tmp, repo=repo)
    assert "source tree was dirty or its state is unknown" in repro.readiness(dirty)


def test_missing_input_makes_package_not_ready(env):
    tmp, repo, _ = env
    rec, work = make_run(tmp, repo=repo)
    (work / "in.txt").unlink()
    pkg, _ = _package(tmp, rec, work)
    assert pkg["status"] == "NOT_VERIFIED"
    assert any("in.txt" in g for g in pkg["gaps"])


def test_changed_package_input_is_refused(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    store.put(rec)
    _, d = _package(tmp, rec, work)
    gen = d / "inputs" / "gen.py"
    gen.write_text(gen.read_text(encoding="utf-8") + "open('out.txt','a').write('x')\n", encoding="utf-8")
    res = repro.reproduce(d, tmp / "att", repo=repo, store=store, confirm=True)
    assert not res["ran"] and "gen.py" in res["refused"]


def test_declared_nondeterministic_outputs_are_not_compared(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo, nondeterministic=True)
    store.put(rec)
    bad = json.loads(m.dumps(rec))
    bad["execution_id"] = "attempt-nd-0001"
    bad["reproduction"] = {"of": rec["execution_id"], "of_digest": rec["record_digest"]}
    for a in bad["artifacts"]:
        if a["path"] == "out.txt":
            a["sha256"] = "1" * 64
    store.put(reseal(bad))
    assert repro.reproduction_status(rec, store) == "SUCCEEDED"


def test_output_mismatch_is_failed(env):
    tmp, repo, store = env
    rec, _ = make_run(tmp, repo=repo)
    store.put(rec)
    bad = json.loads(m.dumps(rec))
    bad["execution_id"] = "attempt-diff-01"
    bad["reproduction"] = {"of": rec["execution_id"], "of_digest": rec["record_digest"]}
    for a in bad["artifacts"]:
        if a["path"] == "out.txt":
            a["sha256"] = "1" * 64
    store.put(reseal(bad))
    assert repro.compare_attempt(rec, store.get("attempt-diff-01"))[0] == "mismatch"
    assert repro.reproduction_status(rec, store) == "FAILED"


@pytest.mark.parametrize("change", ["seed", "config", "commit", "tool"])
def test_attempt_on_different_conditions_is_only_attempted(env, change):
    tmp, repo, store = env
    rec, _ = make_run(tmp, repo=repo)
    store.put(rec)
    att = json.loads(m.dumps(rec))
    att["execution_id"] = f"attempt-{change}-01"
    att["reproduction"] = {"of": rec["execution_id"], "of_digest": rec["record_digest"]}
    if change == "seed":
        att["seed"] = 8
    elif change == "config":
        att["test"]["config"] = {"isa": "rv64gc"}
        att["test"]["config_sha256"] = m.config_digest(att["test"]["config"])
    elif change == "commit":
        att["source"]["commit"] = "f" * 40
    else:
        att["tools"] = [{"name": "python", "version": "0.0.1"}]
    store.put(reseal(att))
    assert repro.reproduction_status(rec, store) == "ATTEMPTED"


def test_reproduce_refusals(env):
    tmp, repo, store = env
    rec, work = make_run(tmp, repo=repo)
    _, d = _package(tmp, rec, work)
    assert "not confirmed" in repro.reproduce(d, tmp / "a1", repo=repo)["refused"]
    (tmp / "a2").mkdir()
    (tmp / "a2" / "junk").write_text("x", encoding="utf-8")
    assert "not empty" in repro.reproduce(d, tmp / "a2", repo=repo, confirm=True)["refused"]
    (repo / "core.sv").write_text("dirty\n", encoding="utf-8")
    assert "not clean" in repro.reproduce(d, tmp / "a3", repo=repo, confirm=True)["refused"]
    git(repo, "commit", "-qam", "next")
    assert "the run used" in repro.reproduce(d, tmp / "a4", repo=repo, confirm=True)["refused"]
    rec_json = json.loads((d / "record.json").read_text(encoding="utf-8"))
    rec_json["seed"] = 99
    (d / "record.json").write_bytes(m.dumps(rec_json))
    assert "altered" in repro.reproduce(d, tmp / "a5", confirm=True)["refused"]


def test_cli_end_to_end(env):
    """record -> validate -> package -> reproduce -> assess, through the CLI."""
    tmp, repo, _ = env
    work = tmp / "cli-work"
    work.mkdir()
    (work / "in.txt").write_text("abc\n", encoding="utf-8")
    (work / "gen.py").write_text(
        "import sys\nopen('out.txt','w',newline='\\n').write(open('in.txt').read()[::-1])\n",
        encoding="utf-8")
    py = [sys.executable, "-m", "ava_evidence"]
    run = lambda *a: subprocess.run([*py, *a], cwd=ROOT, capture_output=True, text=True)  # noqa: E731
    r = run("record", "--activity", "replay", "--test-id", "cli", "--workdir", str(work),
            "--repo", str(repo), "--input", "in.txt", "--input", "gen.py", "--output", "out.txt",
            "--out", str(tmp / "rec.json"), "--", "{python}", "gen.py")
    assert r.returncode == 0, r.stderr
    assert run("validate", str(tmp / "rec.json"), "--run-dir", str(work)).returncode == 0
    r = run("package", str(tmp / "rec.json"), str(tmp / "cli-pkg"), "--run-dir", str(work))
    assert r.returncode == 0, r.stdout + r.stderr
    r = run("reproduce", str(tmp / "cli-pkg"), "--workdir", str(tmp / "cli-att"),
            "--repo", str(repo), "--store", str(tmp / "cli-store"))
    assert r.returncode == 2 and "not confirmed" in r.stdout
    r = run("reproduce", str(tmp / "cli-pkg"), "--workdir", str(tmp / "cli-att"),
            "--repo", str(repo), "--store", str(tmp / "cli-store"), "--yes")
    assert r.returncode == 0, r.stdout + r.stderr
    r = run("assess", str(tmp / "rec.json"), "--run-dir", str(work), "--store", str(tmp / "cli-store"))
    out = json.loads(r.stdout)
    assert out["reproducibility"] == "SUCCEEDED" and out["overall"] == t.SUPPORTED


def test_cli_under_an_ascii_console(tmp_path):
    """#147: the exit code is the verdict whatever the console encoding."""
    bad = tmp_path / "r\u00e9cord.json"
    bad.write_text('{"schema": "ava-evidence/1.0", "note": "\u00e9t\u00e9"}', encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    codes = []
    for enc in ("utf-8", "ascii"):
        env["PYTHONIOENCODING"] = enc
        for args in (["validate", str(bad)], ["validate", str(tmp_path / "n\u00e9.json")]):
            p = subprocess.run([sys.executable, "-m", "ava_evidence", *args], cwd=ROOT, env=env,
                               capture_output=True)
            assert b"UnicodeEncodeError" not in p.stdout + p.stderr
            codes.append(p.returncode)
    assert codes[:2] == codes[2:] == [2, 1]


def test_repo_inputs_keep_their_role_through_a_reproduction(env):
    """Inputs that live in the repository (like the Ibex replay fixtures)."""
    tmp, repo, store = env
    (repo / "fx.txt").write_text("fixture\n", encoding="utf-8")
    (repo / "tool.py").write_text(
        "import sys, pathlib\n"
        "data = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')\n"
        "pathlib.Path('out.txt').write_text(data.upper(), encoding='utf-8', newline='\\n')\n",
        encoding="utf-8")
    git(repo, "add", "fx.txt", "tool.py")
    git(repo, "commit", "-q", "-m", "fixture")
    work = tmp / "w1"
    work.mkdir()
    rec = m.new_record(activity="replay", test_id="t-fixture", test_config={})
    rec = m.run_and_record(rec, ["{python}", str(repo / "tool.py"), str(repo / "fx.txt")], work,
                           outputs=["out.txt"], repo=repo, repo_sources=["tool.py"],
                           repo_inputs=["fx.txt"])
    roles = {(a.get("base", "run"), a["path"]): a["role"] for a in rec["artifacts"]}
    assert roles[("repo", "fx.txt")] == "input" and roles[("repo", "tool.py")] == "source"
    assert t.assess(rec, base_dir={"run": work, "repo": repo}).overall == t.SUPPORTED
    pkg, d = _package(tmp, rec, work)
    assert pkg["status"] == "READY"
    res = repro.reproduce(d, tmp / "w2", repo=repo, store=store, confirm=True)
    assert res["comparison"] == "match", res["reasons"]
    with pytest.raises(m.RecordError):
        m.run_and_record(m.new_record(activity="replay", test_id="x", test_config={}),
                         ["{python}", "-c", "pass"], tmp, repo_inputs=["fx.txt"])


def test_repo_placeholder_expands_safely(tmp_path):
    repo = tmp_path / "r"
    (repo / "a").mkdir(parents=True)
    argv = m.expand_command(["{python}", "{repo}/a/x.py", "{repo}"], repo)
    assert argv[0] == sys.executable
    assert Path(argv[1]) == (repo / "a" / "x.py").resolve() and argv[2] == "{repo}"
    for bad in ("{repo}/../x.py", "{repo}//etc/passwd", "{repo}/a\\..\\..\\x"):
        with pytest.raises(m.RecordError):
            m.expand_command([bad], repo)
    with pytest.raises(m.RecordError):
        m.expand_command(["{repo}/a/x.py"], None)
