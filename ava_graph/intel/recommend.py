"""Test recommendations for a change, each one explained.

Built on ``impact.change_impact``: a test is recommended only through one of
its rules, and the recommendation says which.  Nothing here runs a test; every
item carries ``status: not run (recommendation only)``.

Priority:

``mandatory``  the test read a changed file (R1) or the defect table targets it
               from a changed file (R2).
``high``       the only link is inferred (R3 instantiating module, R4 design
               annotation).
``optional``   no path to the change, but the test's latest record cannot be
               relied on (no run, dirty tree, or weak trust), so a run would
               restore a baseline.  Stated as such, never as impact.

Tests with no path and a reliable latest record (a strong pass, or a strong
failure that the change does not touch) are listed under ``excluded`` with the
reason.  Diagnostic value is ``high`` when the test regressed before on these
files, or has a failure annotated to a changed module (it is known to
discriminate here), ``medium`` for a direct
test with no recorded failure, ``low`` for an inferred link.  Intermittent tests
get a repeat count, because one run of a flaky test settles nothing.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from ..store import GraphStore
from . import history as H
from . import impact as IM

PRIORITY = ("mandatory", "high", "optional")
REPEATS_FOR_INTERMITTENT = 5


def _latest(g: GraphStore, test: str) -> Optional[Dict[str, Any]]:
    runs = [f for f in H.executions_of(g, test=test) if f["outcome"] in H.VERDICT]
    return runs[-1] if runs else None


def _setup(f: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not f:
        return None
    return {"from_execution": f["execution"], "config_sha": f["config"], "seed": f["seed"],
            "tools": f["tools"], "inputs": sorted(f["inputs"] or {})}


def recommend_tests(g: GraphStore, files: Optional[Iterable[str]] = None, commit: Optional[str] = None,
                    modules: Optional[Iterable[str]] = None, repo: Optional[str] = None) -> Dict[str, Any]:
    imp = IM.change_impact(g, files=files, commit=commit, modules=modules, repo=repo)
    flaky = H.intermittency(g)
    regressed = {}
    for ev in imp["historical_regressions_on_these_files"]:
        regressed.setdefault(ev["test"], []).append(ev)
    fails: Dict[str, List[Dict[str, Any]]] = {}
    for r in imp["previous_failures"]:
        fails.setdefault(r["test"], []).append(r)
    mods = [m["module"] for m in imp["modules"]["direct"]]

    recs = []
    for row in imp["tests"]["direct"] + imp["tests"]["inferred"]:
        t = row["test"]
        direct = row["impact"] == "direct"
        prio = "mandatory" if direct else "high"
        hist = {"failures": len(fails.get(t, [])),
                "failed_signatures": sorted({f["signature"] for f in fails.get(t, [])}),
                "regressions_on_these_files": [{"baseline": e["baseline"], "failing": e["failing"],
                                                "cause": e["cause"]} for e in regressed.get(t, [])],
                "intermittent": t in flaky,
                "recorded_runs": len(H.executions_of(g, test=t))}
        here = [f for f in fails.get(t, []) if set(f["annotated_modules"]) & set(mods)]
        if t in regressed:
            value, vwhy = "high", "the test regressed before when these files changed"
        elif here:
            value, vwhy = "high", (f"{len(here)} earlier failure(s) of this test are annotated to a changed "
                                   f"module (design annotation, inferred)")
        elif direct:
            value, vwhy = "medium", ("the test depends on the changed code by a recorded rule and has no "
                                     "recorded run yet" if hist["recorded_runs"] == 0 else
                                     "the test depends on the changed code by a recorded rule and has no "
                                     "recorded failure")
        else:
            value, vwhy = "low", "the link to the change is inferred"
        addresses = sorted({e.get("module") for e in row["evidence"] if e.get("module")}
                           | ({m for m in mods} if direct else set()))
        reasons: List[str] = []
        for e in row["evidence"]:
            r = (f"{e['rule']} {e['name']}" + (f" {e['defect']}" if e.get("defect") else "")
                 + (f" ({', '.join(e['files'])})" if e.get("files") else
                    f" ({e['file']})" if e.get("file") else ""))
            if r not in reasons:
                reasons.append(r)
        n = len(row["evidence"])
        why = "; ".join(reasons[:3]) + (f" ({n} pieces of evidence)" if n > 1 and len(reasons) < n else "")
        recs.append({"test": t, "priority": prio, "why_selected": why, "addresses": addresses,
                     "rules": row["rules"], "evidence": row["evidence"], "history": hist,
                     "diagnostic_value": value, "diagnostic_value_why": vwhy,
                     "repeats": REPEATS_FOR_INTERMITTENT if t in flaky else 1,
                     "suggested_setup": _setup(_latest(g, t)),
                     "status": "not run (recommendation only)"})

    excluded = []
    for row in imp["tests"]["not_affected"]:
        t = row["test"]
        last = _latest(g, t)
        runs = H.executions_of(g, test=t)
        if last is None or last["dirty"] is not False or last["trust"] not in H.STRONG:
            why = (("no recorded run" if not runs else
                    f"no run with a verdict ({len(runs)} recorded, latest {runs[-1]['execution']} is "
                    f"{runs[-1]['outcome']})") if last is None else
                   f"latest run {last['execution']} is {last['outcome']} with trust {last['trust']}, "
                   f"dirty={last['dirty']}")
            recs.append({"test": t, "priority": "optional",
                         "why_selected": "no path to the change; " + why + ", so a run restores a baseline",
                         "addresses": [], "rules": [], "evidence": [], "history": {"intermittent": t in flaky, "recorded_runs": len(runs)},
                         "diagnostic_value": "low", "diagnostic_value_why": "not linked to the change",
                         "repeats": 1, "suggested_setup": _setup(last or (runs[-1] if runs else None)),
                         "status": "not run (recommendation only)"})
        else:
            excluded.append({"test": t, "why": row["why"] + (
                "; it is failing already, for a reason this change does not touch" if last["outcome"] != "pass" else ""),
                             "latest": {"execution": last["execution"], "outcome": last["outcome"],
                                        "trust": last["trust"]}})
    order = {"high": 0, "medium": 1, "low": 2}
    recs.sort(key=lambda r: (PRIORITY.index(r["priority"]), order[r["diagnostic_value"]], r["test"]))
    campaigns = [{"name": p, "tests": [r["test"] for r in recs if r["priority"] == p],
                  "runs": sum(r["repeats"] for r in recs if r["priority"] == p)}
                 for p in PRIORITY if any(r["priority"] == p for r in recs)]
    return {"query": "recommend_tests", "schema": "ava-intel-recommend/1.0", "change": imp["change"],
            "modules": imp["modules"], "recommendations": recs, "excluded": excluded,
            "suggested_campaigns": campaigns,
            "authorization": "nothing is executed: running a campaign is the user's decision",
            "missing": imp["missing"]}
