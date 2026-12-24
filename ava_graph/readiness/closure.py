"""Closure planning: from open gaps to the verification work that would close them.

Inputs are the assessment's open gaps, the Day 15 catalog (tests, stages, cost hints),
the policy's mandatory tests and a budget.  Output is a plan of closure actions
(``ACTION_TYPES``).  Rules:

1. Mandatory work first, and never dropped for budget: an action is ``protected`` when it
   closes a gap on a mandatory requirement or runs a policy-mandatory test.
2. Then by severity, then by gap class weight, then by value per second (gaps it is
   expected to close, weighted by severity, over the test's cost).
3. An action is chosen for the gaps it closes, never for a coverage percentage alone.
4. No action edits RTL.  A failed test leads to triage and review, not to a patch.

Runnable actions (execute_existing_test, collect_missing_coverage, run_formal_property when
a prove-mode stage exists) become one Day 14 campaign through
``planning.engine.vspec_for``; the rest are listed for an engineer.  ``evaluate`` compares
the gaps the plan expected to close with the gaps that a re-assessment shows closed.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from . import gaps as GP

SCHEMA = "ava-closure-plan/1.0"
ACTION_TYPES = ("execute_existing_test", "expand_test_suite", "generate_additional_stimuli", "execute_missing_assertion",
                "run_formal_property", "run_reference_model_comparison", "collect_missing_coverage",
                "correct_objective_mapping", "investigate_unreachable_coverage", "repair_verification_infrastructure",
                "request_human_review")
RUNNABLE = {"execute_existing_test", "collect_missing_coverage", "run_formal_property", "execute_missing_assertion",
            "generate_additional_stimuli"}
CLASS_WEIGHT = {"TEST_FAILED": 9, "CONTRADICTORY_RESULTS": 8, "EVIDENCE_INVALID": 8, "BLOCKED_BY_DEPENDENCY": 7,
                "TEST_NOT_EXECUTED": 6, "STALE_EVIDENCE": 6, "EVIDENCE_INCOMPLETE": 5, "PROPERTY_UNPROVEN": 5,
                "ASSERTION_NOT_EVALUATED": 5, "REQUIREMENT_UNMAPPED": 4, "OBJECTIVE_UNTESTED": 4,
                "COVERAGE_UNMEASURED": 3, "COVERAGE_INSUFFICIENT": 3, "WAIVER_REQUIRED": 2, "UNKNOWN_GAP": 1}


def _aid(kind: str, target: str) -> str:
    return "CA-" + hashlib.sha256(f"{kind}\x1f{target}".encode()).hexdigest()[:12]


def _cost(catalog: Dict[str, Any], tid: str, history: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    t = next((t for t in catalog["tests"] if t["id"] == tid), {})
    if history and tid in history:
        return {"estimate_s": round(history[tid], 2), "basis": "recorded duration"}
    return {"estimate_s": float(t.get("cost_hint_s") or 60), "basis": "catalog cost hint" if t.get("cost_hint_s")
            else "default 60 s"}


def plan(gaps: List[Dict[str, Any]], catalog: Dict[str, Any], mandatory_tests: List[str], *,
         budget_s: Optional[float] = None, durations: Optional[Dict[str, float]] = None,
         coverage_tests: Optional[Dict[str, List[str]]] = None) -> Dict[str, Any]:
    """``coverage_tests``: module -> coverage-instrumented catalog tests that exercise it."""
    tests = {t["id"]: t for t in catalog["tests"]}
    acts: Dict[str, Dict[str, Any]] = {}

    def add(kind: str, target: str, g: Dict[str, Any], test: Optional[str] = None, note: str = "") -> None:
        a = acts.setdefault(_aid(kind, target), {
            "action_id": _aid(kind, target), "type": kind, "target": target, "test": test, "closes": [],
            "gap_classes": [], "requirements": [], "severity_rank": 0, "protected": False, "runnable": False,
            "cost": _cost(catalog, test, durations) if test else {"estimate_s": None, "basis": "manual work"},
            "evidence_required": "a fresh Day 14 record with an intact VOE assessment" if test else
            "a recorded engineer decision", "notes": []})
        a["closes"].append(g["gap_id"])
        a["gap_classes"].append(g["class"])
        a["requirements"] += g["requirements"]
        a["severity_rank"] = max(a["severity_rank"], g["severity_rank"])
        a["protected"] = a["protected"] or g["mandatory"] or bool(test and test in mandatory_tests)
        a["runnable"] = kind in RUNNABLE and test in tests
        if note:
            a["notes"].append(note)

    for g in gaps:
        if g["waived"]:
            continue
        c = g["class"]
        if c in ("TEST_NOT_EXECUTED", "STALE_EVIDENCE", "EVIDENCE_INCOMPLETE"):
            for t in g["tests"] or []:
                add("execute_existing_test", t, g, t)
        elif c == "EVIDENCE_INVALID":
            for t in g["tests"]:
                add("repair_verification_infrastructure", f"voe:{t}", g, None, "read the VOE findings first")
                add("execute_existing_test", t, g, t)
        elif c == "BLOCKED_BY_DEPENDENCY":
            add("repair_verification_infrastructure", g["subject"], g, None, g["why"])
        elif c == "TEST_FAILED":
            add("request_human_review", f"triage:{g['subject']}", g, None,
                "Day 16 triage and root cause; no RTL change is generated by closure planning")
        elif c == "CONTRADICTORY_RESULTS":
            add("run_reference_model_comparison", g["subject"], g, None, "compare against an independent model")
            add("request_human_review", f"conflict:{g['subject']}", g)
        elif c == "PROPERTY_UNPROVEN":
            prove = [t for t in g["tests"] if any(s.get("kind") == "formal" and (s.get("args") or {}).get("mode") ==
                                                 "prove" for s in tests.get(t, {}).get("stages") or [])]
            if prove:
                add("run_formal_property", prove[0], g, prove[0])
            else:
                add("request_human_review", f"proof:{g['subject']}", g, None,
                    "no prove-mode harness in the catalog; one has to be written")
        elif c == "ASSERTION_NOT_EVALUATED":
            for t in g["tests"]:
                add("execute_missing_assertion", t, g, t, "enable the assertion if it is disabled, then run")
        elif c == "COVERAGE_UNMEASURED":
            mod = g["modules"][0] if g["modules"] else g["subject"]
            ts = (coverage_tests or {}).get(mod) or []
            if ts:
                for t in ts:
                    add("collect_missing_coverage", t, g, t)
            else:
                add("repair_verification_infrastructure", f"coverage:{mod}", g, None,
                    "no coverage-instrumented test exercises this module")
        elif c == "COVERAGE_INSUFFICIENT":
            add("investigate_unreachable_coverage", g["subject"], g, None,
                "classify each uncovered point (unreachable, configuration, missing stimulus) before adding tests")
            add("expand_test_suite", g["subject"], g, None, "directed or more random stimulus for the module")
        elif c in ("REQUIREMENT_UNMAPPED",):
            add("correct_objective_mapping", g["subject"], g)
        else:
            add("request_human_review", g["subject"], g)
    rows = list(acts.values())
    for a in rows:
        a["closes"] = sorted(set(a["closes"]))
        a["requirements"] = sorted(set(a["requirements"]))
        a["gap_classes"] = sorted(set(a["gap_classes"]))
        a["value"] = sum(1 for _ in a["closes"]) * (a["severity_rank"] or 1)
    rows.sort(key=lambda a: (not a["protected"], -a["severity_rank"],
                             -max(CLASS_WEIGHT.get(c, 0) for c in a["gap_classes"]),
                             -(a["value"] / max(a["cost"]["estimate_s"] or 1e9, 1.0)), a["action_id"]))
    spent, chosen, deferred = 0.0, [], []
    for a in rows:
        c = a["cost"]["estimate_s"] or 0.0
        if a["protected"] or budget_s is None or spent + c <= budget_s:
            chosen.append(a)
            spent += c
        else:
            deferred.append(dict(a, deferred_because=f"over budget ({spent + c:.0f} s > {budget_s:.0f} s)"))
    run_tests = sorted({a["test"] for a in chosen if a["runnable"] and a["test"]})
    body = {"schema": SCHEMA, "actions": chosen, "deferred": deferred, "run_tests": run_tests,
            "budget_s": budget_s, "estimated_s": round(sum(_cost(catalog, t, durations)["estimate_s"]
                                                           for t in run_tests), 2),
            "protected_actions": [a["action_id"] for a in chosen if a["protected"]],
            "manual_actions": [a["action_id"] for a in chosen if not a["runnable"]],
            "expected_closures": sorted({g for a in chosen if a["runnable"] for g in a["closes"]}),
            "rules": ["mandatory first, never dropped for budget", "severity, then gap class, then value per second",
                      "no RTL changes", "runnable actions run as one Day 14 campaign"]}
    body["plan_id"] = "CPL-" + hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:12]
    return body


def evaluate(cplan: Dict[str, Any], before: List[Dict[str, Any]], after: List[Dict[str, Any]]) -> Dict[str, Any]:
    """What the closure campaign achieved against what the plan expected."""
    b = {g["gap_id"]: g for g in before if not g["waived"]}
    a = {g["gap_id"]: g for g in after if not g["waived"]}
    closed = sorted(set(b) - set(a))
    remaining = sorted(set(b) & set(a))
    new = sorted(set(a) - set(b))
    exp = set(cplan.get("expected_closures") or [])
    per = []
    for act in cplan["actions"]:
        if not act["runnable"]:
            continue
        c = [g for g in act["closes"] if g in closed]
        per.append({"action_id": act["action_id"], "type": act["type"], "test": act["test"],
                    "expected": act["closes"], "closed": c,
                    "effective": "yes" if len(c) == len(act["closes"]) else ("partly" if c else "no")})
    return {"closed": closed, "remaining": remaining, "new": new,
            "expected_and_closed": sorted(exp & set(closed)), "expected_not_closed": sorted(exp - set(closed)),
            "closed_without_expectation": sorted(set(closed) - exp), "actions": per,
            "another_iteration_needed": bool(remaining or new),
            "new_gap_classes": sorted({a[g]["class"] for g in new})}
