#!/usr/bin/env python3
"""Build the sample dataset: a real AGENT_D campaign on fault-injected Ibex traces,
run at several revisions of this repository.

What runs, and what is real:

* The inputs are the round-1 Ibex/Spike recordings in ``validation/ibex/fixtures``
  (real simulator output, checked against PROVENANCE.md), converted with the
  same converters the live flow uses.
* Each test applies one row of the mutation table (``run_mutations._mutant``)
  to the RTL or ISS side.  So every failure in this dataset is an injected
  trace fault, not an RTL bug.  The row name says which fault, which is the
  ground truth the root-cause report can be checked against.
* Each execution is the real AGENT_D command line, run at one revision of the
  repository (a ``git worktree`` of that commit), recorded and sealed by
  ``ava_evidence.manifest.run_and_record`` with AVA's exit semantics.  The
  outcome comes from the process exit status, never from its output.

The mutants are built once, by the current tree, so every revision compares
the same bytes; only the comparator changes between revisions.  That makes
the revision series a real regression history of the comparator.

Usage:
  python -m ava_graph.sample.ibex_campaign --out DIR [--revisions SHA ...]
         [--programs P ...] [--rows R ...] [--keep-worktrees]
Writes DIR/<rev7>/<program>/<row>/{rtl.jsonl,iss.jsonl,bug_report.json,
execution_record.json} and DIR/campaign.json (what ran, no timestamps).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ava_evidence import manifest as m          # noqa: E402

IBEX = REPO / "validation" / "ibex"
CAMPAIGN_ID = "ibex-trace-mutations"
# Revisions of AGENT_D/compare_commitlogs.py that accept --rtl-ended, each one
# a change to what the comparator checks (git log -- AGENT_D/compare_commitlogs.py).
SOURCES = ("AGENT_D/compare_commitlogs.py",)
DEFAULT_REVISIONS = ("c344dd40", "92a37751", "a67861e0", "da660a4f", "670b827b", "HEAD")


def _load(name: str, path: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


def _git(*args: str, cwd: Path = REPO) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def build_mutants(programs: Sequence[str], rows: Optional[Sequence[str]], out: Path
                  ) -> Dict[str, Dict[str, Any]]:
    """``{program: {row: (rtl, iss) | reason}}`` built by the current tree."""
    replay = _load("g_replay", IBEX / "replay_evidence.py")
    rm = _load("g_run_mutations", IBEX / "run_mutations.py")
    pairs = out / "_pairs"
    pairs.mkdir(parents=True, exist_ok=True)
    problems = replay.check_fixtures(IBEX / "fixtures", IBEX / "PROVENANCE.md")[1]
    if problems:
        raise SystemExit(f"fixtures do not match PROVENANCE.md: {problems}")
    replay.convert_pairs(IBEX / "fixtures", pairs)
    result: Dict[str, Dict[str, Any]] = {}
    for prog in programs:
        rtl = rm._read_log(pairs / f"{prog}.ibex.jsonl")
        iss = rm._read_log(pairs / f"{prog}.spike.jsonl")
        result[prog] = {"base": (rtl, iss)}
        for row in rows or rm.all_rows():
            why = rm.no_record_of_kind(rtl, iss, row)
            if why:
                result[prog][row] = why
                continue
            try:
                result[prog][row] = rm._mutant(rtl, iss, row)
            except ValueError as exc:
                result[prog][row] = str(exc)
    return result


def _write_log(path: Path, log: List[Dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(e) + "\n" for e in log), encoding="utf-8", newline="\n")


def run_one(rev_tree: Path, workdir: Path, prog: str, row: str, pair, rtl_ended) -> Dict[str, Any]:
    workdir.mkdir(parents=True, exist_ok=True)
    rtl, iss = pair
    _write_log(workdir / "rtl.jsonl", rtl)
    _write_log(workdir / "iss.jsonl", iss)
    # the comparator's source as it was at this revision, kept with the run so
    # the record stays re-hashable after the worktree is gone; _src/<repo path>
    for rel in SOURCES:
        dst = workdir / "_src" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(rev_tree / rel, dst)
    rec = m.new_record(activity="comparison", test_id=f"ibex-mut:{prog}:{row}",
                       campaign_id=CAMPAIGN_ID,
                       test_config={"program": prog, "mutation": row, "comparator": "agent_d",
                                    "channel": "text", "design": "lowRISC/ibex@041098fe"})
    cmd = ["{python}", "{repo}/AGENT_D/compare_commitlogs.py", "rtl.jsonl", "iss.jsonl",
           "--all", "--max-mismatches", "0", "--quiet", "--bug-report", "bug_report.json",
           "--rtl-ended", json.dumps(rtl_ended)]
    rec = m.run_and_record(rec, cmd, workdir, inputs=["rtl.jsonl", "iss.jsonl"],
                           sources=[f"_src/{rel}" for rel in SOURCES], outputs=["bug_report.json"],
                           repo=rev_tree, timeout=300, exit_semantics="ava")
    (workdir / "execution_record.json").write_bytes(m.dumps(rec))
    return {"execution_id": rec["execution_id"], "exit": rec["execution"]["exit_status"],
            "outcome": rec["execution"]["outcome"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--revisions", nargs="+", default=list(DEFAULT_REVISIONS))
    ap.add_argument("--programs", nargs="+", default=["arith_branch", "muldiv", "loadstore", "csr"])
    ap.add_argument("--rows", nargs="+", default=None)
    ap.add_argument("--keep-worktrees", action="store_true")
    a = ap.parse_args(argv)
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cmp_ = _load("g_compare", IBEX / "compare.py")
    mutants = build_mutants(a.programs, a.rows, out)
    summary: Dict[str, Any] = {"campaign": CAMPAIGN_ID, "kind": "fault-injected traces, not RTL bugs",
                               "programs": a.programs, "revisions": {}, "not_expressible": {}}
    for prog, rows in mutants.items():
        for row, v in rows.items():
            if isinstance(v, str):
                summary["not_expressible"].setdefault(prog, {})[row] = v
    wt_root = Path(tempfile.mkdtemp(prefix="ava-graph-revs-"))
    try:
        for rev in a.revisions:
            sha = _git("rev-parse", f"{rev}^{{commit}}")
            tree = wt_root / sha[:12]
            _git("worktree", "add", "--detach", str(tree), sha)
            results: Dict[str, Any] = {}
            for prog, rows in mutants.items():
                for row, pair in rows.items():
                    if isinstance(pair, str):
                        continue
                    wd = out / sha[:12] / prog / row
                    if wd.exists():
                        shutil.rmtree(wd)
                    results[f"{prog}:{row}"] = run_one(tree, wd, prog, row, pair,
                                                       cmp_.IBEX_RTL_ENDED)["outcome"]
            summary["revisions"][sha] = {"subject": _git("log", "-1", "--format=%s", sha),
                                         "outcomes": dict(sorted(results.items()))}
            if not a.keep_worktrees:
                _git("worktree", "remove", "--force", str(tree))
            print(f"{sha[:12]}: {sum(1 for o in results.values() if o == 'fail')} fail, "
                  f"{sum(1 for o in results.values() if o == 'pass')} pass, "
                  f"{sum(1 for o in results.values() if o not in ('pass', 'fail'))} other",
                  flush=True)
    finally:
        if not a.keep_worktrees:
            shutil.rmtree(wt_root, ignore_errors=True)
            _git("worktree", "prune")
    (out / "campaign.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                                       encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
