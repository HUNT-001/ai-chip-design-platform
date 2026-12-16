"""Real RTL bugs in Ibex, one line each, and how a run on them is judged.

The mutation rows so far edit commit logs.  These are edits to Ibex's own RTL
at the pinned commit, each a one-line slip a designer could make, built and
run by validation/ibex/run_rtl_bugs.sh on the RVFI channel.  These tests pin
the patch set and the judging rules; they need no simulator.

Every verdict below is a hand-written stand-in (synthetic), not a run.
"""
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
HERE = REPO_ROOT / "validation" / "ibex"
BUGS_DIR = HERE / "rtl_bugs"
SCRIPT = HERE / "run_rtl_bugs.sh"
IBEX_COMMIT = "041098fe2380124dea536a0985cb85469fb206c4"


def _mod():
    spec = importlib.util.spec_from_file_location("rtl_bugs", HERE / "rtl_bugs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rb = _mod()


# ---------------------------------------------------------------- the patch set

def test_every_bug_has_one_single_line_patch_on_ibex_rtl():
    ids = [b.id for b in rb.BUGS]
    assert len(ids) == len(set(ids)) >= 5
    assert sorted(p.stem for p in BUGS_DIR.glob("*.patch")) == sorted(ids)
    for b in rb.BUGS:
        text = (BUGS_DIR / f"{b.id}.patch").read_text(encoding="utf-8")
        files = re.findall(r"^diff --git a/(\S+) b/\1$", text, re.M)
        assert files == [b.file] and b.file.startswith("rtl/"), b.id
        assert len(re.findall(r"^@@", text, re.M)) == 1, b.id
        removed = [l for l in text.splitlines() if l.startswith("-") and not l.startswith("---")]
        added = [l for l in text.splitlines() if l.startswith("+") and not l.startswith("+++")]
        assert len(removed) == len(added) == 1, b.id


def test_every_bug_targets_a_program_that_reaches_it():
    for b in rb.BUGS:
        assert b.targets and set(b.targets) <= set(rb.PROGRAMS), b.id
        assert b.reaches.strip(), b.id


def test_the_script_runs_the_same_programs_and_bugs():
    text = SCRIPT.read_text(encoding="utf-8")
    assert f"IBEX_COMMIT={IBEX_COMMIT}" in text
    assert "rtl_bugs.py\" list" in text
    m = re.search(r"PROGRAMS=\$\{PROGRAMS:-([a-z_ ]+)\}", text)
    assert m and m.group(1).split() == list(rb.PROGRAMS)


@pytest.mark.skipif(not (REPO_ROOT / "work" / "ibex" / ".git").is_dir(),
                    reason="needs the pinned Ibex clone from build_ibex.sh")
def test_every_patch_applies_to_the_pinned_ibex():
    ibex = REPO_ROOT / "work" / "ibex"
    head = subprocess.run(["git", "-C", str(ibex), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    if head != IBEX_COMMIT:
        pytest.skip(f"work/ibex is at {head}, not the pinned commit")
    for b in rb.BUGS:
        r = subprocess.run(["git", "-C", str(ibex), "apply", "--check",
                            str(BUGS_DIR / f"{b.id}.patch")], capture_output=True, text=True)
        assert r.returncode == 0, (b.id, r.stderr)


# ---------------------------------------------------------------- judging a run

def _verdict(orch: str, agent_d: int) -> dict:
    """A synthetic compare.py output, cut down to what is judged."""
    return {"orchestrator": {"verdict": orch, "findings": []},
            "agent_d_raw": {"exit": agent_d, "n_mismatches": int(agent_d == 1)}}


def _write_run(root: Path, overrides=None, missing=(), markers=None) -> Path:
    """Every variant x program; clean is incomplete (3/3), each bug is caught
    on its targets (mismatch/1) and incomplete elsewhere."""
    overrides, markers = overrides or {}, markers or {}
    for v in ("clean",) + tuple(b.id for b in rb.BUGS):
        d = root / v
        d.mkdir(parents=True)
        targets = () if v == "clean" else rb.BUG_BY_ID[v].targets
        for p in rb.PROGRAMS:
            if (v, p) in missing:
                continue
            o, a = overrides.get((v, p), ("mismatch", 1) if p in targets else ("incomplete", 3))
            (d / f"{p}.rvfi.verdict.json").write_text(json.dumps(_verdict(o, a)), encoding="utf-8")
    for (v, name), reason in markers.items():
        (root / v / name).write_text(reason + "\n", encoding="utf-8")
    return root


def test_every_bug_caught_and_a_clean_control_pass(tmp_path):
    doc = rb.summarise(_write_run(tmp_path / "run"))
    assert doc["exit"] == 0
    assert doc["missed"] == [] and doc["false_alarms"] == [] and doc["errors"] == []
    for b in rb.BUGS:
        assert doc["bugs"][b.id]["outcome"] == {"orchestrator": "detected", "agent_d": "detected"}


def test_an_incomplete_verdict_on_a_bug_is_a_miss(tmp_path):
    bug = rb.BUGS[0]
    over = {(bug.id, p): ("incomplete", 3) for p in bug.targets}
    over[(bug.id, bug.targets[0])] = ("incomplete", 1)  # AGENT_D alone catches it
    doc = rb.summarise(_write_run(tmp_path / "run", over))
    assert doc["exit"] == 1
    assert doc["missed"] == [f"{bug.id}:orchestrator"]
    assert doc["bugs"][bug.id]["outcome"]["agent_d"] == "detected"


def test_a_pass_on_a_bug_is_a_miss(tmp_path):
    bug = rb.BUGS[-1]
    over = {(bug.id, p): ("pass", 0) for p in bug.targets}
    doc = rb.summarise(_write_run(tmp_path / "run", over))
    assert doc["exit"] == 1
    assert doc["missed"] == [f"{bug.id}:agent_d", f"{bug.id}:orchestrator"]


def test_a_mismatch_on_the_clean_build_is_a_false_alarm(tmp_path):
    doc = rb.summarise(_write_run(tmp_path / "run", {("clean", "csr"): ("mismatch", 1)}))
    assert doc["exit"] == 1
    assert doc["false_alarms"] == ["csr:agent_d", "csr:orchestrator"]


def test_a_missing_verdict_or_a_failed_patch_is_an_error_and_outranks_a_miss(tmp_path):
    bug = rb.BUGS[1]
    over = {(rb.BUGS[0].id, p): ("pass", 0) for p in rb.BUGS[0].targets}
    run = _write_run(tmp_path / "run", over, missing={("clean", "trap")},
                     markers={(bug.id, "patch_failed"): "hunk 1 FAILED"})
    doc = rb.summarise(run)
    assert doc["exit"] == 3
    assert "clean:trap: no verdict" in doc["errors"]
    assert f"{bug.id}: patch_failed: hunk 1 FAILED" in doc["errors"]
    assert doc["bugs"][bug.id]["outcome"] == {"orchestrator": "error", "agent_d": "error"}


def test_a_target_program_with_an_unreadable_verdict_is_an_error(tmp_path):
    bug = rb.BUGS[2]
    run = _write_run(tmp_path / "run")
    (run / bug.id / f"{bug.targets[0]}.rvfi.verdict.json").write_text("{not json", encoding="utf-8")
    doc = rb.summarise(run)
    assert doc["exit"] == 3
    assert any(e.startswith(f"{bug.id}:{bug.targets[0]}: ") for e in doc["errors"])


def test_the_record_is_deterministic_and_names_no_path(tmp_path, capsys):
    a = _write_run(tmp_path / "a")
    b = _write_run(tmp_path / "b")
    assert rb.main(["summarise", "--dir", str(a), "-o", str(tmp_path / "a.json")]) == 0
    assert rb.main(["summarise", "--dir", str(b), "-o", str(tmp_path / "b.json")]) == 0
    ja, jb = (tmp_path / "a.json").read_bytes(), (tmp_path / "b.json").read_bytes()
    assert ja == jb
    assert str(tmp_path).encode() not in ja
    doc = json.loads(ja)
    assert doc["ibex_commit"] == IBEX_COMMIT
    assert set(doc["patch_sha256"]) == {b.id for b in rb.BUGS}
    capsys.readouterr()


def test_list_prints_the_bug_ids_one_per_line(capsys):
    assert rb.main(["list"]) == 0
    assert capsys.readouterr().out.split() == [b.id for b in rb.BUGS]
