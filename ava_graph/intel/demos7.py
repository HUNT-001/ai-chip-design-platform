"""Regenerate the Day 7 demonstration outputs.

    python -m ava_graph.intel.demos7 --out docs/day7/demo [--sample sample_graph.json]

Every run below is a real process run on the synthetic ``tinysoc`` design (a
Python reference simulator, not an HDL simulator); nothing here used Verilator,
Spike, Vivado or hardware.  The engineer approvals are recorded by this script
as ``engineer:demo-script`` to exercise the approval checkpoints; in use they
come from a person through the CLI or the API.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from ..store import GraphStore
from . import debug as D
from . import holdout as HO
from . import patch as P
from . import patch_validation as PV

SEED = 201
CLASSES = ["regression", "tool_change", "missing_provenance"]
ENGINEER = "engineer:demo-script"


def _scrub(obj: Any, tmp: str) -> Any:
    return json.loads(json.dumps(obj, default=str).replace(tmp, "<tmp>"))


def _w(out: Path, name: str, obj: Any, tmp: str) -> None:
    p = out / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, str):
        p.write_text(obj.replace(tmp, "<tmp>"), encoding="utf-8")
    else:
        p.write_text(json.dumps(_scrub(obj, tmp), indent=1) + "\n", encoding="utf-8")


def _copy_patch(pdir: Path, out: Path, name: str) -> None:
    dst = out / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(pdir, dst)


def _edit_diff(repo: Path, rev: str, edits: dict, work: Path) -> str:
    """Make a diff against ``rev`` by editing files in a throwaway worktree."""
    wt = work / "scratch"
    P.git(repo, "worktree", "add", "-q", "--detach", str(wt), rev)
    try:
        for f, (old, new) in edits.items():
            t = (wt / f).read_text(encoding="utf-8")
            assert old in t, (f, old)
            (wt / f).write_text(t.replace(old, new), encoding="utf-8")
        return P.git(wt, "diff", "--no-color").stdout
    finally:
        P.remove_worktree(repo, wt)


def fixture(out: Path) -> None:
    w = HO.build(SEED, classes=CLASSES)
    tmp = str(w["tmp"])
    try:
        g, repo, truth = w["graph"], w["repo"], w["truth"]
        ev = next(e for e in truth["events"] if e["class"] == "regression")
        f = next(x for x in truth["failures"] if x["class"] == "regression")
        fid = g.find("Failure", execution=f["execution"], index=0)
        rep = D.debug_failure(g, fid)
        _w(out, "demo1_investigation.json", rep, tmp)
        _w(out, "demo1_investigation.md", D.render_markdown(rep), tmp)
        for cls in ("tool_change", "missing_provenance"):
            x = next(y for y in truth["failures"] if y["class"] == cls)
            r = D.debug_failure(g, g.find("Failure", execution=x["execution"], index=0))
            _w(out, f"demo1_investigation_{cls}.md", D.render_markdown(r), tmp)
        # what the generator did, kept apart from everything the engine read
        _w(out, "ground_truth_for_the_demo.json", {"event": ev, "failure": f,
                                                   "note": "never given to the engine; shown here to check it"},
           tmp)

        patches = Path(tmp) / "patches"
        before = P.refs_snapshot(repo)
        res = P.propose(g, rep, repo, patches)
        pdir = Path(res["dir"])
        P.transition(pdir, ENGINEER, "approve_validation", {"note": "demo"})
        refused = None
        try:
            PV.validate(pdir, repo, g, HO.make_runner(Path(tmp) / "vr0"), HO.ingest, elaborate=HO.elaborate)
        except P.PatchError as e:  # pragma: no cover - not reached, kept for symmetry
            refused = str(e)
        good = json.loads((pdir / "validation.json").read_text(encoding="utf-8"))
        after = P.refs_snapshot(repo)
        _copy_patch(pdir, out, "demo2_patch_revert")
        _w(out, "demo2_isolation_check.json", {
            "refs_before": before, "refs_after": after, "unchanged": before == after,
            "branches_after": P.git(repo, "branch", "--list").stdout.split(),
            "worktrees_after": P.git(repo, "worktree", "list").stdout.splitlines(),
            "note": "ava-patch and ava-validate branches and worktrees are removed after validation; "
                    "main and every other ref are compared before and after"}, tmp)
        _w(out, "demo3_validation_good_patch.json", good, tmp)

        rev = P.git(repo, "rev-parse", rep["commit"]).stdout.strip()
        mod = next(iter(ev["mutated"]))
        frm, to = ev["mutated"][mod]["from"], ev["mutated"][mod]["to"]
        # a deliberately bad patch: fixes the failing module but also breaks decode
        bad = _edit_diff(repo, rev, {mod: (f"assign y = {to};", f"assign y = {frm};"),
                                     "rtl/decode.sv": ("assign y = a;", "assign y = a ^ 1;")}, Path(tmp))
        rb = P.propose_from_diff(g, rep, repo, patches, bad, origin="hand-written (deliberately bad, demo)",
                                 explanation="restores the module and also changes decode", actor=ENGINEER)
        P.transition(Path(rb["dir"]), ENGINEER, "approve_validation")
        vb = PV.validate(Path(rb["dir"]), repo, g, HO.make_runner(Path(tmp) / "vr1"), HO.ingest,
                         elaborate=HO.elaborate)
        _copy_patch(Path(rb["dir"]), out, "demo3_patch_bad")
        _w(out, "demo3_validation_bad_patch.json", vb, tmp)
        # a patch written against the wrong text: does not apply
        stale = (f"diff --git a/{mod} b/{mod}\n--- a/{mod}\n+++ b/{mod}\n@@ -1,3 +1,3 @@\n"
                 f" module {Path(mod).stem}(input [31:0] a, input [31:0] b, output [31:0] y);\n"
                 f"-  assign y = a + b + b;\n+  assign y = {frm};\n endmodule\n")
        rs = P.propose_from_diff(g, rep, repo, patches, stale, origin="hand-written (stale, demo)",
                                 explanation="written against text that is not in the source revision",
                                 actor=ENGINEER)
        P.transition(Path(rs["dir"]), ENGINEER, "approve_validation")
        vs = PV.validate(Path(rs["dir"]), repo, g, HO.make_runner(Path(tmp) / "vr2"), HO.ingest,
                         elaborate=HO.elaborate)
        _w(out, "demo3_validation_stale_patch.json", vs, tmp)
        # tampering after approval, and validation before approval
        alt = _edit_diff(repo, rev, {mod: (f"assign y = {to};", f"assign y = {frm};")}, Path(tmp))
        rt = P.propose_from_diff(g, rep, repo, patches / "t", alt, origin="hand-written (tamper demo)",
                                 explanation="same fix; the file is edited after approval", actor=ENGINEER)
        try:
            PV.validate(Path(rt["dir"]), repo, g, HO.make_runner(Path(tmp) / "vr3"), HO.ingest)
        except P.PatchError as e:
            refused = str(e)
        P.transition(Path(rt["dir"]), ENGINEER, "approve_validation")
        with (Path(rt["dir"]) / "patch.diff").open("a", encoding="utf-8") as fh:
            fh.write("\n")
        vt = PV.validate(Path(rt["dir"]), repo, g, HO.make_runner(Path(tmp) / "vr4"), HO.ingest)
        # no runner here: the handoff path
        rn = P.propose_from_diff(g, rep, repo, patches / "n", alt, origin="same fix, no runner (demo)",
                                 explanation="what happens on a design this environment cannot run",
                                 actor=ENGINEER)
        P.transition(Path(rn["dir"]), ENGINEER, "approve_validation")
        vn = PV.validate(Path(rn["dir"]), repo, g, None, None, handoff=PV.handoff_script)
        _w(out, "demo3_handoff_validate.sh", (Path(rn["dir"]) / "handoff_validate.sh").read_text(encoding="utf-8"),
           tmp)
        decision = P.transition(pdir, ENGINEER, "accept", {"note": "demo; nothing is merged"})
        _w(out, "demo3_summary.json", {
            "good_patch": good["status"], "bad_patch": vb["status"], "bad_patch_new_failures": vb["steps"].get(
                "7_new_failures"), "stale_patch": vs["status"], "tampered_patch": vt["status"],
            "tamper_detail": vt["steps"], "validation_before_approval": refused,
            "no_runner": vn["status"], "decision_on_good_patch": decision,
            "audit_chain_good_patch": P.verify_log(pdir / "audit.jsonl"),
            "source_revision": rev[:12],
        }, tmp)
        _copy_patch(pdir, out, "demo2_patch_revert")
    finally:
        HO.cleanup(w)


def real(out: Path, sample: Path) -> None:
    """The Day 4 Ibex sample: an injected fault named in the run's configuration."""
    g = GraphStore.load(sample)
    from . import history as H
    from .. import queries as Q
    for x in sorted(g.of_kind("Execution")):
        if Q.origin(Q.execution_brief(g, x)) and g.out(x, "EXECUTION_RUNS_TEST"):
            fs = Q.failures_of_execution(g, x)
            if fs:
                rep = D.debug_failure(g, fs[0])
                _w(out, "demo4_real_ibex_investigation.md", D.render_markdown(rep), "\0")
                _w(out, "demo4_real_ibex_investigation.json", rep, "\0")
                con = rep["conclusion"]
                if con["kind"] == "commit":
                    res = {"proposed": False, "why": "the Ibex checkout is not in this environment; "
                           "run `python -m ava_graph patch propose` next to it"}
                else:
                    res = P.propose(g, rep, Path("/nonexistent"), out / "unused")
                _w(out, "demo4_real_ibex_patch_proposal.json", res, "\0")
                return
    _w(out, "demo4_real_ibex_investigation.md", "no execution with an injected configuration fault\n", "\0")
    del H


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--sample", type=Path, default=None)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    fixture(a.out)
    if a.sample:
        real(a.out, a.sample)
    return 0


if __name__ == "__main__":
    sys.exit(main())
