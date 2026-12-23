"""Verification risk for a revision change: deterministic, explained, never lowered by missing data.

    rk = assess(impact, model)

Each module in the impact (direct, indirect, potential, unknown) gets a score
that is the sum of the factors in ``FACTORS``.  Every factor names its kind:

``deterministic``  read from the change itself or the catalog (change class, size,
                   dependency position, objective criticality)
``statistical``    counted from recorded execution history (failures, regressions,
                   intermittent outcomes); with little history these are counts, not rates
``heuristic``      a stated assumption (a sibling may be affected; an unclassified
                   change is treated as risky)
``missing``        information that is absent: it *adds* points, so a module nobody
                   tests, or with no history, never looks safe

Mandatory verification is decided by policy (``select.py``), not by this score:
a low score never removes a mandatory test.  Levels: score >= 6 high, >= 3
medium, otherwise low.  The weights are a fixed, listed policy.  They are not
fitted and not calibrated probabilities; ``calibration`` in the output says so.

The Day 8 graph risk model (``campaign.risk``) is reused when a graph is passed:
its per-module score is added as factor D8 with its own factor list attached.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import knowledge as K

SCHEMA = "ava-vplan-risk/1.0"
HIGH, MEDIUM = 6, 3
CLASS_POINTS = {
    "state_machine": 3, "reset_behavior": 3, "interface_modification": 3, "header_or_macro_modification": 3,
    "unclassified": 3, "module_added": 3, "module_removed": 3, "parameter_modification": 2,
    "memory_or_storage": 2, "pipeline": 2, "instance_parameter_override": 3, "handshake_interface": 2, "arithmetic_datapath": 2,
    "assertion_or_verification_only": 0, "documentation_only": 0,
}
FACTORS = {
    "C1": ("change_class", "deterministic", "points of the riskiest change class on the module (CLASS_POINTS)"),
    "C2": ("change_size", "deterministic", "+1 above 20 changed lines, +2 above 60"),
    "C3": ("classification_uncertainty", "heuristic", "+2 when the change is unclassified, +1 when classes are mixed"),
    "D1": ("dependency_position", "deterministic", "indirect through changed ports or parameters +2, through "
                                                    "logic only +1"),
    "D2": ("sibling_of_protocol_change", "heuristic", "+1: shares a parent with a module whose interface changed"),
    "O1": ("objective_criticality", "deterministic", "+2 if a critical objective on the module is exposed, "
                                                      "+1 if a high one is"),
    "H1": ("linked_test_failures", "statistical", "+1 per recorded failure of a linked test, up to 2"),
    "H2": ("prior_regression_here", "statistical", "+2: a linked test failed at a revision that changed this module"),
    "H3": ("intermittent_linked_test", "statistical", "+1: a linked test both passed and failed at one revision"),
    "M1": ("no_linked_test", "missing", "+3: no test is linked to the module by any basis"),
    "M2": ("only_inferred_links", "missing", "+1: every linked test is linked only by an inferred rule"),
    "M3": ("no_history", "missing", "+1: no linked test has a recorded execution"),
    "M4": ("unknown_impact", "missing", "+3: the module's impact could not be computed"),
    "D8": ("day8_graph_risk", "deterministic", "the Day 8 graph risk score, when a graph is given"),
}


def _f(fid: str, points: int, detail: str, evidence: Optional[List[str]] = None) -> Dict[str, Any]:
    name, kind, _ = FACTORS[fid]
    return {"id": fid, "name": name, "kind": kind, "points": points, "detail": detail, "evidence": evidence or []}


def level(score: int) -> str:
    return "high" if score >= HIGH else "medium" if score >= MEDIUM else "low"


def assess(imp: Dict[str, Any], model: Dict[str, Any], graph: Any = None) -> Dict[str, Any]:
    mt = K.module_tests(model)
    hs = K.history_stats(model)
    om = K.objective_modules(model)
    direct = {r["module"]: r for r in imp["modules"]["direct"]}
    indirect = {r["module"]: r for r in imp["modules"]["indirect"]}
    potential = {r["module"]: r for r in imp["modules"]["potential"]}
    unknown = {r["module"]: r for r in imp["modules"]["unknown"]}
    d8 = {}
    if graph is not None:
        try:
            from ..campaign import risk as RK
            d8 = {r["module"]: r for r in RK.assess(graph, modules=sorted(direct))["modules"]}
        except Exception as exc:  # noqa: BLE001 - a graph without these modules adds nothing
            d8 = {"_error": {"error": f"{type(exc).__name__}: {exc}"[:200]}}
    rows = []
    for mod in sorted(set(direct) | set(indirect) | set(potential) | set(unknown)):
        fs: List[Dict[str, Any]] = []
        if mod in direct:
            cls = direct[mod]["classes"]
            pts = max((CLASS_POINTS.get(c, 3) for c in cls), default=0)
            fs.append(_f("C1", pts, "classes: " + ", ".join(cls)))
            n = direct[mod].get("changed_lines", 0)
            if n > 60:
                fs.append(_f("C2", 2, f"{n} changed lines"))
            elif n > 20:
                fs.append(_f("C2", 1, f"{n} changed lines"))
            if direct[mod]["confidence"] == "low":
                fs.append(_f("C3", 2, "the changed lines match no class"))
            elif direct[mod]["confidence"] == "medium":
                fs.append(_f("C3", 1, "the changed lines match several classes"))
        elif mod in indirect:
            r = indirect[mod]
            fs.append(_f("D1", 2 if r["boundary"] == "ports_or_parameters" else 1,
                         " -> ".join(r["instantiation_path"])))
        elif mod in potential:
            fs.append(_f("D2", 1, potential[mod]["reason"]))
        if mod in unknown:
            fs.append(_f("M4", 3, unknown[mod]["why"]))
        exposed = [o for o in imp["objectives"].values() if mod in om.get(o["objective"], [])
                   and o["exposure"] in ("direct", "related", "unknown")]
        crit = [o["objective"] for o in exposed if o["criticality"] == "critical"]
        high = [o["objective"] for o in exposed if o["criticality"] == "high"]
        if crit:
            fs.append(_f("O1", 2, "critical: " + ", ".join(crit), crit))
        elif high:
            fs.append(_f("O1", 1, "high: " + ", ".join(high), high))
        tests = mt.get(mod, {})
        if not tests:
            fs.append(_f("M1", 3, f"no test is linked to {mod}"))
        else:
            if all(b == "inferred" for b in tests.values()):
                fs.append(_f("M2", 1, "inferred links only: " + ", ".join(sorted(tests))))
            fails = sum(hs[t]["fails"] for t in tests if t in hs)
            if fails:
                fs.append(_f("H1", min(2, fails), f"{fails} recorded failure(s) of linked tests",
                             sorted(t for t in tests if hs.get(t, {}).get("fails"))))
            regs = [h for h in model["history"] if h.get("outcome") == "fail" and mod in (h.get("changed_modules") or [])]
            if regs:
                fs.append(_f("H2", 2, f"{len(regs)} failure(s) at revisions that changed {mod}",
                             sorted({h.get("execution") or h.get("test") for h in regs})))
            fl = sorted(t for t in tests if hs.get(t, {}).get("flaky"))
            if fl:
                fs.append(_f("H3", 1, "intermittent: " + ", ".join(fl), fl))
            if not any(hs.get(t, {}).get("runs") for t in tests):
                fs.append(_f("M3", 1, "no recorded execution of any linked test"))
        if mod in d8 and isinstance(d8[mod], dict) and "score" in d8[mod]:
            fs.append(_f("D8", int(d8[mod]["score"]), "Day 8 graph risk " + d8[mod]["level"],
                         [f["id"] for f in d8[mod]["factors"]]))
        score = sum(f["points"] for f in fs)
        band = ("direct" if mod in direct else "indirect" if mod in indirect else
                "potential" if mod in potential else "unknown")
        missing = [f["detail"] for f in fs if f["kind"] == "missing"]
        rows.append({"module": mod, "band": band, "score": score, "level": level(score), "factors": fs,
                     "by_kind": {k: [f["id"] for f in fs if f["kind"] == k]
                                 for k in ("deterministic", "statistical", "heuristic", "missing")},
                     "missing_information": missing,
                     "contradictory_evidence": _contradictions(mod, tests, hs),
                     "linked_tests": tests,
                     "recommended": _recommend(mod, band, score, tests)})
    rows.sort(key=lambda r: (-r["score"], r["module"]))
    test_risk: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        for t in r["linked_tests"]:
            if t not in test_risk or test_risk[t]["score"] < r["score"]:
                test_risk[t] = {"score": r["score"], "level": r["level"], "module": r["module"]}
    obj_risk = {}
    for oid, o in imp["objectives"].items():
        mods = [r for r in rows if r["module"] in om.get(oid, [])]
        top = max(mods, key=lambda r: r["score"], default=None)
        obj_risk[oid] = {"score": top["score"] if top else None, "level": top["level"] if top else "unknown",
                         "module": top["module"] if top else None, "exposure": o["exposure"]}
    hist_runs = sum(s["runs"] for s in hs.values())
    return {"schema": SCHEMA, "modules": rows, "tests": test_risk, "objectives": obj_risk,
            "overall": rows[0]["level"] if rows else "low",
            "method": {"factors": {k: {"name": v[0], "kind": v[1], "meaning": v[2]} for k, v in FACTORS.items()},
                       "class_points": CLASS_POINTS, "levels": {"high": f">= {HIGH}", "medium": f">= {MEDIUM}"},
                       "not_scored": ["number of dependents (blast radius is reported, not scored)"],
                       "nature": "fixed policy weights; a prioritisation heuristic, not a probability"},
            "calibration": {"history_runs": hist_runs,
                            "status": "not calibrated: scores rank work; they are not probabilities of a defect",
                            "why": "calibration needs held-out labelled regressions; see "
                                   "docs/day15/RISK_MODEL_CALIBRATION_AND_LIMITATIONS.md"},
            "day8": "reused" if d8 and "_error" not in d8 else ("error" if "_error" in d8 else "no graph given")}


def _contradictions(mod: str, tests: Dict[str, str], hs: Dict[str, Dict[str, Any]]) -> List[str]:
    out = []
    for t in sorted(tests):
        s = hs.get(t) or {}
        if s.get("runs") and not s.get("fails") and tests[t] == "historical_failure":
            out.append(f"{t} is linked by a historical failure but has no failure in the loaded history")
    return out


def _recommend(mod: str, band: str, score: int, tests: Dict[str, str]) -> str:
    if not tests:
        return f"no test reaches {mod}: add one or record the gap as accepted before sign-off"
    lv = level(score)
    names = ", ".join(sorted(tests))
    if lv == "high":
        return f"run every linked test ({names}); expand on any failure"
    if lv == "medium":
        return f"run the strongest-linked tests ({names})"
    return "covered by policy and the strongest-linked test"
