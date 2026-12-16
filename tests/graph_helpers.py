"""Shared fixtures for the ava_graph tests.  Not a test module.

``scenario`` builds a tiny but complete history with real sealed records:
a git repository with two RTL modules, a test that passes at the first
commit and fails at the second (which changes alu.sv), and the graph built
from them by the same ingesters the pipeline uses.  The "simulator" is a
Python command that copies a prepared bug_report.json, so these tests check
the graph logic, not any EDA tool.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
for p in (str(ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from ava_evidence import manifest as m  # noqa: E402
from evidence_helpers import git  # noqa: E402

from ava_graph.ingest import design, records, rtl  # noqa: E402
from ava_graph.ingest import git as gitin  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402

REPORTS = HERE / "fixtures" / "forge_contract" / "reports"
REPO_URL = "test://graph-scenario"

CORE = "module core(input clk);\n  alu u_alu(.clk(clk));\nendmodule\n"
ALU_1 = "module alu(input clk);\n  // add\nendmodule\n"
ALU_2 = "module alu(input clk);\n  // add, now with a bug\nendmodule\n"

# Writes bug_report.json: the failing report when the ALU source it reads has
# the bug, the passing one otherwise.  Exits 1 on a failure, 0 on a pass.
COPY = ("import shutil, sys\n"
        "bad = 'bug' in open('_src/rtl/alu.sv', encoding='utf-8').read()\n"
        "shutil.copyfile('fail.json' if bad else 'pass.json', 'bug_report.json')\n"
        "sys.exit(1 if bad else 0)\n")


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))       # LF on every OS, so copies match git blobs


def make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    (repo / "rtl").mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "core.autocrlf", "false")
    _write(repo / "rtl" / "core.sv", CORE)
    _write(repo / "rtl" / "alu.sv", ALU_1)
    git(repo, "add", "rtl")
    git(repo, "commit", "-q", "-m", "core and alu")
    return repo


def commit_alu_change(repo: Path) -> str:
    _write(repo / "rtl" / "alu.sv", ALU_2)
    git(repo, "add", "rtl/alu.sv")
    git(repo, "commit", "-q", "-m", "alu: change add")
    return git(repo, "rev-parse", "HEAD")


def run(tmp: Path, repo: Path, *, fail: str = "bug_report_reg.json", test_id: str = "t-add",
        config=None, name: str = None, alu: str = None):
    """Run the stand-in comparator at the repo's HEAD and seal its record.

    ``alu`` replaces the run's copy of alu.sv, to model a run whose sources
    are not the commit's (such a copy is never linked to the git file)."""
    work = tmp / (name or f"work-{m.new_execution_id()}")
    (work / "_src" / "rtl").mkdir(parents=True)
    for f in ("core.sv", "alu.sv"):
        shutil.copyfile(repo / "rtl" / f, work / "_src" / "rtl" / f)
    if alu is not None:
        _write(work / "_src" / "rtl" / "alu.sv", alu)
    shutil.copyfile(REPORTS / fail, work / "fail.json")
    shutil.copyfile(REPORTS / "bug_report_reg_pass.json", work / "pass.json")
    _write(work / "copy.py", COPY)
    rec = m.new_record(activity="comparison", test_id=test_id, seed=1,
                       test_config=config or {"isa": "rv32imc"})
    rec = m.run_and_record(rec, ["{python}", "copy.py"], work,
                           inputs=["fail.json", "pass.json", "copy.py"],
                           sources=["_src/rtl/core.sv", "_src/rtl/alu.sv"],
                           outputs=["bug_report.json"], repo=repo)
    rec["source"]["repo"] = REPO_URL
    rec = m.seal(rec)
    return rec, work


def build(repo: Path, runs) -> GraphStore:
    """The pipeline's steps on a temporary repository."""
    g = GraphStore()
    rtl.ingest_rtl(g, REPO_URL, rtl.scan_tree(repo))
    gitin.ingest_commits(g, REPO_URL, gitin.read_log(repo))
    new = []
    for rec, work in runs:
        res = records.ingest_record(g, rec, work)
        assert res.status == "ingested", res
        new.append(g.find("Execution", id=rec["execution_id"]))
    gitin.link_sources(g, repo, REPO_URL, new)
    design.annotate_failures(g)
    return g


def scenario(tmp: Path):
    """Pass at commit 1, fail at commit 2.  Returns (graph, repo, runs, commits)."""
    repo = make_repo(tmp)
    c1 = git(repo, "rev-parse", "HEAD")
    good = run(tmp, repo, name="good")
    c2 = commit_alu_change(repo)
    bad = run(tmp, repo, name="bad")
    g = build(repo, [good, bad])
    return g, repo, {"good": good, "bad": bad}, {"c1": c1, "c2": c2}
