"""sim_runs/ is run output, ignored by .gitignore, and nothing under it is tracked.

ava_patched.py writes every run under `sim_runs/` (`run_base_dir`, `--run-dir`) and `make clean`
deletes it. Nothing in the tree reads a committed file from there: the six files that name it only
write there or delete it. 2,628 run outputs were committed before the ignore rule landed, and an
ignore rule does not untrack what is already tracked, so they stayed.

.gitignore also carried a UTF-16 copy of the `sim_runs/` line, NUL bytes included, which made
`grep` call the file binary.
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _git(*args):
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.fail(f"could not run git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def test_nothing_under_sim_runs_is_tracked():
    tracked = _git("ls-files", "--", "sim_runs").splitlines()
    assert tracked == [], f"{len(tracked)} tracked files under sim_runs/, e.g. {tracked[:3]}"


def test_sim_runs_is_ignored():
    r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "--no-index", "sim_runs/seed_1/x.json"])
    assert r.returncode == 0, "sim_runs/ is not ignored"


def test_gitignore_is_plain_text():
    data = (ROOT / ".gitignore").read_bytes()
    assert b"\x00" not in data, "a NUL byte in .gitignore (a UTF-16 line)"
    data.decode("utf-8")
