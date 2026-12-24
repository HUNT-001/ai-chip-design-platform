"""Isolated validation of one candidate patch, baseline against patch, through the Day 15 planner.

    s = screen(cdir, repo, catalog, root, engineer, tests)          # the original failing tests only
    v = validate(cdir, repo, catalog_path, root, engineer, failing_tests, approved_by="Name")

Sequence (each step records ``executed`` and what it found; a step that could
not run is never reported as passed):

1. integrity and scope: the diff digest, the audit chain, the Day 7 diff checks and
   the Day 16 repair checks, again, on the stored bytes
2. isolation: ``intel.patch.isolate`` makes a worktree on a local ``ava-patch/<id>``
   branch at the failing revision and commits the patch there; every other ref and the
   main worktree are compared before and after
3. lint: ``verilator --lint-only`` on the design sources of the candidate tree
4. synthesis sanity: ``yosys synth -top <module>`` on the changed module (no timing, no
   implementation)
5. the Day 15 plan for (failing revision -> candidate commit): change impact, risk,
   mandatory tests; the group's original failing tests are added as mandatory
6. the plan runs through the Day 15 adaptive engine on the candidate worktree (expansion
   rules E1-E4 may add tests); no result from the failing revision is reused
7. the control: every test that settled on the candidate runs again at the failing
   revision, in its own worktree, so each comparison is between two runs of this validation
8. comparison per test: fixed, still failing, newly failing, unchanged, no verdict
9. formal: whether a formal test of the changed module ran, and its result

Outcomes: ``PATCH_VALIDATED_FOR_REVIEW`` (every original failing test passes,
nothing newly fails, the plan stopped at OBJECTIVES_MET, lint and synthesis ran
clean, and a formal test of the module, where the catalog has one, passed),
``PATCH_REJECTED`` (lint or compile failed, an original failure remains, or a
test newly fails), ``PATCH_VALIDATION_INCOMPLETE`` (a selected test has no
verdict, a tool is missing, or lint or synthesis could not run),
``PATCH_VALIDATION_INCONCLUSIVE`` (results disagree),
``PATCH_REQUIRES_ADDITIONAL_TESTING`` (some exposed objective has no
non-inferred test, or the module's formal test did not run).  A pass means the
candidate met the tested conditions; it is not a proof the design is correct.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ava_evidence import sandbox as SBX

from ..intel import patch as P
from ..planning import engine as E
from ..planning import knowledge as K
from ..planning import revdiff as D
from ..planning import service as SV
from ..vcampaign import tools as T
from . import repair as RP
from . import sandbox as SB

SCHEMA = "ava-patch-validation/1.0"
OUTCOMES = ("PATCH_VALIDATED_FOR_REVIEW", "PATCH_REJECTED", "PATCH_VALIDATION_INCOMPLETE",
            "PATCH_VALIDATION_INCONCLUSIVE", "PATCH_REQUIRES_ADDITIONAL_TESTING")
LIFECYCLE = {"PATCH_VALIDATED_FOR_REVIEW": "validation_passed", "PATCH_REJECTED": "validation_failed",
             "PATCH_VALIDATION_INCOMPLETE": "validation_incomplete",
             "PATCH_VALIDATION_INCONCLUSIVE": "validation_incomplete",
             "PATCH_REQUIRES_ADDITIONAL_TESTING": "validation_incomplete"}


def _run(cmd: List[str], cwd: Path, timeout: int = 300, sandbox: str = SBX.BWRAP) -> Dict[str, Any]:
    """Run a tool on the candidate tree: under bwrap (the tree read-only, a scratch dir the only
    writable place, no network, no home), or not at all when no usable bwrap is here, unless
    ``sandbox`` is ``unsafe-no-sandbox`` (#265)."""
    if sandbox not in SBX.MODES:
        raise ValueError(f"unknown sandbox mode {sandbox!r}")
    scratch = None
    if sandbox == SBX.BWRAP:
        pr = SBX.probe()
        if not pr["usable"]:
            return {"executed": False, "command": cmd, "ok": False, "sandbox": False,
                    "reason": f"tool unavailable: no usable sandbox ({pr['reason']}); nothing was run"}
        scratch = tempfile.mkdtemp(prefix="ava-repair-")
        argv, iso = SBX.wrap(cmd, workdir=Path(scratch), read_only=[cwd], tools=[cmd[0]], chdir=cwd)
    else:
        argv, iso = list(cmd), {"sandbox": False, "unsafe_no_sandbox": True}
    t0 = time.monotonic()
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
        return {"executed": True, "command": cmd, "exit_status": p.returncode, "ok": p.returncode == 0,
                "stderr_tail": p.stderr[-1500:], "stdout_tail": p.stdout[-800:],
                "duration_s": round(time.monotonic() - t0, 3), "isolation": iso}
    except subprocess.TimeoutExpired:
        return {"executed": True, "command": cmd, "ok": False, "exit_status": None, "error": "timeout",
                "isolation": iso}
    finally:
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)


def lint(tree: Path, catalog: Dict[str, Any], sandbox: str = SBX.BWRAP) -> Dict[str, Any]:
    exe = shutil.which("verilator")
    if not exe:
        return {"executed": False, "reason": "verilator not on PATH"}
    d = catalog["design"]
    r = _run([exe, "--lint-only", "-Wno-fatal", "-Wno-DECLFILENAME", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM",
              "--top-module", d["top"], *d["sources"]], tree, sandbox=sandbox)
    if not r["executed"]:
        return r
    r["errors"] = [ln for ln in (r.get("stderr_tail") or "").splitlines() if ln.startswith("%Error")]
    r["ok"] = r.get("ok") and not r["errors"]
    r["tool"] = T.probe("verilator").get("version")
    return r


def _lint_key(line: str) -> str:
    return re.sub(r":\d+:\d+:", ":", line).strip()


def new_lint_errors(cand: List[str], base: List[str]) -> List[str]:
    """Errors in ``cand`` that the unpatched tree did not have (positions ignored, counted as a multiset)."""
    left: Dict[str, int] = {}
    for ln in base:
        left[_lint_key(ln)] = left.get(_lint_key(ln), 0) + 1
    out = []
    for ln in cand:
        k = _lint_key(ln)
        if left.get(k, 0) > 0:
            left[k] -= 1
        else:
            out.append(ln)
    return out


def synth(tree: Path, catalog: Dict[str, Any], module: Optional[str], path: Optional[str],
          sandbox: str = SBX.BWRAP) -> Dict[str, Any]:
    exe = shutil.which("yosys")
    if not exe or not module or not path:
        return {"executed": False, "reason": "yosys not on PATH" if not exe else "no target module"}
    heads = [s for s in catalog["design"]["sources"] if s.endswith((".svh", ".vh"))]
    files = " ".join(heads + [path])
    r = _run([exe, "-q", "-p", f"read_verilog -sv {files}; synth -top {module}; stat"], tree, sandbox=sandbox)
    if not r["executed"]:
        return r
    r["tool"] = T.probe("yosys").get("version")
    r["scope"] = "generic synthesis of one module: it shows the RTL maps to logic; no timing, no target library"
    return r


def screen(cdir: Path, repo: Path, catalog: Dict[str, Any], root: Path, engineer: str, tests: List[str],
           executor_factory: Any = None) -> Dict[str, Any]:
    """The original failing tests on the candidate only: a cheap first filter, never a validation."""
    rec = RP.load(cdir)
    diff = (Path(cdir) / "patch.diff").read_text(encoding="utf-8")
    out = SB.run_at(repo, rec["revision"], tests, catalog, root, engineer, diff=diff,
                    nonce=f"screen-{rec['candidate_id'].lower()}", executor_factory=executor_factory)
    oc = {t: r["outcome"] for t, r in (out.get("tests") or {}).items()}
    ok = out.get("applied") and all(v == "pass" for v in oc.values())
    still = sorted(t for t, v in oc.items() if v in ("fail", "invalid"))
    res = {"candidate_id": rec["candidate_id"], "applied": out.get("applied"), "tests": oc,
           "passed": bool(ok), "campaign_id": out.get("campaign_id"), "cdir": out.get("cdir"),
           "wall_s": out.get("wall_s")}
    SB.save(Path(cdir) / "screen.json", res)
    if not out.get("applied"):
        RP.transition(cdir, "system", "compile_fail", {"stage": "screening", "reason": "the patch does not apply"})
    elif still:
        RP.transition(cdir, "system", "validation_failed",
                      {"stage": "screening", "tests": oc, "reason": f"original failing test(s) still fail: {still}"})
    elif not ok:
        RP.transition(cdir, "system", "validation_incomplete",
                      {"stage": "screening", "tests": oc, "reason": "an original failing test has no verdict"})
        res["incomplete"] = True
    return res


def validate(cdir: Path, repo: Path, catalog_path: str, root: Path, engineer: str, failing_tests: List[str], *,
             approved_by: str, constraints: Optional[Dict[str, Any]] = None,
             probe: Optional[Callable[[str], Dict[str, Any]]] = None, executor_factory: Any = None,
             full_regression: bool = False, sandbox: str = SBX.BWRAP) -> Dict[str, Any]:
    cdir, repo, root = Path(cdir), Path(repo), Path(root)
    if not approved_by or approved_by.strip().lower() in ("system", "") or approved_by.lower().startswith("ava"):
        raise RP.RepairError("running a validation needs a named engineer's approval")
    rec = RP.load(cdir)
    if rec["state"] not in ("GENERATED", "VALIDATION_INCOMPLETE"):
        raise RP.RepairError(f"candidate is {rec['state']}; only GENERATED or VALIDATION_INCOMPLETE can be validated")
    P.append_log(cdir / "audit.jsonl", approved_by, "validation_approved", {"engineer": approved_by})
    req = json.loads((cdir / "request.json").read_text(encoding="utf-8"))
    diff = (cdir / "patch.diff").read_text(encoding="utf-8")
    pr = probe or T.probe
    steps: Dict[str, Any] = {}
    base_tree = D.GitTree(repo, rec["revision"])
    files = {p: base_tree.read(p) or "" for p in base_tree.paths(sorted({x.rsplit("/", 1)[0] + "/"
                                                                         for x in req["target_files"]}))}
    probs = RP.static_check(diff, repo, rec["revision"], req, files)
    steps["integrity_and_scope"] = {"executed": True, "ok": not probs, "problems": probs,
                                    "diff_sha256": rec["diff_sha256"], "audit": P.verify_log(cdir / "audit.jsonl")}
    if probs:
        RP.transition(cdir, "system", "static_reject", {"problems": probs})
        return _finish(cdir, rec, "PATCH_REJECTED", steps, ["static check: " + "; ".join(probs)])
    vid = f"v-{rec['candidate_id'].lower()}-{uuid.uuid4().hex[:6]}"
    work = root / vid
    work.mkdir(parents=True, exist_ok=True)
    wt, branch = work / "candidate", f"ava-patch/{vid}"
    (work / "patch.diff").write_bytes(diff.encode("utf-8"))
    before = P.refs_snapshot(repo)
    catalog = None
    try:
        applied, detail = P.isolate(repo, rec["revision"], work / "patch.diff", wt, branch)
        steps["isolation"] = {"executed": True, "applied": applied, "candidate_commit": detail if applied else None,
                              "branch": branch, "worktree": str(wt), "base_revision": rec["revision"]}
        if not applied:
            RP.transition(cdir, "system", "compile_fail", {"stage": "apply", "detail": detail[:300]})
            return _finish(cdir, rec, "PATCH_REJECTED", steps, [f"patch does not apply: {detail[:200]}"])
        cand = detail
        catalog = json.loads((wt / catalog_path).read_text(encoding="utf-8"))
        steps["lint"] = lint(wt, catalog, sandbox=sandbox)
        if steps["lint"].get("executed") and not steps["lint"]["ok"] and steps["lint"]["errors"]:
            # Day 17: a design that already fails lint (a public benchmark, say) is judged on what the patch adds
            ut = work / "unpatched"
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(ut), rec["revision"]],
                           check=True, capture_output=True)
            try:
                ul = lint(ut, catalog, sandbox=sandbox)
            finally:
                subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(ut)],
                               check=False, capture_output=True)
            new = new_lint_errors(steps["lint"]["errors"], ul.get("errors") or [])
            steps["lint"].update(unpatched_errors=len(ul.get("errors") or []), new_errors=new)
            if not new and ul.get("errors"):
                steps["lint"]["ok"] = True
                steps["lint"]["note"] = "every lint error is already in the unpatched tree; none is new"
        if steps["lint"].get("executed") and not steps["lint"]["ok"]:
            RP.transition(cdir, "system", "compile_fail", {"stage": "lint", "errors": steps["lint"]["errors"][:5]})
            return _finish(cdir, rec, "PATCH_REJECTED", steps, ["verilator lint reports errors"])
        top = req.get("top_hypothesis") or {}
        steps["synthesis"] = synth(wt, catalog, top.get("module"), top.get("path"), sandbox=sandbox)
        if steps["synthesis"].get("executed") and not steps["synthesis"]["ok"]:
            RP.transition(cdir, "system", "compile_fail", {"stage": "synthesis",
                                                           "stderr": steps["synthesis"].get("stderr_tail", "")[-300:]})
            return _finish(cdir, rec, "PATCH_REJECTED", steps, ["yosys could not synthesise the changed module"])
        b = SV.plan_change(repo, rec["revision"], cand, catalog_path, constraints=constraints or {}, probe=pr)
        plan = b["plan"]
        added = sorted(set(failing_tests) - set(plan["selected"]))
        plan["selected"] = sorted(set(plan["selected"]) | set(failing_tests))
        plan["mandatory"] = sorted(set(plan["mandatory"]) | set(failing_tests))
        plan["repair_additions"] = {"tests": added, "rule": "the original failing tests of the repaired group are "
                                    "mandatory on the candidate"}
        if plan["status"] == "BLOCKED":
            steps["plan"] = {"executed": True, "status": "BLOCKED", "reasons": plan.get("status_reasons")}
            RP.transition(cdir, "system", "validation_incomplete", {"stage": "plan", "reasons": plan.get("status_reasons")})
            return _finish(cdir, rec, "PATCH_VALIDATION_INCOMPLETE", steps, ["the Day 15 plan is BLOCKED"])
        pdir = E.create(work / "plans", plan, b["impact"], b["risk"], actor="ava-repair")
        E.approve(pdir, approved_by, allow_expansion=True, note=f"repair validation of {rec['candidate_id']}")
        factory = executor_factory or (lambda r, w, e: E.day14_executor(r, w, e, probe=pr))
        rep = E.execute(pdir, b["model"], catalog, wt, factory(work / "campaigns", wt, engineer), cache=None,
                        probe=pr, use_cache=False)
        settled = {t: r["outcome"] for t, r in rep["settled"].items()}
        steps["plan"] = {"executed": True, "plan_id": plan["plan_id"], "selected": plan["selected"],
                         "mandatory": plan["mandatory"], "repair_additions": added,
                         "added_by_expansion": rep["added_by_expansion"], "stop": rep["assessment"]["stop"],
                         "rounds": [{"round": r["round"], "ran": r["ran"], "campaign_id": r["campaign_id"],
                                     "cdir": str(work / "campaigns" / r["campaign_id"]) if r["campaign_id"] else None,
                                     "decisions": [{"rule": x.get("rule"), "add": x.get("add_tests")}
                                                   for x in r["decisions"]]} for r in rep["rounds"]],
                         "impact": {band: sorted(r["module"] if isinstance(r, dict) else r for r in rows)
                                    for band, rows in (b["impact"].get("modules") or {}).items()
                                    if band in ("direct", "indirect", "unknown")},
                         "objectives": {o: v["status"] for o, v in rep["assessment"]["objectives"].items()},
                         "wall_s": rep["actual"]["wall_s"]}
        ctl = SB.run_at(repo, rec["revision"], sorted(settled), catalog, work / "control", engineer,
                        nonce=f"ctl-{vid}", executor_factory=executor_factory, probe=pr)
        control = {t: r["outcome"] for t, r in ctl["tests"].items()}
        steps["control"] = {"executed": True, "revision": rec["revision"], "campaign_id": ctl["campaign_id"],
                            "cdir": ctl["cdir"],
                            "tests": control, "wall_s": ctl["wall_s"]}
        cmp = compare(control, settled, failing_tests)
        steps["comparison"] = cmp
        mod = top.get("module")
        formal = [t["id"] for t in catalog["tests"] if any(s["kind"] == "formal" for s in t["stages"])
                  and mod in {e.get("module") for e in t.get("exercises") or []}]
        steps["formal"] = {"applicable": bool(formal), "tests": formal,
                           "executed": [t for t in formal if t in settled],
                           "results": {t: settled[t] for t in formal if t in settled}}
        if full_regression:
            allt = [t["id"] for t in catalog["tests"]]
            fr = SB.run_at(repo, cand, allt, catalog, work / "full", engineer, nonce=f"full-{vid}",
                           executor_factory=executor_factory, probe=pr)
            steps["full_regression_candidate"] = {"executed": True, "campaign_id": fr["campaign_id"], "cdir": fr["cdir"],
                                                  "tests": {t: r["outcome"] for t, r in fr["tests"].items()},
                                                  "note": "evaluation only: did the adaptive selection miss a "
                                                          "regression the full regression shows?"}
        steps["tools"] = {n: pr(n).get("version") for n in sorted({x for t in catalog["tests"]
                                                                    for x in t.get("tools") or []})}
        outcome, reasons = decide(steps, rep["assessment"])
    finally:
        P.remove_worktree(repo, wt, branch)
        P.git(repo, "worktree", "prune", check=False)
        after = P.refs_snapshot(repo)
        steps.setdefault("isolation", {})["refs_unchanged"] = before == after
        if before != after:
            raise SB.SandboxError("a ref or the main worktree changed during validation")
    RP.transition(cdir, "system", LIFECYCLE[outcome], {"outcome": outcome, "reasons": reasons[:5]})
    return _finish(cdir, rec, outcome, steps, reasons)


def compare(control: Dict[str, str], cand: Dict[str, str], failing: List[str]) -> Dict[str, Any]:
    rows = {}
    for t in sorted(set(control) | set(cand)):
        a, b = control.get(t, "not_run"), cand.get(t, "not_run")
        if a == "fail" and b == "pass":
            k = "fixed"
        elif a == "pass" and b == "fail":
            k = "newly_failing"
        elif b == "fail":
            k = "still_failing"
        elif b in ("no_verdict", "invalid", "not_run") or a in ("no_verdict", "invalid", "not_run"):
            k = "no_verdict"
        else:
            k = "unchanged_" + b
        rows[t] = {"control": a, "candidate": b, "change": k}
    return {"executed": True, "tests": rows,
            "original_failures": {t: rows.get(t, {}).get("change", "not_run") for t in failing},
            "original_fixed": all(rows.get(t, {}).get("change") == "fixed" for t in failing),
            "original_reproduced_on_control": all(control.get(t) == "fail" for t in failing),
            "newly_failing": sorted(t for t, r in rows.items() if r["change"] == "newly_failing"),
            "still_failing": sorted(t for t, r in rows.items() if r["change"] == "still_failing"),
            "no_verdict": sorted(t for t, r in rows.items() if r["change"] == "no_verdict")}


def decide(steps: Dict[str, Any], assessment: Dict[str, Any]) -> tuple:
    cmp = steps["comparison"]
    reasons = []
    if not cmp["original_fixed"]:
        reasons.append(f"original failing test(s) not fixed: {cmp['original_failures']}")
    if cmp["newly_failing"]:
        reasons.append(f"newly failing on the candidate: {cmp['newly_failing']}")
    if cmp["still_failing"] and cmp["original_fixed"]:
        reasons.append(f"other tests still fail on the candidate: {cmp['still_failing']}")
    if reasons:
        return "PATCH_REJECTED", reasons
    if not cmp["original_reproduced_on_control"]:
        return "PATCH_VALIDATION_INCONCLUSIVE", ["the original failure did not reproduce on the control run"]
    if cmp["no_verdict"]:
        return "PATCH_VALIDATION_INCOMPLETE", [f"tests without a verdict: {cmp['no_verdict']}"]
    for s in ("lint", "synthesis"):
        if not steps.get(s, {}).get("executed"):
            return "PATCH_VALIDATION_INCOMPLETE", [f"{s} could not run: {steps.get(s, {}).get('reason')}"]
    stop = assessment["stop"]
    if stop == "CONTRADICTORY":
        return "PATCH_VALIDATION_INCONCLUSIVE", ["results disagree on the candidate"]
    if stop in ("INCOMPLETE", "INVALID", "INTERRUPTED", "BLOCKED"):
        return "PATCH_VALIDATION_INCOMPLETE", [f"the plan stopped at {stop}"]
    f = steps["formal"]
    if f["applicable"] and (set(f["tests"]) - set(f["executed"])):
        return "PATCH_REQUIRES_ADDITIONAL_TESTING", [f"formal test(s) of the module not run: "
                                                     f"{sorted(set(f['tests']) - set(f['executed']))}"]
    if stop != "OBJECTIVES_MET":
        return "PATCH_REQUIRES_ADDITIONAL_TESTING", [f"the plan stopped at {stop}"]
    return "PATCH_VALIDATED_FOR_REVIEW", ["every original failing test passes, none newly fails, the plan met its "
                                          "objectives; this is evidence for review, not proof of correctness"]


def _finish(cdir: Path, rec: Dict[str, Any], outcome: str, steps: Dict[str, Any], reasons: List[str]) -> Dict[str, Any]:
    v = {"schema": SCHEMA, "candidate_id": rec["candidate_id"], "revision": rec["revision"],
         "diff_sha256": rec["diff_sha256"], "outcome": outcome, "reasons": reasons, "steps": steps,
         "state": RP.state(cdir), "design_correctness": "NOT_CLAIMED", "pushed": False, "merged": False}
    v["validation_sha256"] = SB.save(Path(cdir) / "validation.json", v)
    P.append_log(Path(cdir) / "audit.jsonl", "system", "validation_recorded",
                 {"validation_sha256": v["validation_sha256"], "outcome": outcome})
    return v
