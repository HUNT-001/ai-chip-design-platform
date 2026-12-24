"""Diagnostic experiments: runs chosen to separate competing hypotheses, planned before they run.

    plan = propose(report, failures, ctx)                     # each experiment says what it would show
    res = run(exp, repo, catalog, root, engineer)              # in a sandbox worktree (sandbox.run_at)
    report = rootcause.apply_experiment(report, res)

Experiment types:

``RERUN_IDENTICAL``          the failing tests again, same revision, seed and tools: does it reproduce?
``RESEED``                   the failing simulation with another seed: is it seed dependent?
``REVERT_REGION``            the failing revision with only one region restored to the passing baseline:
                             an intervention; if every failing test passes, the region is causal
``BASELINE_RTL_CURRENT_TB``  the baseline RTL with the current verification files: if it fails, the
                             verification change is at fault
``INDEPENDENT_ENGINE``       a test of the same module on another engine (formal or another simulator)
                             that has not run

Each proposal names the hypotheses it tests, what changes between executions,
the outcome that supports and the outcome that weakens each one, the evidence
it adds, its expected cost (the measured runtime of the same tests in the
failing campaign, else the catalog's cost hint) and its value (how many
hypotheses' tiers it can move).  ``choose`` takes the best value per second
within a budget; nothing expensive runs without that count.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import repair as RP
from . import sandbox as SB

SCHEMA = "ava-diagnostic-experiment/1.0"


def _eid(kind: str, key: str) -> str:
    return "X-" + hashlib.sha256(f"{kind}|{key}".encode()).hexdigest()[:10]


def _cost(tests: List[str], ctx: Dict[str, Any]) -> float:
    measured = ctx.get("measured") or {}
    by = {t["id"]: t for t in ctx["catalog"]["tests"]}
    return round(sum(float(measured.get(t) or by[t].get("cost_hint_s") or 10) for t in tests), 2)


def propose(report: Dict[str, Any], failures: Dict[str, Dict[str, Any]], ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    members = [failures[i] for i in report["members"]]
    tests = sorted({f["test"] for f in members if f.get("test")})
    hyps = report["hypotheses"]
    rtl = [h for h in hyps if h["kind"] in ("RTL_REGION", "HEADER_DEFINE") and h["supporting"]]
    out: List[Dict[str, Any]] = []
    if tests:
        out.append({"experiment_id": _eid("RERUN_IDENTICAL", ",".join(tests)), "type": "RERUN_IDENTICAL",
                    "tests": tests, "revision": ctx["revision"], "diff": None,
                    "tests_hypotheses": [h["hypothesis_id"] for h in hyps],
                    "changes": "nothing: same revision, seed, configuration and tools",
                    "supports_if": "the same tests fail again: the failure is reproducible (needed to confirm "
                                   "any cause)",
                    "weakens_if": "a test passes: the outcome varies; NONDETERMINISM gains, every cause weakens",
                    "adds": "a second observation of every failing check"})
    for h in (rtl[:3] if ctx.get("allow_revert", True) else []):   # Day 17: revert can be switched off
        hs = [x for x in ctx.get("hunks") or [] if x["path"] == h["path"] and
              RP.LO.touches(x, {**h["region"], "path": h["path"]})]
        if not hs:
            continue
        text = ctx["files"][h["path"]]
        diff = RP.unified(h["path"], text, RP.revert_hunks(text, hs))
        out.append({"experiment_id": _eid("REVERT_REGION", h["hypothesis_id"]), "type": "REVERT_REGION",
                    "tests": tests, "revision": ctx["revision"], "diff": diff,
                    "tests_hypotheses": [h["hypothesis_id"]] + [x["hypothesis_id"] for x in hyps if x is not h],
                    "changes": f"only {h['path']}:{h['region']['first_line']}-{h['region']['last_line']} restored "
                               "to the passing baseline's bytes",
                    "supports_if": "every failing test passes: this region is sufficient to cause the failure",
                    "weakens_if": "a failing test still fails: the region is not (alone) the cause",
                    "adds": "an intervention result on the same setup; the restore diff is kept"})
    tb = next((h for h in hyps if h["kind"] == "TESTBENCH_OR_REFERENCE" and h["supporting"]), None)
    same_rtl = members and all(f["category"] == "VERIFICATION" for f in members)
    brtl = ctx.get("baseline_rtl_diff")
    if tb and ctx.get("baseline_revision") and (brtl or same_rtl):
        out.append({"experiment_id": _eid("BASELINE_RTL_CURRENT_TB", ",".join(tests)),
                    "type": "BASELINE_RTL_CURRENT_TB", "tests": tests, "revision": ctx["revision"],
                    "diff": brtl or None, "tests_hypotheses": [tb["hypothesis_id"]],
                    "changes": "design sources set to the passing baseline; verification files as they are now"
                               + ("" if brtl else " (the RTL already equals the baseline's: no diff needed)"),
                    "supports_if": "the tests still fail on the baseline RTL: the verification change is at fault",
                    "weakens_if": "they pass: the RTL change matters",
                    "adds": "separates RTL from testbench without trusting either"})
    nd = next((h for h in hyps if h["kind"] == "NONDETERMINISM" and h["supporting"]), None)
    if nd:
        sims = [f["test"] for f in members if f.get("seed") is not None]
        if sims:
            out.append({"experiment_id": _eid("RESEED", ",".join(sims)), "type": "RESEED", "tests": sorted(set(sims)),
                        "revision": ctx["revision"], "diff": None, "seed_delta": 1,
                        "tests_hypotheses": [nd["hypothesis_id"]], "changes": "the seed only (+1)",
                        "supports_if": "the outcome changes with the seed", "weakens_if": "it fails the same way",
                        "adds": "seed dependence"})
    ran = {f["test"] for f in ctx.get("ran_tests") or []} | set(ctx.get("ran") or [])
    mods = {h.get("module") for h in rtl if h.get("module")}
    for t in ctx["catalog"]["tests"]:
        if t["id"] in ran or t["id"] in tests:
            continue
        mine = {e.get("module") for e in t.get("exercises") or []}
        if mine & mods and (t.get("kind") == "formal" or any(s["kind"] == "formal" for s in t["stages"])):
            out.append({"experiment_id": _eid("INDEPENDENT_ENGINE", t["id"]), "type": "INDEPENDENT_ENGINE",
                        "tests": [t["id"]], "revision": ctx["revision"], "diff": None,
                        "tests_hypotheses": [h["hypothesis_id"] for h in rtl],
                        "changes": f"another engine on the same RTL ({t['id']})",
                        "supports_if": "it also fails: an independent checker agrees the module is wrong",
                        "weakens_if": "it proves the property: the failing checker's reference is suspect",
                        "adds": "an engine whose reference is independent of the testbench's"})
    for e in out:
        e["schema"] = SCHEMA
        e["cost_s_estimate"] = _cost(e["tests"], ctx)
        e["value"] = len(e["tests_hypotheses"])
        e["executed"] = False
    return out


def choose(proposals: List[Dict[str, Any]], budget_s: float) -> List[Dict[str, Any]]:
    """Reproduction first (nothing can be confirmed without it), then value per second, within the budget."""
    order = sorted(proposals, key=lambda e: (e["type"] != "RERUN_IDENTICAL", -e["value"] / max(e["cost_s_estimate"], 1),
                                             e["experiment_id"]))
    out, spent = [], 0.0
    for e in order:
        if spent + e["cost_s_estimate"] <= budget_s:
            out.append(e)
            spent += e["cost_s_estimate"]
    return out


def run(exp: Dict[str, Any], repo: Path, catalog: Dict[str, Any], root: Path, engineer: str,
        executor_factory: Any = None) -> Dict[str, Any]:
    cat = catalog
    if exp["type"] == "RESEED":
        cat = copy.deepcopy(catalog)
        for t in cat["tests"]:
            if t["id"] in exp["tests"]:
                for s in t["stages"]:
                    if s.get("seed") is not None:
                        s["seed"] = int(s["seed"]) + int(exp.get("seed_delta") or 1)
    out = SB.run_at(repo, exp["revision"], exp["tests"], cat, root, engineer, diff=exp.get("diff"),
                    nonce=exp["experiment_id"].lower(), executor_factory=executor_factory)
    oc = {t: r["outcome"] for t, r in (out.get("tests") or {}).items()}
    verdicts: Dict[str, str] = {}
    reproduced = None
    if not out.get("applied"):
        summary = f"could not apply: {out.get('detail', '')[:200]}"
    elif exp["type"] == "RERUN_IDENTICAL":
        reproduced = all(v == "fail" for v in oc.values())
        summary = f"rerun: {oc}" + (" (reproduced)" if reproduced else " (did not reproduce)")
    elif exp["type"] == "REVERT_REGION":
        fixed = all(v == "pass" for v in oc.values())
        verdicts[exp["tests_hypotheses"][0]] = "supports" if fixed else "weakens"
        summary = f"region restored: {oc}" + ("; every failing test passes" if fixed else "; still failing")
    elif exp["type"] == "BASELINE_RTL_CURRENT_TB":
        still = any(v == "fail" for v in oc.values())
        verdicts[exp["tests_hypotheses"][0]] = "supports" if still else "weakens"
        summary = f"baseline RTL, current testbench: {oc}"
    elif exp["type"] == "RESEED":
        changed = any(v == "pass" for v in oc.values())
        verdicts[exp["tests_hypotheses"][0]] = "supports" if changed else "weakens"
        summary = f"seed +1: {oc}"
    else:
        failed = any(v == "fail" for v in oc.values())
        for h in exp["tests_hypotheses"]:
            verdicts[h] = "supports" if failed else "weakens"
        summary = f"independent engine: {oc}"
    res = {**{k: v for k, v in exp.items() if k != "diff"}, "executed": True, "applied": out.get("applied"),
           "outcomes": oc, "verdicts": verdicts, "reproduced": reproduced, "summary": summary,
           "campaign_id": out.get("campaign_id"), "cdir": out.get("cdir"), "commit": out.get("commit"),
           "diff_sha256": out.get("diff_sha256"), "wall_s": out.get("wall_s")}
    d = Path(root) / "experiments"
    d.mkdir(parents=True, exist_ok=True)
    if exp.get("diff"):
        (d / f"{exp['experiment_id']}.diff").write_bytes(exp["diff"].encode("utf-8"))
    (d / f"{exp['experiment_id']}.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n",
                                                   encoding="utf-8")
    return res
