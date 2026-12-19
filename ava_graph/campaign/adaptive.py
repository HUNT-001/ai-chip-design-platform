"""Deterministic adaptive rules applied between rounds of a running campaign.

A rule may only *add* runs or *record* a consequence.  ``apply`` refuses any
modification that would remove, skip or downgrade a mandatory test, so adaptive
behaviour can never suppress required verification.  Every decision carries the
trigger, the state before, the new information, the rule, the modification, an
explanation and, once logged by the scheduler, its audit-log reference.

Rules

A1 repeat_on_mixed_outcomes      a test passed and failed within this campaign: run it up
                                 to ``REPEATS`` times in total
A2 reproduce_first_failure       a mandatory or high test failed in its only run: run it
                                 once more at the same setup to confirm the failure
A3 expand_on_module_failure      a test reading module M failed: add M's other reading
                                 tests that the budget left out
A4 block_dependents              a prerequisite failed: its dependents are blocked (not
                                 run, not passed) and the campaign reports them as unmet
"""
from __future__ import annotations

from typing import Any, Dict, List

from . import common as C

REPEATS = 5
RULES = {"A1": "repeat_on_mixed_outcomes", "A2": "reproduce_first_failure",
         "A3": "expand_on_module_failure", "A4": "block_dependents"}


class PolicyError(RuntimeError):
    pass


def _by_test(results: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in results:
        if r.get("final", True):
            out.setdefault(r["test"], []).append(r)
    return out


def decide(plan: Dict[str, Any], results: List[Dict[str, Any]], applied: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Decisions for the results so far.  ``applied`` are earlier decisions (never repeated)."""
    seen = {(d["rule"], d["key"]) for d in applied}
    sel = {s["test"]: s for s in plan["selected_tests"]}
    by = _by_test(results)
    out: List[Dict[str, Any]] = []

    def add(rule: str, key: str, trigger: str, prev: Dict[str, Any], info: str, mod: Dict[str, Any], why: str):
        if (rule, key) in seen:
            return
        seen.add((rule, key))
        out.append({"decision_id": "AD-" + C.digest([plan["campaign_id"], rule, key])[:10], "rule": rule,
                    "rule_name": RULES[rule], "key": key, "trigger": trigger, "previous_state": prev,
                    "new_information": info, "modification": mod, "explanation": why})

    for t, rs in sorted(by.items()):
        oc = [r["outcome"] for r in rs]
        if "pass" in oc and "fail" in oc and len(rs) < REPEATS:
            add("A1", t, f"{t} has mixed outcomes", {"runs": len(rs), "outcomes": oc},
                f"{oc.count('fail')} fail and {oc.count('pass')} pass at one setup",
                {"add_runs": {t: REPEATS - len(rs)}},
                f"one more verdict cannot settle an intermittent test; {REPEATS} runs give a failure rate")
        prio = sel.get(t, {}).get("priority")
        if oc == ["fail"] and prio in ("mandatory", "high"):
            add("A2", t, f"{t} failed in its only run", {"runs": 1, "outcomes": oc},
                f"execution {rs[0]['execution_id']} failed", {"add_runs": {t: 1}},
                "a second run at the same setup separates a deterministic failure from a one-off")
    readers = plan.get("module_readers") or {}
    left = {e["test"] for e in plan["excluded_tests"] if e["reason"].startswith("budget")}
    for t, rs in sorted(by.items()):
        if not any(r["outcome"] == "fail" for r in rs):
            continue
        for mod, ts in sorted(readers.items()):
            if t in ts:
                extra = sorted(x for x in ts if x in left and x not in by)
                if extra:
                    add("A3", f"{mod}", f"{t} failed and reads {mod}", {"left_out_for_budget": extra},
                        f"a failure on {mod}", {"add_tests": extra},
                        f"the budget left out {', '.join(extra)}; a failure on {mod} makes them diagnostic, so they "
                        f"are added (the campaign may now exceed its budget)")
    for r in results:
        if r["outcome"] == "blocked":
            add("A4", r["test"], f"prerequisite of {r['test']} failed", {"test": r["test"]}, r.get("reason", ""),
                {"block": [r["test"]]}, "a failing prerequisite would make this test's result undiagnostic; it is "
                                         "reported as blocked and unmet, not as passed")
    return out


def apply(plan: Dict[str, Any], decision: Dict[str, Any]) -> Dict[str, Any]:
    """Turn a decision into tasks to add.  Refuses anything that removes verification."""
    mod = decision["modification"]
    allowed = {"add_runs", "add_tests", "block"}
    if set(mod) - allowed:
        raise PolicyError(f"adaptive rule {decision['rule']} tried {sorted(set(mod) - allowed)}: rules may only "
                          f"add runs or record blocked tests")
    mand = {s["test"] for s in plan["selected_tests"] if s["priority"] == "mandatory"}
    if decision["rule"] != "A4" and set(mod.get("block", [])) & mand:
        raise PolicyError("only a failed prerequisite (A4) can block a mandatory test, and it stays unmet")
    return {"add_runs": dict(mod.get("add_runs") or {}), "add_tests": list(mod.get("add_tests") or [])}
