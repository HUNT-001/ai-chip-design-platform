"""Validate a patch proposal with real runs, against a control, in isolated worktrees.

``validate(pdir, repo, g, runner, ingest)`` runs the sequence of the Day 7 brief:

1. applicability          ``git apply --check`` in a fresh worktree at the source revision
2. syntax / elaboration   ``elaborate(tree, files)``: the design's own front end if one is given;
                          otherwise Verilator or Icarus if installed; otherwise recorded as not executed
3. targeted tests         the failing test at the failing run's setup
4. recommended tests      ``recommend_tests`` for the modified files
5. broader tests          every test the graph knows
6. baseline comparison    the same tests on the unpatched source revision (control), same setup
7. new failures           control pass -> patched fail, for any test
8. provenance             every run is recorded and sealed by ``runner``; all runs are ingested
                          into a separate graph and compared with ``compare_executions``

Statuses:

* PATCH_NOT_TESTED                    no runner for this design here (handoff written instead)
* PATCH_REJECTED                      unsafe, tampered, does not apply, or fails the front end
* TESTS_FAILED                        the targeted test still fails, or any new failure appears
* PARTIALLY_VALIDATED                 targeted test fixed, no new failure, but a step did not run
                                      (no elaboration, a test not runnable) or a run was not strong
* VALIDATED_IN_AVAILABLE_ENVIRONMENT  every step ran here, the targeted test passes, nothing regressed
* REQUIRES_HARDWARE_VALIDATION        as above, but the patch touches hardware-facing files; simulation
                                      cannot stand in for the board

The disappearance of the original failure is never enough on its own: the
status needs the broader run and the control comparison too.  Approval
checkpoint: validation only starts in state APPROVED_FOR_VALIDATION.
"""
from __future__ import annotations

import json
import re
import shlex
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import queries as Q
from ..store import GraphStore
from . import history as H
from . import patch as P

STRONG = ("VERIFIED", "SUPPORTED", "FAILED")
# runner(tree, test, eid, setup) -> (sealed record, run dir); setup is the failing run's seed/tool/config
Runner = Callable[[Path, str, str, Dict[str, Any]], Tuple[Dict[str, Any], Path]]
Ingest = Callable[[List[Tuple[Dict[str, Any], Path]], Path], GraphStore]
Elaborate = Callable[[Path, List[str]], Dict[str, Any]]


def default_elaborate(tree: Path, files: List[str]) -> Dict[str, Any]:
    tool = next((t for t in ("verilator", "iverilog") if shutil.which(t)), None)
    hdl = [f for f in files if f.endswith((".sv", ".v", ".svh", ".vh"))]
    if not hdl:
        return {"executed": True, "ok": True, "tool": None, "detail": "no HDL file modified"}
    if not tool:
        return {"executed": False, "ok": None, "tool": None,
                "detail": "no Verilator or Icarus Verilog in this environment; not executed"}
    import subprocess
    cmd = ([tool, "--lint-only", "-Wno-fatal", *hdl] if tool == "verilator" else [tool, "-g2012", "-o",
                                                                                   "/dev/null", *hdl])
    p = subprocess.run(cmd, cwd=tree, capture_output=True, text=True, timeout=300)
    return {"executed": True, "ok": p.returncode == 0, "tool": tool, "command": cmd,
            "detail": (p.stderr or p.stdout)[-2000:]}


def _setup(g: GraphStore, execution: str) -> Dict[str, Any]:
    f = next(x for x in H.executions_of(g) if x["execution"] == execution)
    seed = f["seed"]
    if isinstance(seed, str) and seed.lstrip("-").isdigit():
        seed = int(seed)
    return {"seed": seed, "tools": dict(f["tools"] or {}),
            "config": Q.execution_brief(g, f["node"]).get("config") or {}}


def _all_tests(g: GraphStore) -> List[str]:
    return sorted(g.nodes[t]["props"]["id"] for t in g.of_kind("Test"))


def validate(pdir: Path, repo: Path, g: GraphStore, runner: Optional[Runner], ingest: Optional[Ingest],
             elaborate: Elaborate = default_elaborate, handoff: Optional[Callable[[Dict[str, Any], Path], Path]]
             = None, work: Optional[Path] = None) -> Dict[str, Any]:
    pdir = Path(pdir)
    try:
        rec = P.load(pdir)
    except P.PatchError as e:
        return _finish(pdir, None, "PATCH_REJECTED", {"tamper_or_log_check": str(e)}, record=False)
    if rec["state"] != "APPROVED_FOR_VALIDATION":
        raise P.PatchError(f"validation needs engineer approval first (state is {rec['state']})")
    steps: Dict[str, Any] = {}
    if rec.get("safety_problems"):
        steps["safety"] = rec["safety_problems"]
        return _finish(pdir, rec, "PATCH_REJECTED", steps)
    if runner is None or ingest is None:
        path = handoff(rec, pdir) if handoff else None
        steps["handoff"] = str(path) if path else None
        steps["why"] = "no runner for this design in this environment; nothing was executed"
        return _finish(pdir, rec, "PATCH_NOT_TESTED", steps)

    work = Path(work or tempfile.mkdtemp(prefix="ava-validate-"))
    pid = rec["patch_id"]
    rev = rec["source_revision"]
    wt_p, wt_c = work / "patched", work / "control"
    br_p, br_c = f"ava-validate/{pid}", f"ava-validate/{pid}-control"
    try:
        ok, detail = P.isolate(repo, rev, pdir / "patch.diff", wt_p, br_p)
        steps["1_applicability"] = {"applies": ok, "detail": detail}
        if not ok:
            return _finish(pdir, rec, "PATCH_REJECTED", steps)
        P.git(repo, "worktree", "add", "-q", "-b", br_c, str(wt_c), rev)
        el = elaborate(wt_p, rec["modified_files"])
        steps["2_elaboration"] = el
        if el.get("executed") and not el.get("ok"):
            return _finish(pdir, rec, "PATCH_REJECTED", steps)

        setup = _setup(g, rec["executions"][0])
        targeted = list(rec["tests"]["targeted"])
        recommended = [t for t in rec["tests"]["recommended"] if t not in targeted]
        broader = [t for t in _all_tests(g) if t not in targeted + recommended]
        runs: List[Tuple[Dict[str, Any], Path]] = []
        rows: Dict[str, Dict[str, Any]] = {}
        for group, tests in (("3_targeted", targeted), ("4_recommended", recommended), ("5_broader", broader)):
            for t in tests:
                row = {"test": t, "group": group}
                for side, tree in (("control", wt_c), ("patched", wt_p)):
                    eid = f"{pid}-{side}-{t}"
                    try:
                        r, d = runner(tree, t, eid, setup)
                    except Exception as e:  # a test that cannot run here is recorded, not hidden
                        row[side] = {"execution": eid, "outcome": None, "error": f"{type(e).__name__}: {e}"}
                        continue
                    runs.append((r, d))
                    ex = r.get("execution") or {}
                    row[side] = {"execution": eid, "outcome": ex.get("outcome"), "record_digest": r.get("record_digest")}
                rows[t] = row
        g2 = ingest(runs, wt_p) if runs else None
        trusts = {}
        if g2:
            for f in H.executions_of(g2):
                trusts[f["execution"]] = (f["trust"], f["dirty"], (f["commit"] or "")[:12])
        for t, row in rows.items():
            for side in ("control", "patched"):
                if row.get(side, {}).get("execution") in trusts:
                    tr, dirty, c = trusts[row[side]["execution"]]
                    row[side].update(trust=tr, dirty=dirty, commit=c)
            c, p = row.get("control", {}), row.get("patched", {})
            if g2 and c.get("trust") and p.get("trust"):
                cmp = H.compare_executions(g2, c["execution"], p["execution"])
                row["comparison"] = {k: cmp.get(k) for k in ("status", "differences") if k in cmp}
        steps["6_comparison"] = list(rows.values())
        new_fail = [t for t, r in rows.items()
                    if r.get("control", {}).get("outcome") == "pass" and r.get("patched", {}).get("outcome") == "fail"]
        steps["7_new_failures"] = new_fail
        not_run = [f"{t}:{s}" for t, r in rows.items() for s in ("control", "patched")
                   if r.get(s, {}).get("outcome") is None]
        weak = [r[s]["execution"] for r in rows.values() for s in ("control", "patched")
                if r.get(s, {}).get("trust") and (r[s]["trust"] not in STRONG or r[s]["dirty"] is not False)]
        steps["8_provenance"] = {"runs": len(runs), "not_run": not_run, "weak_or_dirty": weak,
                                 "patched_commit": P.git(wt_p, "rev-parse", "HEAD").stdout.strip(),
                                 "source_revision": rev}
        tgt = [rows[t]["patched"].get("outcome") for t in targeted if t in rows]
        if any(o != "pass" for o in tgt) or new_fail:
            status = "TESTS_FAILED"
        elif not_run or weak or not el.get("executed"):
            status = "PARTIALLY_VALIDATED"
        elif rec.get("hardware_targets"):
            status = "REQUIRES_HARDWARE_VALIDATION"
        else:
            status = "VALIDATED_IN_AVAILABLE_ENVIRONMENT"
        (pdir / "runs").mkdir(exist_ok=True)
        for r, _ in runs:
            (pdir / "runs" / f"{r['execution_id']}.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        return _finish(pdir, rec, status, steps)
    finally:
        for wt, br in ((wt_p, br_p), (wt_c, br_c)):
            P.remove_worktree(repo, wt, br)
        shutil.rmtree(work, ignore_errors=True)


def _finish(pdir: Path, rec: Optional[Dict[str, Any]], status: str, steps: Dict[str, Any],
            record: bool = True) -> Dict[str, Any]:
    out = {"schema": "ava-patch-validation/1.0", "patch_id": rec["patch_id"] if rec else pdir.name,
           "status": status, "steps": steps,
           "hardware_executed": False,
           "note": "simulation results only; no hardware was used"}
    (pdir / "validation.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    if record and rec and status == "PATCH_NOT_TESTED":
        # nothing ran: log the handoff but stay APPROVED_FOR_VALIDATION, so the patch can still be
        # validated with a runner or rejected; a patch that never ran can never be accepted
        P.append_log(pdir / "audit.jsonl", "system", "handoff", {"status": status, "from": rec["state"],
                                                                 "to": rec["state"]})
    elif record and rec:
        P.transition(pdir, "system", "validate", {"status": status})
    return out


HANDOFF = r'''#!/usr/bin/env bash
# Local validation handoff for patch {pid}.  Generated, NOT executed by AVA.
# Run from the repository root on a machine with the tools installed (WSL on
# Windows is fine).  Nothing here pushes, merges or touches your main worktree.
set -euo pipefail
PID={pid}
REV={rev}
WT=../ava-validate-$PID
CTL=../ava-control-$PID
PATCH="{patch}"
git worktree add -b ava-validate/$PID "$WT" "$REV"
git worktree add --detach "$CTL" "$REV"
git -C "$WT" apply --check "$PATCH"
git -C "$WT" apply "$PATCH"
git -C "$WT" -c user.name=ava-patch-engine -c user.email=ava-patch@localhost.invalid \
    commit -qam "ava-patch $PID (local, unreviewed)"
# 1. elaboration of the modified files
{lint}
# 2. targeted, recommended and broader tests, patched and unpatched, same setup
#    (edit TESTS if your flow names tests differently)
{tests}
# 3. ingest the sealed records of both runs into a graph copy and compare:
#    python -m ava_graph update --graph patched.json --records work/  (then compare_executions)
echo "done: inspect the outputs above; record the status with"
echo "  python -m ava_graph patch decide --dir {pdir} --decision accept|reject --engineer <you>"
# cleanup when finished:
#   git worktree remove --force "$WT"; git worktree remove --force "$CTL"; git branch -D ava-validate/$PID
'''


def handoff_script(rec: Dict[str, Any], pdir: Path) -> Path:
    """Write a reproducible local validation script for a design with no runner here."""
    hdl = [f for f in rec["modified_files"] if f.endswith((".sv", ".v"))]
    lint = (f'(cd "$WT" && verilator --lint-only -Wno-fatal {" ".join(shlex.quote(f) for f in hdl)})' if hdl else
            "# no HDL file modified")
    ibex = any("ibex" in f.lower() for f in rec["modified_files"])
    tests = ("(cd \"$WT\" && bash validation/ibex/build_ibex.sh && bash validation/ibex/build_programs.sh "
             "&& bash validation/ibex/run_ibex.sh)\n"
             "(cd \"$CTL\" && bash validation/ibex/build_ibex.sh && bash validation/ibex/build_programs.sh && "
             "bash validation/ibex/run_ibex.sh)") if ibex else \
        "# TESTS=" + " ".join(re.sub(r"[^A-Za-z0-9_.:-]", "_", x) for x in dict.fromkeys(
            rec["tests"]["targeted"] + rec["tests"]["recommended"])) + "\n# run each in $WT (patched) and in $CTL (unpatched), with the failing run's seed, tools and config"
    diff = (pdir / "patch.diff")
    patch = diff.as_posix() if diff.is_absolute() else "$(pwd)/" + diff.as_posix()
    path = pdir / "handoff_validate.sh"
    # bytes, so bash gets LF line endings even when this runs on Windows
    path.write_bytes(HANDOFF.format(pid=rec["patch_id"], rev=rec["source_revision"], pdir=pdir.as_posix(), patch=patch,
                                    lint=lint, tests=tests).encode("utf-8"))
    return path
