"""The Day 8 fixture design ("tinysoc-c") and its runner.

It extends the Day 7 holdout design (``intel.holdout``) with what campaign work
needs and that design lacks:

* two smoke tests (``t-decode``, ``t-agu``) that the other tests depend on;
* a vector count per test, so run times differ and are *measured*, not assigned;
* a resource need per test (simulator licences, a large-memory slot);
* functional coverage bins, written by the simulator as ``coverage_summary.json``
  for the tests whose bench is instrumented, and absent for the others;
* a test catalog (``CATALOG``): dependencies, resources, sign-off tests.  It is
  an input the planner reads, like a testlist file, not something inferred.

Every record is a real ``ava-evidence/1.0`` record of a real process.  The design,
the simulator and the faults are synthetic: nothing here says anything about real
silicon, Verilator, Spike or an FPGA.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ava_evidence import manifest as m

from ..ingest import design, records, rtl
from ..ingest import git as gitin
from ..store import GraphStore
from ..intel import holdout as HO
from ..intel import scenarios as SC

REPO_URL = "test://tinysoc-c"
DESIGN = "fixture/tinysoc-c@1"
ANNOTATION = "annotation:fixture-tinysoc-c@1"
TOOL = "tinysim-c"
EXPR = dict(HO.EXPR, mul="a * b")   # the holdout's latent 16-bit truncation is removed here
JITTERED = {"t-mul"}
# For t-mul the operand range is drawn from a hash of the execution id, written to a file
# the record does not declare as an input.  Two runs at the same recorded setup (seed,
# configuration, tool, inputs, sources) can then see different operands: this models an
# unrecorded source of run-to-run nondeterminism.  It is reproducible given the execution id.

# test -> (chain, reference op, mnemonic)
TESTS: Dict[str, Tuple[List[str], str, str]] = {
    "t-decode": (["decode"], "id", "nop"),
    "t-agu": (["agu"], "add", "auipc"),
    **{t: (v[0], v[1], v[2]) for t, v in HO.TESTS.items()},
}
NAMES = sorted(TESTS)
MODULE_OF = dict(HO.MODULE_OF, nop="decode", auipc="agu")
VECTORS = {"t-decode": 64, "t-agu": 64, "t-add": 3000, "t-addi": 3000, "t-sub": 6000, "t-and": 6000,
           "t-sll": 12000, "t-mul": 40000, "t-lw": 9000, "t-sw": 9000, "t-csr": 1500}
INSTRUMENTED = {"t-decode", "t-agu", "t-add", "t-addi", "t-sub", "t-and", "t-sll", "t-mul", "t-csr"}

CATALOG: Dict[str, Any] = {
    "schema": "ava-test-catalog/1.0",
    "design": DESIGN,
    "note": "fixture catalog: dependencies, resources and sign-off tests are declared here, not inferred",
    "resources": {"tinysim": 2, "bigmem": 1},
    "tests": {t: {"requires": (["t-decode"] if TESTS[t][0][0] == "decode" and t != "t-decode" else
                               ["t-agu"] if TESTS[t][0][0] == "agu" and t != "t-agu" else []),
                  "resources": {"tinysim": 1, **({"bigmem": 1} if t == "t-mul" else {})},
                  "signoff": t in ("t-decode", "t-csr"),
                  "runner": "fixture"} for t in NAMES},
}

SIM = HO.SIM.replace(
    'vec = [(rng.randint(0, hi), rng.randint(0, hi)) for _ in range(16)]',
    'try:\n'
    '    hi = M if json.load(open("jitter.json", encoding="utf-8"))["j"] % 2 else 255\n'
    'except FileNotFoundError:\n'
    '    pass\n'
    'vec = [(rng.randint(0, hi), rng.randint(0, hi)) for _ in range(spec.get("vectors", 16))]',
).replace(
    'REF = {"add": lambda a, b: a + b,',
    'REF = {"id": lambda a, b: a, "add": lambda a, b: a + b,',
).replace(
    'shutil.copyfile("fail.json" if bad else "pass.json", "bug_report.json")',
    'shutil.copyfile("fail.json" if bad else "pass.json", "bug_report.json")\n'
    'if spec.get("instrumented"):\n'
    '    bins = {"a_zero": any(a == 0 for a, b in vec), "b_zero": any(b == 0 for a, b in vec),\n'
    '            "a_gt_b": any(a > b for a, b in vec), "a_lt_b": any(a < b for a, b in vec),\n'
    '            "a_eq_b": any(a == b for a, b in vec), "a_msb": any(a >> 31 for a, b in vec),\n'
    '            "b_ge_32": any(b >= 32 for a, b in vec), "wide": any(a > 0xFFFF for a, b in vec)}\n'
    '    json.dump({"covered_bins": sorted(k for k, v in bins.items() if v), "total_bins": sorted(bins)},\n'
    '              open("coverage_summary.json", "w", encoding="utf-8"))',
)
assert "spec.get(\"vectors\"" in SIM and "coverage_summary" in SIM and '"id": lambda' in SIM


ISOLATION = {"cpu_s": 60, "memory_mb": 1024, "file_mb": 64}  # process limits for fixture runs (not a sandbox)


def run_test(tmp: Path, repo: Path, eid: str, campaign: str, test: str, *, seed: int = 1,
             config: Optional[Dict[str, Any]] = None, tool: str = "3.0", timeout: int = 120
             ) -> Tuple[Dict[str, Any], Path]:
    """Run one tinysoc-c test against the working tree of ``repo``; return the sealed record."""
    chain, op, mnem = TESTS[test]
    work = Path(tmp) / "runs" / eid
    if work.exists():
        shutil.rmtree(work)
    for mod in chain:
        SC._write(work / "_src" / "rtl" / f"{mod}.sv", (Path(repo) / "rtl" / f"{mod}.sv").read_text(encoding="utf-8"))
    spec = {"chain": chain, "op": op, "seed": seed, "vectors": VECTORS[test], "instrumented": test in INSTRUMENTED}
    SC._write(work / "spec.json", json.dumps(spec))
    if test in JITTERED:  # deliberately not a declared input: it stands for an unrecorded factor
        SC._write(work / "jitter.json", json.dumps({"j": int(hashlib.sha256(eid.encode()).hexdigest()[:8], 16)}))
    SC._write(work / "config.json", json.dumps(config or {}))
    SC._write(work / "tool.json", json.dumps({"version": tool, "fails_from": None}))
    SC._write(work / "fail.json", json.dumps(_report(test), indent=1))
    SC._write(work / "pass.json", json.dumps(SC._pass_report(test if test in HO.TESTS else "t-add"), indent=1))
    SC._write(work / "sim.py", SIM)
    rec = m.new_record(activity="comparison", test_id=test, execution_id=eid, campaign_id=campaign,
                       seed=seed, test_config={"design": DESIGN, "bench": test, **(config or {})})
    outs = ["bug_report.json"] + (["coverage_summary.json"] if test in INSTRUMENTED else [])
    rec = m.run_and_record(rec, ["{python}", "sim.py"], work,
                           inputs=["spec.json", "config.json", "tool.json", "fail.json", "pass.json", "sim.py"],
                           sources=[f"_src/rtl/{mod}.sv" for mod in chain], outputs=outs,
                           repo=repo, tools=[{"name": TOOL, "version": tool}], timeout=timeout,
                           isolation=ISOLATION)
    rec["source"]["repo"] = REPO_URL
    return m.seal(rec), work


def _report(test: str) -> Dict[str, Any]:
    if test in HO.TESTS:
        return HO._report(test)
    saved = SC.FAILS.get("t-add")
    SC.FAILS["t-add"] = ("REGMISMATCH", "addi x5,x6,0" if test == "t-decode" else "auipc x5,0", "0x00030293")
    try:
        doc = SC._report("t-add")
    finally:
        if saved is None:
            del SC.FAILS["t-add"]
        else:
            SC.FAILS["t-add"] = saved
    return doc


def core_text() -> str:
    """A top module that instantiates every block, so module dependencies are real edges."""
    insts = "\n".join(f"  {k} u_{k}(.a(a), .b(b), .y(y_{k}));" for k in EXPR)
    wires = "\n".join(f"  wire [31:0] y_{k};" for k in EXPR)
    return (f"module core(input [31:0] a, input [31:0] b, output [31:0] y);\n{wires}\n{insts}\n"
            f"  assign y = y_decode;\nendmodule\n")


def init_repo(tmp: Path) -> Path:
    repo = Path(tmp) / "repo"
    repo.mkdir(parents=True)
    SC._git(repo, "init", "-q")
    SC._git(repo, "config", "core.autocrlf", "false")
    commit(repo, {f"rtl/{k}.sv": HO.rtl_text(k, v) for k, v in EXPR.items()} | {"rtl/core.sv": core_text(), "README.md": "tinysoc-c\n"},
           1, "initial")
    return repo


def commit(repo: Path, files: Dict[str, str], step: int, subject: str = "update") -> str:
    """Commit ``files``; ``step`` orders commits in time (one hour apart, any count)."""
    for path, text in files.items():
        SC._write(Path(repo) / path, text)
    SC._git(repo, "add", "--", *files)
    when = (datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(hours=step)).strftime("%Y-%m-%dT%H:%M:%SZ")
    env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-q", "-m", subject],
                   cwd=repo, check=True, capture_output=True, text=True, env=env)
    return SC._git(repo, "rev-parse", "HEAD")


def ingest(runs: List[Tuple[Dict[str, Any], Path]], repo: Path, g: Optional[GraphStore] = None) -> GraphStore:
    g = g or GraphStore()
    rtl.ingest_rtl(g, REPO_URL, rtl.scan_tree(repo))
    gitin.ingest_commits(g, REPO_URL, gitin.read_log(repo))
    new = []
    for rec, work in runs:
        res = records.ingest_record(g, rec, work)
        if res.status not in ("ingested", "unchanged"):
            raise RuntimeError(f"record {rec['execution_id']} not ingested: {res}")
        new.append(g.find("Execution", id=rec["execution_id"]))
    gitin.link_sources(g, repo, REPO_URL, new)
    design.annotate_failures(g, repo=REPO_URL, design=DESIGN, module_of=MODULE_OF, provenance=ANNOTATION)
    return g


def make_runner(rundir: Path, repo: Path):
    """A scheduler runner: ``run(task) -> (record, run_dir)`` against the working tree of ``repo``."""
    def run(task: Dict[str, Any]) -> Tuple[Dict[str, Any], Path]:
        return run_test(rundir, repo, task["execution_id"], task["campaign_id"], task["test"],
                        seed=task.get("seed") or 1, config=task.get("config"))
    run.kind = "fixture"  # type: ignore[attr-defined]
    run.external = False  # type: ignore[attr-defined]
    return run


def tmpdir(prefix: str = "ava-day8-") -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix))
