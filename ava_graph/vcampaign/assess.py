"""Campaign-level assessment: many dimensions, separate claims, no single score.

Every execution is first taken in by VOE (``voe/evidence_intake.EvidenceIntake``,
used as a library, unchanged): validated, stored, assessed by
``ava_evidence.trust`` and given witnesses.  The campaign assessment then
reads those per-execution assessments together with the normalized results
and the conflict records.

Five claims are kept apart, because they are different claims:

    executions_observed   the stage ran and its exit status was observed
    evidence_intact       VOE re-hashed the files and they match the record
    test_results          a result's verdict is backed by its tool's own output
    objectives            each stated objective: MET / VIOLATED / PARTIAL /
                          UNADDRESSED / INSUFFICIENT_STRENGTH / UNRESOLVED
    design_correctness    always NOT_CLAIMED: no campaign result says the design is
                          correct.  OBJECTIVES_MET means each stated objective's
                          evidence passed at the strength the objective asked for.

``overall``, first rule that applies:

    A1 INVALID           an execution record or its evidence is broken
    A2 VIOLATED          a required objective has a backed FAIL
    A3 CONFLICTED        an unresolved conflict and no violated objective
    A4 INCOMPLETE        a required objective is not MET for lack of evidence, or what
                         ran is not fully identified (provenance not INTACT)
    A5 OBJECTIVES_MET    every required objective is MET and provenance is INTACT

There is deliberately no VERIFIED state at campaign level.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import trust as TR

from . import spec as SP

STRENGTH_RANK = {None: -1, "build": 0, "sampled": 1, "directed": 1, "bounded": 2, "exhaustive": 3}
SCHEMA = "ava-vcampaign-assessment/1.0"
_ROOT = Path(__file__).resolve().parents[2]


def _intake_class():
    """VOE's EvidenceIntake, loaded from voe/ by path (voe/ is not a package and is not changed)."""
    if "evidence_intake" in sys.modules:
        return sys.modules["evidence_intake"].EvidenceIntake
    path = _ROOT / "voe" / "evidence_intake.py"
    spec = importlib.util.spec_from_file_location("evidence_intake", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["evidence_intake"] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod.EvidenceIntake


def voe_intake(store_root: Path, records: List[Dict[str, Any]], bases: Dict[str, Dict[str, Path]]
               ) -> Dict[str, Dict[str, Any]]:
    """execution_id -> {accepted, stored, overall, rule, ..., voe_status, witnesses}."""
    intake = _intake_class()(Path(store_root))
    out: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        eid = rec.get("execution_id")
        b = bases.get(eid)
        res = intake.ingest(rec, base_dir=b)
        a = res.assessment or {}
        ev = intake.to_voe_evidence(eid, base_dir=b) if res.accepted else None
        out[eid] = {"accepted": res.accepted, "stored": res.stored, "reason": res.reason,
                    "overall": a.get("overall"), "rule": a.get("rule"),
                    "integrity": a.get("evidence_integrity"), "completeness": a.get("evidence_completeness"),
                    "reproducibility": a.get("reproducibility"), "independent": a.get("independent_verification"),
                    "voe_status": (ev or {}).get("status"), "witnesses": len(res.witnesses)}
    return out


def _objective(o: Dict[str, Any], spec: Dict[str, Any], results: List[Dict[str, Any]],
               trust: Dict[str, Dict[str, Any]], conflicts: List[Dict[str, Any]]) -> Dict[str, Any]:
    stage_ids = [s["id"] for s in SP.stages_for(spec, o["id"])]
    rs = [r for r in results if r["stage"] in stage_ids]
    usable = [r for r in rs if r["classification"] in ("PASS", "FAIL")
              and trust.get(r.get("execution_id") or "", {}).get("overall") not in (TR.INVALID, None)]
    fails = [r for r in usable if r["classification"] == "FAIL"]
    passes = [r for r in usable if r["classification"] == "PASS"]
    reached = {r["stage"] for r in usable}
    missing = [s for s in stage_ids if s not in reached]
    best = max((r.get("strength") for r in passes), key=lambda s: STRENGTH_RANK.get(s, -1), default=None)
    ids = {r["result_id"] for r in rs}
    involved = [c["conflict_id"] for c in conflicts
                if ids & set(c.get("pass", []) + c.get("fail", []) + c.get("results", []))]
    need = o.get("needs", "any_strength")
    if fails:
        status = "VIOLATED"
    elif involved:
        status = "UNRESOLVED"
    elif not usable:
        status = "UNADDRESSED"
    elif missing:
        status = "PARTIAL"
    elif need == "exhaustive" and best != "exhaustive":
        status = "INSUFFICIENT_STRENGTH"
    else:
        status = "MET"
    return {"id": o["id"], "claim": o.get("claim"), "required": o.get("required", True), "needs": need,
            "status": status, "stages": stage_ids, "stages_without_verdict": missing,
            "addressed": not missing, "best_strength": best,
            "fail_results": sorted(r["result_id"] for r in fails),
            "pass_results": sorted(r["result_id"] for r in passes),
            "unusable_results": sorted(r["result_id"] for r in rs if r not in usable),
            "conflicts": involved}


def assess(spec: Dict[str, Any], results: List[Dict[str, Any]], trust: Dict[str, Dict[str, Any]],
           conflicts: List[Dict[str, Any]], notes: Optional[List[Dict[str, Any]]] = None,
           records: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    records = records or {}
    objs = [_objective(o, spec, results, trust, conflicts) for o in spec["objectives"]]
    required = [o for o in objs if o["required"]]
    executed = [r for r in records.values() if (r.get("execution") or {}).get("exit_status") is not None]
    overalls = [t.get("overall") for t in trust.values()]

    provenance = "INTACT"
    for rec in records.values():
        src = rec.get("source") or {}
        tools = [t for t in rec.get("tools") or [] if t.get("name") != "python"]
        if src.get("commit") is None or src.get("dirty") is not False or any(t.get("version") is None for t in tools):
            provenance = "PARTIAL"
    if any(o == TR.INVALID for o in overalls):
        provenance = "BROKEN"
    integ = [t.get("integrity") for t in trust.values() if t.get("integrity")]
    completeness = ("MISSING" if not records else
                    "COMPLETE" if all(t.get("completeness") == "COMPLETE" for t in trust.values()) else "PARTIAL")
    bad_exec = [r["result_id"] for r in results if r.get("execution_id") and
                r["classification"] in ("INVALID", "ERROR", "TIMEOUT", "INCOMPLETE")]
    tools_with_verdicts = sorted({t["name"] for r in results if r["classification"] in ("PASS", "FAIL")
                                  and r["role"] != "build" for t in r["tools"]})
    open_conflicts = [c for c in conflicts if not c.get("resolved")]
    consistency = ("CONFLICTED" if open_conflicts else
                   "SINGLE_TOOL" if len(tools_with_verdicts) < 2 else "CONSISTENT")
    repro = sorted({t.get("reproducibility") for t in trust.values() if t.get("reproducibility")})

    if any(o == TR.INVALID for o in overalls):
        overall, rule = "INVALID", "A1 an execution record or its evidence is broken"
    elif any(o["status"] == "VIOLATED" for o in required):
        overall, rule = "VIOLATED", "A2 a required objective has a backed FAIL"
    elif open_conflicts:
        overall, rule = "CONFLICTED", "A3 an unresolved conflict and no violated objective"
    elif any(o["status"] != "MET" for o in required):
        overall, rule = "INCOMPLETE", "A4 a required objective is not MET for lack of evidence"
    elif provenance != "INTACT":
        overall, rule = "INCOMPLETE", "A4 the objectives passed, but what ran is not fully identified " \
                                      "(unknown commit, dirty tree or unknown tool version)"
    else:
        overall, rule = "OBJECTIVES_MET", "A5 every required objective is MET"

    return {
        "schema": SCHEMA, "overall": overall, "rule": rule,
        "dimensions": {
            "provenance_integrity": provenance,
            "evidence_integrity": ("INTACT" if integ and all(i == "INTACT" for i in integ) else
                                   "BROKEN" if "BROKEN" in integ else "PARTIAL" if integ else "UNCHECKED"),
            "evidence_completeness": completeness,
            "execution_validity": "VALID" if not bad_exec else f"{len(bad_exec)} results without a valid verdict",
            "objective_coverage": {"required": len(required),
                                   "addressed": sum(o["addressed"] for o in required),
                                   "met": sum(o["status"] == "MET" for o in required)},
            "cross_tool_consistency": consistency,
            "tools_with_verdicts": tools_with_verdicts,
            "reproducibility": repro or ["NOT_VERIFIED"],
            "verification_strength": {o["id"]: o["best_strength"] for o in objs},
        },
        "claims": {
            "executions_observed": {"observed": len(executed), "stages": len(spec["stages"])},
            "evidence_intact": {"supported_or_better": sum(o in (TR.SUPPORTED, TR.VERIFIED) for o in overalls),
                                "failed": sum(o == TR.FAILED for o in overalls),
                                "other": sum(o not in (TR.SUPPORTED, TR.VERIFIED, TR.FAILED) for o in overalls)},
            "test_results": {"backed_pass": sum(r["classification"] == "PASS" for r in results),
                             "backed_fail": sum(r["classification"] == "FAIL" for r in results),
                             "no_verdict": sum(r["classification"] not in ("PASS", "FAIL") for r in results)},
            "objectives": {o["id"]: o["status"] for o in objs},
            "design_correctness": "NOT_CLAIMED",
        },
        "objectives": objs,
        "conflicts": [c["conflict_id"] for c in open_conflicts],
        "notes": notes or [],
        "not_claimed": ["design correctness", "coverage closure",
                        "independence of runs that share RTL, a testbench or a golden model",
                        "anything beyond a formal check's depth when it is bounded"],
    }


def final_state(spec: Dict[str, Any], scheduler_state: str, assessment: Dict[str, Any],
                results: List[Dict[str, Any]]) -> str:
    """The campaign's final vstate (see spec.py).  Independent of whether the design passed."""
    if scheduler_state == "CANCELLED":
        return "CANCELLED"
    if assessment["overall"] == "INVALID":
        return "INVALID"
    req = [o for o in assessment["objectives"] if o["required"]]
    if all(o["addressed"] for o in req):
        return "COMPLETED"
    by_stage: Dict[str, List[str]] = {}
    for r in results:
        by_stage.setdefault(r["stage"], []).append(r["classification"])
    unaddressed = [o for o in req if not o["addressed"]]
    if any("TIMEOUT" in by_stage.get(s, []) for o in unaddressed for s in o["stages_without_verdict"]):
        return "TIMED_OUT"
    if not any(r["classification"] in ("PASS", "FAIL") for r in results):
        return "FAILED" if scheduler_state == "FAILED" else "INCOMPLETE"
    if any(o["addressed"] for o in req):
        return "PARTIALLY_COMPLETED"
    return "INCOMPLETE"
