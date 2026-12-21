"""Shared fixtures for the ava_evidence tests.  Not a test module.

Every "tool" run here is a small Python command standing in for a simulator:
these tests exercise the record, validation, trust and reproduction logic,
not any EDA tool.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ava_evidence import manifest as m  # noqa: E402

HAVE_GIT = shutil.which("git") is not None
needs_git = pytest.mark.skipif(not HAVE_GIT, reason="git not installed")

# Writes out.txt from in.txt and the seed; exits with the code in argv[2].
GEN = ("import sys\n"
       "seed = int(sys.argv[1]); code = int(sys.argv[2])\n"
       "data = open('in.txt', encoding='utf-8').read()\n"
       "open('out.txt', 'w', encoding='utf-8', newline='\\n')"
       ".write(f'{data.upper()}seed={seed}\\n')\n"
       "sys.exit(code)\n")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", *args], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


def make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    git(repo, "add", "core.sv")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def make_run(tmp: Path, *, exit_code: int = 0, seed: int = 7, repo: Path = None,
             activity: str = "simulation", producer_tool: dict = None,
             test_id: str = "t-upper", nondeterministic: bool = False):
    """Run the stand-in tool once in a fresh work directory and seal its record."""
    work = tmp / f"work-{m.new_execution_id()}"
    work.mkdir(parents=True)
    (work / "in.txt").write_text("hello\n", encoding="utf-8")
    (work / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    (work / "gen.py").write_text(GEN, encoding="utf-8")
    config = {"isa": "rv32imc"}
    if nondeterministic:
        config["nondeterministic_outputs"] = ["out.txt"]
    rec = m.new_record(activity=activity, test_id=test_id, seed=seed, test_config=config)
    rec = m.run_and_record(rec, ["{python}", "gen.py", str(seed), str(exit_code)], work,
                           inputs=["in.txt", "gen.py"], sources=["core.sv"],
                           outputs=["out.txt"], repo=repo,
                           tools=[producer_tool] if producer_tool else [])
    return rec, work


# A different program that writes the same out.txt as GEN.  An independent check
# must run a different program (Day 12), so honest checks in the tests use this.
REF = ("import sys\n"
       "seed = int(sys.argv[1])\n"
       "text = open('in.txt', encoding='utf-8').read()\n"
       "with open('out.txt', 'w', encoding='utf-8', newline='\\n') as f:\n"
       "    f.write(text.upper() + 'seed=' + str(seed) + '\\n')\n")


def make_ref_run(tmp: Path, *, seed: int = 7, repo: Path = None, producer_tool: dict = None,
                 test_id: str = "t-upper", exit_code: int = 0):
    """Run REF once, as a second program checking the stand-in tool's result."""
    work = tmp / f"ref-{m.new_execution_id()}"
    work.mkdir(parents=True)
    (work / "in.txt").write_text("hello\n", encoding="utf-8")
    (work / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    (work / "ref.py").write_text(REF + f"sys.exit({int(exit_code)})\n", encoding="utf-8")
    rec = m.new_record(activity="simulation", test_id=test_id, seed=seed, test_config={"isa": "rv32imc"})
    rec = m.run_and_record(rec, ["{python}", "ref.py", str(seed)], work, inputs=["in.txt", "ref.py"],
                           sources=["core.sv"], outputs=["out.txt"], repo=repo,
                           tools=[producer_tool] if producer_tool else [])
    return rec, work


def reseal(rec: dict) -> dict:
    return m.seal(rec)
