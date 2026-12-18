"""A labelled fixture history for the Day 6 engines.

Everything here is synthetic and says so: a small RTL repository
("minicore"), a stand-in simulator that is a Python script, and four
campaigns of eight tests run against four commits.  Each record is a real
``ava-evidence/1.0`` record, sealed by ``run_and_record`` from a real process,
and the graph is built from them by the same ingesters the pipeline uses.
What is made up is the design and the simulator, not the evidence chain.

The stand-in simulator decides a test's outcome from what it reads:

* a source file containing a bug marker fails the tests that exercise it
* a tool version file it is given (the version is also in the record)
* for the tests modelled as nondeterministic, a file the record does not
  hash (``noise.json``): an influence the record cannot see, as a race or an
  uninitialised value would be

The ground truth (``LABELS``) says what each scenario is, so the Day 6
engines can be scored against it.  Scores on this history measure whether the
rules behave as designed on these cases.  They are not an accuracy figure for
real regressions.

The eight scenarios the Day 6 brief asks for:

1. a passing historical execution            every test in campaign n1
2. a later failing execution                 t-add, t-addi in n2
3. a changed RTL revision                    c2 changes rtl/alu.sv
4. a failure with no identifiable RTL change t-csr in n3 (tool 1.0 -> 2.0, c3 is docs only)
5. an intermittent failure                   t-mul in n2 fails, then passes at the same setup
6. multiple related failures                 t-add and t-addi, two signatures, one bug
7. a failure with incomplete provenance      t-lsu in n2 runs on a dirty tree
8. contradictory evidence                    t-shift in n2: an independent re-run disagrees
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ava_evidence import manifest as m

from ..ingest import design, records, rtl
from ..ingest import git as gitin
from ..store import GraphStore

REPO_URL = "test://minicore"
DESIGN = "fixture/minicore@1"
ANNOTATION = "annotation:fixture-minicore@1"
TEMPLATE = Path(__file__).resolve().parent.parent.parent / "tests" / "fixtures" / "forge_contract" / "reports"

# which module executes an instruction, for this design (a reading, so inferred)
MODULE_OF = {"add": "alu", "addi": "alu", "sub": "alu", "mul": "mul", "srl": "shifter",
             "sll": "shifter", "lw": "lsu", "sw": "lsu", "csrrw": "csr"}

RTL_1 = {
    "top.sv": "module top(input clk);\n  alu u_alu(.clk(clk));\n  lsu u_lsu(.clk(clk));\n"
              "  csr u_csr(.clk(clk));\nendmodule\n",
    "alu.sv": "module alu(input clk);\n  mul u_mul(.clk(clk));\n  shifter u_sh(.clk(clk));\n"
              "  // add path\nendmodule\n",
    "mul.sv": "module mul(input clk);\nendmodule\n",
    "shifter.sv": "module shifter(input clk);\nendmodule\n",
    "lsu.sv": "module lsu(input clk);\nendmodule\n",
    "csr.sv": "module csr(input clk);\nendmodule\n",
}
ALU_BUG = RTL_1["alu.sv"].replace("// add path", "// add path, reworked BUG_ADD")
ALU_FIX = RTL_1["alu.sv"].replace("// add path", "// add path, reworked and fixed")
LSU_DIRTY = "module lsu(input clk);\n  // local experiment BUG_STORE\nendmodule\n"

# the files each test's bench compiles (a unit bench compiles the unit and what it instantiates)
TEST_SOURCES = {
    "t-add": ["alu.sv", "mul.sv", "shifter.sv"],
    "t-addi": ["alu.sv", "mul.sv", "shifter.sv"],
    "t-sub": ["alu.sv", "mul.sv", "shifter.sv"],
    "t-mul": ["mul.sv"],
    "t-shift": ["shifter.sv"],
    "t-lsu": ["lsu.sv"],
    "t-csr": ["csr.sv"],
    "t-top": ["top.sv", "alu.sv", "mul.sv", "shifter.sv", "lsu.sv", "csr.sv"],
}
TESTS = sorted(TEST_SOURCES)

# (mismatch type, disassembly, instruction word) each failing test reports
FAILS = {
    "t-add": ("REGMISMATCH", "add x10,x1,x2", "0x00208533"),
    "t-addi": ("REGMISMATCH", "addi x10,x1,5", "0x00508513"),
    "t-mul": ("REGMISMATCH", "mul x10,x1,x2", "0x02208533"),
    "t-shift": ("REGMISMATCH", "srl x10,x1,x2", "0x0020d533"),
    "t-lsu": ("MEMMISMATCH", "sw x2,0(x1)", "0x0020a023"),
    "t-csr": ("CSRMISMATCH", "csrrw x10,mscratch,x1", "0x34009573"),
}

# The stand-in simulator.  rules.json: [[file, marker], ...] that make this test fail;
# tool.json: {"fails_from": "2.0"} for a test that fails on a tool version;
# noise.json: "fail" or "pass", deliberately not recorded.
SIM = r'''import json, os, shutil, sys
bad = False
if os.path.exists("noise.json"):
    bad = json.load(open("noise.json", encoding="utf-8")) == "fail"
else:
    for f, mark in json.load(open("rules.json", encoding="utf-8")):
        p = os.path.join("_src", "rtl", f)
        if os.path.exists(p) and mark in open(p, encoding="utf-8").read():
            bad = True
    t = json.load(open("tool.json", encoding="utf-8"))
    if t.get("fails_from") and t["version"] >= t["fails_from"]:
        bad = True
shutil.copyfile("fail.json" if bad else "pass.json", "bug_report.json")
sys.exit(1 if bad else 0)
'''

RULES = {"t-add": [["alu.sv", "BUG_ADD"]], "t-addi": [["alu.sv", "BUG_ADD"]],
         "t-lsu": [["lsu.sv", "BUG_STORE"]]}
TOOL_FAILS = {"t-csr": "2.0"}

# campaign -> (commit label, tool version, runs).  A run is (test, options).
PLAN = [
    ("n1", "c1", "1.0", [(t, {}) for t in TESTS]),
    ("n2", "c2", "1.0", [("t-add", {}), ("t-add", {"reproduces": 1, "n": 2}), ("t-addi", {}),
                         ("t-sub", {}), ("t-top", {}),
                         ("t-mul", {"forced": "fail"}), ("t-mul", {"forced": "pass", "n": 2}),
                         ("t-lsu", {"dirty": True}), ("t-csr", {}),
                         ("t-shift", {"forced": "fail", "disputed": True})]),
    ("n3", "c3", "2.0", [(t, {}) for t in TESTS] + [("t-csr", {"reproduces": 1, "n": 2})]),
    ("n4", "c4", "2.0", [(t, {}) for t in TESTS]),
]
COMMITS = [("c1", "initial minicore", {"rtl/" + k: v for k, v in RTL_1.items()} | {"README.md": "minicore\n"}),
           ("c2", "alu: rework the add path", {"rtl/alu.sv": ALU_BUG}),
           ("c3", "docs: describe the test benches", {"README.md": "minicore\n\nbenches: unit and top\n"}),
           ("c4", "alu: fix the add path", {"rtl/alu.sv": ALU_FIX})]

# ── ground truth ─────────────────────────────────────────────────────────
# compare_campaigns(base, new): test -> expected status (and cause for a new failure)
LABELS: Dict[str, Any] = {
    "compare": {
        ("n1", "n2"): {"t-add": ("new_failure", "source_change"),
                       "t-addi": ("new_failure", "source_change"),
                       "t-sub": ("stable_pass", None), "t-top": ("stable_pass", None),
                       "t-mul": ("intermittent", None),
                       "t-lsu": ("new_failure", "insufficient_provenance"),
                       "t-csr": ("stable_pass", None),
                       "t-shift": ("new_failure", "contradictory_evidence")},
        ("n2", "n3"): {"t-add": ("still_failing", None), "t-addi": ("still_failing", None),
                       "t-sub": ("stable_pass", None), "t-top": ("stable_pass", None),
                       "t-mul": ("intermittent", None), "t-lsu": ("fixed", None),
                       "t-csr": ("new_failure", "environment_or_configuration"),
                       "t-shift": ("fixed", None)},
        ("n3", "n4"): {"t-add": ("fixed", None), "t-addi": ("fixed", None),
                       "t-sub": ("stable_pass", None), "t-top": ("stable_pass", None),
                       "t-mul": ("stable_pass", None), "t-lsu": ("stable_pass", None),
                       "t-csr": ("still_failing", None), "t-shift": ("stable_pass", None)},
    },
    # failure (campaign, test, run n) -> the true group, for clustering
    "clusters": {("n2", "t-add", 1): "add-path", ("n2", "t-addi", 1): "add-path",
                 ("n3", "t-add", 1): "add-path", ("n3", "t-addi", 1): "add-path",
                 ("n3", "t-csr", 1): "csr-tool", ("n4", "t-csr", 1): "csr-tool",
                 ("n2", "t-mul", 1): "mul-flake", ("n2", "t-lsu", 1): "lsu-local-edit",
                 ("n2", "t-shift", 1): "shift-disputed"},
    # root-cause: failure -> (tier, kind of the leading hypothesis, commit label or None)
    "rootcause": {("n2", "t-add", 1): ("confirmed", "commit", "c2"),
                  ("n2", "t-addi", 1): ("strongly_supported", "commit", "c2"),
                  ("n3", "t-add", 1): ("strongly_supported", "commit", "c2"),
                  ("n3", "t-csr", 1): ("confirmed", "environment", None),
                  ("n2", "t-mul", 1): ("weak", None, None),
                  ("n2", "t-lsu", 1): ("insufficient_evidence", None, None),
                  ("n2", "t-shift", 1): ("insufficient_evidence", None, None)},
    # change -> tests with a direct path, tests with only an inferred path
    "impact": {"rtl/alu.sv": ({"t-add", "t-addi", "t-sub", "t-top"}, set()),
               "rtl/mul.sv": ({"t-add", "t-addi", "t-sub", "t-mul", "t-top"}, set()),
               "rtl/csr.sv": ({"t-csr", "t-top"}, set()),
               "rtl/shifter.sv": ({"t-add", "t-addi", "t-sub", "t-shift", "t-top"}, set())},
    # change -> tests that must be recommended as mandatory, and tests that must not appear
    "recommend": {"rtl/alu.sv": ({"t-add", "t-addi", "t-sub", "t-top"},
                                 {"t-mul", "t-lsu", "t-csr", "t-shift"}),
                  "rtl/csr.sv": ({"t-csr", "t-top"},
                                 {"t-add", "t-addi", "t-sub", "t-mul", "t-lsu", "t-shift"})},
}


def _git(repo: Path, *args: str, day: int = 1) -> str:
    when = f"2026-12-{day:02d}T00:00:00Z"
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                           "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args],
                          cwd=repo, check=True, capture_output=True, text=True, env=env).stdout.strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _report(test: str) -> Dict[str, Any]:
    """A comparator report in AGENT_D's v3 format, from the golden pass report,
    with one mismatch.  Forge's own parser accepts it (see the contract tests)."""
    doc = json.loads((TEMPLATE / "bug_report_reg.json").read_text(encoding="utf-8"))
    mtype, dis, word = FAILS[test]
    entry = copy.deepcopy(doc["mismatches"][0]["rtl_entry"])
    entry.update({"disasm": dis, "instr": word})
    mm = copy.deepcopy(doc["mismatches"][0])
    mm.update({"mismatch_type": mtype, "rtl_entry": entry,
               "iss_entry": dict(copy.deepcopy(doc["mismatches"][0]["iss_entry"]), disasm=dis, instr=word),
               "description": f"{test}: {mtype} at {dis.split()[0]} (fixture)"})
    doc["mismatches"] = [mm]
    doc["stats"]["mismatch_by_type"] = {mtype: 1}
    doc["rtl_log"] = f"rtl_{test}.commitlog.jsonl"
    doc["reprocmd"] = f"--test {test} --seed 1"
    return doc


def _pass_report(test: str) -> Dict[str, Any]:
    doc = json.loads((TEMPLATE / "bug_report_reg_pass.json").read_text(encoding="utf-8"))
    doc["rtl_log"] = f"rtl_{test}.commitlog.jsonl"
    doc["reprocmd"] = f"--test {test} --seed 1"
    return doc


def _run(tmp: Path, repo: Path, campaign: str, test: str, tool: str, opts: Dict[str, Any]
         ) -> Tuple[Dict[str, Any], Path]:
    n = opts.get("n", 1)
    eid = f"fx-{campaign}-{test}-{n}"
    work = tmp / "runs" / eid
    for f in TEST_SOURCES[test]:
        _write(work / "_src" / "rtl" / f, (repo / "rtl" / f).read_text(encoding="utf-8"))
    _write(work / "fail.json", json.dumps(_report(test) if test in FAILS else _pass_report(test),
                                          indent=1))
    _write(work / "pass.json", json.dumps(_pass_report(test), indent=1))
    _write(work / "rules.json", json.dumps(RULES.get(test, [])))
    _write(work / "tool.json", json.dumps({"version": tool, "fails_from": TOOL_FAILS.get(test)}))
    if "forced" in opts:
        _write(work / "noise.json", json.dumps(opts["forced"]))   # not declared: unrecorded
    _write(work / "sim.py", SIM)
    inputs = ["fail.json", "pass.json", "rules.json", "tool.json", "sim.py"]
    rec = m.new_record(activity="comparison", test_id=test, execution_id=eid,
                       campaign_id=campaign, seed=1,
                       test_config={"design": DESIGN, "isa": "rv32imc", "bench": test})
    rec = m.run_and_record(rec, ["{python}", "sim.py"], work, inputs=inputs,
                           sources=[f"_src/rtl/{f}" for f in TEST_SOURCES[test]],
                           outputs=["bug_report.json"], repo=repo,
                           tools=[{"name": "minisim", "version": tool}])
    rec["source"]["repo"] = REPO_URL
    if opts.get("reproduces"):
        # a re-run of the same setup that cites the original record, as ava_evidence.repro does
        rec["reproduction"] = {"of": f"fx-{campaign}-{test}-{opts['reproduces']}",
                               "of_digest": opts["of_digest"]}
    if opts.get("disputed"):
        rec["independent_checks"] = [{"checker": "re-run on a second simulator (fixture)",
                                      "kind": "rerun", "result": "pass"}]
    return m.seal(rec), work


def build(tmp: Optional[Path] = None) -> Dict[str, Any]:
    """Build the history.  Returns {graph, repo, commits, executions, labels, tmp}.

    ``executions`` maps (campaign, test, n) to the execution id.  Needs git and
    takes about 2 to 4 seconds (34 real processes)."""
    tmp = Path(tmp or tempfile.mkdtemp(prefix="ava-intel-"))
    repo = tmp / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")
    shas: Dict[str, str] = {}
    by_commit = {label: (subject, files) for label, subject, files in COMMITS}
    runs: List[Tuple[Dict[str, Any], Path]] = []
    executions: Dict[Tuple[str, str, int], str] = {}
    runs_by_key: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for campaign, label, tool, plan in PLAN:
        subject, files = by_commit[label]
        for path, text in files.items():
            _write(repo / path, text)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", subject, day=1 + int(label[1:]))
        shas[label] = _git(repo, "rev-parse", "HEAD")
        for test, opts in plan:
            if opts.get("dirty"):
                _write(repo / "rtl" / "lsu.sv", LSU_DIRTY)
            if opts.get("reproduces"):
                orig = runs_by_key[(campaign, test, opts["reproduces"])]
                opts = dict(opts, of_digest=orig["record_digest"])
            try:
                rec, work = _run(tmp, repo, campaign, test, tool, opts)
            finally:
                if opts.get("dirty"):
                    _git(repo, "checkout", "--", "rtl/lsu.sv")
            runs.append((rec, work))
            runs_by_key[(campaign, test, opts.get("n", 1))] = rec
            executions[(campaign, test, opts.get("n", 1))] = rec["execution_id"]
    g = GraphStore()
    rtl.ingest_rtl(g, REPO_URL, rtl.scan_tree(repo))
    gitin.ingest_commits(g, REPO_URL, gitin.read_log(repo))
    new = []
    for rec, work in runs:
        res = records.ingest_record(g, rec, work)
        if res.status != "ingested":
            raise RuntimeError(f"fixture record {rec['execution_id']} not ingested: {res}")
        new.append(g.find("Execution", id=rec["execution_id"]))
    gitin.link_sources(g, repo, REPO_URL, new)
    design.annotate_failures(g, repo=REPO_URL, design=DESIGN, module_of=MODULE_OF,
                             provenance=ANNOTATION)
    return {"graph": g, "repo": repo, "commits": shas, "executions": executions,
            "labels": LABELS, "tmp": tmp, "runs": {r["execution_id"]: (r, w) for r, w in runs}}


def failure_of(world: Dict[str, Any], key: Tuple[str, str, int]) -> str:
    g = world["graph"]
    fid = g.find("Failure", execution=world["executions"][key], index=0)
    if not fid:
        raise KeyError(f"no failure for {key}")
    return fid


def cleanup(world: Dict[str, Any]) -> None:
    shutil.rmtree(world["tmp"], ignore_errors=True)
