"""E7: autonomous debugging and patch validation on fresh holdout faults.

    python -m research.day11.exp_patch --out DIR [--seeds 601-606]

For each fresh holdout history (``ava_graph.intel.holdout``, seeds never used
before Day 11) and each distinct fault event whose truth names a commit, the
harness takes one failing execution of that event and runs the Day 7 chain
unchanged: ``debug_failure`` -> ``patch.propose`` -> approval ->
``patch_validation.validate`` (isolated worktrees, patched run and unpatched
control, every test).  Truth (which file was mutated, from what to what) is
read only here, after the engine has finished.

Four conditions are scored on the same faults:

1. no automated debugging      nothing is proposed (reference: 0 fixes, 0 cost)
2. hypothesis only             is the investigated commit the injected one?
3. patch without validation    would accepting every proposed patch be right?
4. patch with validation       is a VALIDATED status given only to correct patches?

Plus two injected bad patches per history, built here from the truth: one that
restores the module and also breaks decode, and one that changes only a comment
line (no functional change).  Validation must not pass either.

"Correct" means: the diff touches only files the event mutated and restores
each of them to the pre-fault expression.  Everything is synthetic (design,
simulator, faults); VALIDATED_IN_AVAILABLE_ENVIRONMENT is a simulation result
on a Python stand-in simulator, not sign-off of any kind.
"""
from __future__ import annotations

import argparse
import collections
import json
import time
from pathlib import Path
from typing import Any, Dict, List

from ava_graph.intel import debug as D
from ava_graph.intel import holdout as HO
from ava_graph.intel import patch as P
from ava_graph.intel import patch_validation as PV

from . import common as C

ENGINEER = "engineer:day11-harness"
GOOD = {"VALIDATED_IN_AVAILABLE_ENVIRONMENT", "REQUIRES_HARDWARE_VALIDATION"}


def _seeds(s: str) -> List[int]:
    a, b = s.split("-") if "-" in s else (s, s)
    return list(range(int(a), int(b) + 1))


def correct(diff: str, ev: Dict[str, Any]) -> bool:
    touched = [ln[6:] for ln in diff.splitlines() if ln.startswith("+++ b/")]
    if not touched or any(f not in ev["mutated"] for f in touched):
        return False
    return all(f"+  assign y = {ev['mutated'][f]['from']};" in diff for f in touched)


def edit_diff(repo: Path, rev: str, edits: Dict[str, tuple], work: Path) -> str:
    wt = work / f"scratch-{time.perf_counter_ns()}"
    P.git(repo, "worktree", "add", "-q", "--detach", str(wt), rev)
    try:
        for f, (old, new) in edits.items():
            t = (wt / f).read_text(encoding="utf-8")
            if old not in t:
                raise ValueError(f"{f}: {old!r} not found")
            (wt / f).write_text(t.replace(old, new, 1), encoding="utf-8")
        return P.git(wt, "diff", "--no-color").stdout
    finally:
        P.remove_worktree(repo, wt)


def validate(pdir: Path, repo: Path, g, tmp: Path, tag: str) -> Dict[str, Any]:
    P.transition(pdir, ENGINEER, "approve_validation", {"note": "day11 harness"})
    t0 = time.perf_counter()
    v = PV.validate(pdir, repo, g, HO.make_runner(tmp / f"vr-{tag}"), HO.ingest, elaborate=HO.elaborate)
    return {"status": v["status"], "seconds": round(time.perf_counter() - t0, 2),
            "new_failures": v["steps"].get("7_new_failures"),
            "targeted": (v["steps"].get("3_targeted") or {}).get("outcome") if isinstance(
                v["steps"].get("3_targeted"), dict) else None}


def one_seed(seed: int) -> List[Dict[str, Any]]:
    w = HO.build(seed)
    tmp = Path(w["tmp"])
    rows: List[Dict[str, Any]] = []
    try:
        g, repo, truth = w["graph"], w["repo"], w["truth"]
        events = {e["commit"]: e for e in truth["events"] if e.get("commit")}
        seen = set()
        patches = tmp / "patches"
        for f in truth["failures"]:
            if f["expected"] != "commit" or f["commit"] in seen or f["commit"] not in events:
                continue
            seen.add(f["commit"])
            ev = events[f["commit"]]
            fid = g.find("Failure", execution=f["execution"], index=0)
            row: Dict[str, Any] = {"seed": seed, "class": f["class"], "test": f["test"],
                                   "mutated": ev["mutated"]}
            t0 = time.perf_counter()
            rep = D.debug_failure(g, fid)
            con = rep["conclusion"]
            row["investigation"] = {"tier": con["tier"], "kind": con["kind"],
                                    "commit_correct": bool(con.get("commit") and f["commit"].startswith(con["commit"][:12])),
                                    "seconds": round(time.perf_counter() - t0, 2)}
            res = P.propose(g, rep, repo, patches)
            row["proposed"] = bool(res.get("proposed"))
            if res.get("proposed"):
                pdir = Path(res["dir"])
                diff = (pdir / "patch.diff").read_text(encoding="utf-8")
                row["patch_correct"] = correct(diff, ev)
                row["validation"] = validate(pdir, repo, g, tmp, f"p{len(rows)}")
            else:
                row["why_not"] = res.get("why")
            rows.append(row)
            # injected bad patches, once per history, on the first regression-like event
            if len([r for r in rows if r.get("injected")]) == 0 and len(ev["mutated"]) == 1 \
                    and "rtl/decode.sv" not in ev["mutated"]:
                rev = P.git(repo, "rev-parse", rep["commit"]).stdout.strip()
                mod = next(iter(ev["mutated"]))
                frm, to = ev["mutated"][mod]["from"], ev["mutated"][mod]["to"]
                bad = edit_diff(repo, rev, {mod: (f"assign y = {to};", f"assign y = {frm};"),
                                            "rtl/decode.sv": ("assign y = a;", "assign y = a ^ 1;")}, tmp)
                noop = edit_diff(repo, rev, {mod: ("endmodule", "endmodule // reviewed")}, tmp)
                for kind, diff in (("fix_plus_decode_break", bad), ("comment_only", noop)):
                    rb = P.propose_from_diff(g, rep, repo, patches / kind, diff, origin=f"injected ({kind})",
                                             explanation=f"day11 injected {kind}", actor=ENGINEER)
                    rows.append({"seed": seed, "class": f["class"], "test": f["test"], "injected": kind,
                                 "patch_correct": False,
                                 "validation": validate(Path(rb["dir"]), repo, g, tmp, kind)})
        rows.append({"seed": seed, "refs_unchanged_note": "validation uses isolated worktrees",
                     "main_ref": P.git(repo, "rev-parse", "HEAD").stdout.strip()[:12], "summary_row": True})
        return rows
    finally:
        HO.cleanup(w)


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    real = [r for r in rows if not r.get("injected") and not r.get("summary_row")]
    inj = [r for r in rows if r.get("injected")]
    prop = [r for r in real if r.get("proposed")]
    hyp_ok = sum(r["investigation"]["commit_correct"] and r["investigation"]["tier"] in
                 ("confirmed", "strongly_supported") for r in real)
    val = [r for r in prop if "validation" in r]
    good = [r for r in val if r["validation"]["status"] in GOOD]
    return {
        "faults": len(real),
        "by_class": dict(collections.Counter(r["class"] for r in real)),
        "hypothesis_correct_and_decisive": C.rate(hyp_ok, len(real)),
        "patch_proposed": C.rate(len(prop), len(real)),
        "patch_correct_among_proposed": C.rate(sum(r["patch_correct"] for r in prop), len(prop)),
        "accept_unvalidated_wrong": C.rate(sum(not r["patch_correct"] for r in prop), len(prop)),
        "validated": C.rate(len(good), len(val)),
        "validated_but_incorrect (false fix acceptance)": C.rate(sum(not r["patch_correct"] for r in good), len(good)),
        "correct_but_not_validated (false rejection)": C.rate(
            sum(r["patch_correct"] and r["validation"]["status"] not in GOOD for r in val),
            sum(r["patch_correct"] for r in val)),
        "validation_status": dict(collections.Counter(r["validation"]["status"] for r in val)),
        "injected": {k: dict(collections.Counter(r["validation"]["status"] for r in inj if r["injected"] == k))
                     for k in sorted({r["injected"] for r in inj})},
        "injected_validated (must be 0)": C.rate(sum(r["validation"]["status"] in GOOD for r in inj), len(inj)),
        "validation_seconds_median": sorted(r["validation"]["seconds"] for r in val + inj)[len(val + inj) // 2]
        if val + inj else None,
        "not_proposed_reasons": dict(collections.Counter((r.get("why_not") or "")[:60] for r in real
                                                         if not r.get("proposed"))),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", default="601-606")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    rows: List[Dict[str, Any]] = []
    for sd in _seeds(a.seeds):
        rows += one_seed(sd)
        print(f"seed {sd} done ({time.perf_counter() - t0:.0f}s)", flush=True)
    res = {"experiment": "E7-debug-and-patch", "category": "synthetic controlled fixture",
           "revision": C.git_rev(), "environment": C.environment(), "seeds": _seeds(a.seeds),
           "summary": summarize(rows), "rows": rows, "seconds": round(time.perf_counter() - t0, 1)}
    C.write_json(Path(a.out) / "e7_patch.json", res)
    print(json.dumps(res["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
