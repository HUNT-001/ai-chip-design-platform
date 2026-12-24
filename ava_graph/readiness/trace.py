"""Requirement -> objective -> test/property -> evidence, with a state at every level.

Evidence counts for the target only when it is fresh (``freshness``) and its VOE
assessment is one a verdict may rest on (``VALID_VOE``).  Stale or invalid evidence is
listed beside the state, never inside it.

Stage evidence (one stage of one catalog test):
    PASS / FAIL                 a fresh, valid verdict (FAIL wins over PASS)
    NO_VERDICT                  fresh results exist but none is a verdict (error, timeout,
                                unproven, inconclusive, incomplete output)
    EVIDENCE_INCOMPLETE         a fresh verdict whose VOE assessment is incomplete or unverified
    EVIDENCE_INVALID            a fresh verdict whose VOE assessment is invalid or contradictory
    BLOCKED                     not run because a tool was unavailable or a prerequisite failed
    STALE                       only stale results
    NOT_EXECUTED                no result at all

Objective states: VERIFIED, PARTIALLY_VERIFIED (some, not all, policy-mandatory verifying
tests passed), INSUFFICIENT_STRENGTH (passes, none strong enough for ``needs``), FAILED,
CONTRADICTORY (a fresh pass and a fresh fail from different tests), INCOMPLETE, STALE,
BLOCKED, NOT_EXECUTED, UNTESTED.

Requirement states: VERIFIED_WITH_EVIDENCE, INCOMPLETELY_VERIFIED, FAILED, BLOCKED, WAIVED
(every unverified objective has a waiver in force; shown apart from verified), UNMAPPED,
UNKNOWN (mapped, no evidence at all).  The mapping state (MAPPED, PARTIALLY_MAPPED,
UNMAPPED) is reported separately: a PARTIALLY_MAPPED requirement can never be verified.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..vcampaign import assess as VA
from ..vcampaign import stages as ST
from . import requirements as RQ

VALID_VOE = {"SUPPORTED", "VERIFIED", "FAILED"}
INCOMPLETE_VOE = {"INCOMPLETE", "UNVERIFIED", None}
INVALID_VOE = {"INVALID", "CONTRADICTORY"}
NO_VERDICT = {"ERROR", "TIMEOUT", "INCONCLUSIVE", "UNPROVEN", "INVALID", "INCOMPLETE", "SKIPPED"}


def _stage_evidence(results: List[Dict[str, Any]], idx: Dict[str, Any], fresh: Dict[str, Dict[str, Any]],
                    want_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """``want_config``: the catalog stage's configuration (``vcampaign.stages.stage_config``).  A result
    recorded under another configuration is evidence of another test and is set aside as STALE_CONFIG."""
    use, stale, rejected = [], [], []
    for r in results:
        eid = r.get("execution_id")
        if eid is None:
            continue
        f = (fresh.get(eid) or {}).get("state")
        cfg = (idx["executions"].get(eid) or {}).get("config")
        if f == "FRESH" and want_config is not None and cfg != want_config:
            f = "STALE_CONFIG"
        if f != "FRESH":
            stale.append({"result_id": r["result_id"], "freshness": f})
            continue
        use.append(r)
    blocked = [r for r in results if r.get("execution_id") is None or
               str(r.get("reason", "")).startswith("tool unavailable")]
    verdicts = []
    for r in use:
        if r["classification"] not in ("PASS", "FAIL"):
            continue
        voe = ((idx["executions"].get(r["execution_id"]) or {}).get("voe") or {}).get("overall")
        if voe in INVALID_VOE:
            rejected.append({"result_id": r["result_id"], "voe": voe, "why": "EVIDENCE_INVALID"})
        elif voe not in VALID_VOE:
            rejected.append({"result_id": r["result_id"], "voe": voe, "why": "EVIDENCE_INCOMPLETE"})
        else:
            verdicts.append(r)
    fails = [r for r in verdicts if r["classification"] == "FAIL"]
    passes = [r for r in verdicts if r["classification"] == "PASS"]
    if fails:
        st = "FAIL"
    elif passes:
        st = "PASS"
    elif rejected:
        st = "EVIDENCE_INVALID" if any(x["why"] == "EVIDENCE_INVALID" for x in rejected) else "EVIDENCE_INCOMPLETE"
    elif any(r["classification"] in NO_VERDICT for r in use):
        st = "NO_VERDICT"
    elif blocked and not use:
        st = "BLOCKED"
    elif stale:
        st = "STALE"
    else:
        st = "NOT_EXECUTED"
    best = max(passes, key=lambda r: VA.STRENGTH_RANK.get(r.get("strength"), -1)) if passes else None
    return {"state": st, "strength": best and best.get("strength"),
            "results": [r["result_id"] for r in use], "verdicts": [r["result_id"] for r in verdicts],
            "executions": sorted({r["execution_id"] for r in use}), "stale": stale, "rejected": rejected,
            "failing": [r["result_id"] for r in fails],
            "blocked_reason": blocked[0].get("reason") if blocked and st == "BLOCKED" else None}


def test_states(catalog: Dict[str, Any], idx: Dict[str, Any], fresh: Dict[str, Dict[str, Any]]
                ) -> Dict[str, Dict[str, Any]]:
    by_stage: Dict[str, List[Dict[str, Any]]] = {}
    for r in idx["results"]:
        by_stage.setdefault(r["stage"], []).append(r)
    out = {}
    order = ["FAIL", "EVIDENCE_INVALID", "EVIDENCE_INCOMPLETE", "NO_VERDICT", "BLOCKED", "STALE", "NOT_EXECUTED"]
    for t in catalog.get("tests") or []:
        stages = {s["id"]: _stage_evidence(by_stage.get(s["id"]) or [], idx, fresh, ST.stage_config(s))
                  for s in t["stages"]}
        sts = {v["state"] for v in stages.values()}
        if sts == {"PASS"}:
            st = "PASS"
        else:
            st = next((o for o in order if o in sts), "NOT_EXECUTED")
        checks = [v for sid, v in stages.items() if next(s for s in t["stages"] if s["id"] == sid)["kind"]
                  not in ("verilator_build", "icarus_build", "cocotb_build")]
        strength = max((c["strength"] for c in checks if c["strength"]), key=lambda s: VA.STRENGTH_RANK.get(s, -1),
                       default=None) if st == "PASS" else None
        out[t["id"]] = {"state": st, "strength": strength, "stages": stages,
                        "independence_group": t.get("independence_group"),
                        "executions": sorted({e for v in stages.values() for e in v["executions"]})}
    return out


def objective_states(catalog: Dict[str, Any], tests: Dict[str, Dict[str, Any]], mandatory_tests: List[str]
                     ) -> Dict[str, Dict[str, Any]]:
    vt: Dict[str, List[str]] = {}
    for t in catalog.get("tests") or []:
        for v in t.get("verifies") or []:
            vt.setdefault(v["objective"], []).append(t["id"])
    out = {}
    for o in catalog.get("objectives") or []:
        oid, need = o["id"], o.get("needs", "any_strength")
        ts = sorted(vt.get(oid) or [])
        if not ts:
            out[oid] = {"state": "UNTESTED", "tests": [], "passing": [], "failing": [], "needs": need,
                        "criticality": o.get("criticality", "normal"), "modules": o.get("modules") or []}
            continue
        st = {t: tests[t]["state"] for t in ts}
        passing = [t for t in ts if st[t] == "PASS"]
        strong = [t for t in passing if need != "exhaustive" or tests[t]["strength"] == "exhaustive"]
        failing = [t for t in ts if st[t] == "FAIL"]
        mand = [t for t in ts if t in mandatory_tests]
        if failing and passing:
            state = "CONTRADICTORY" if any(tests[p]["independence_group"] != tests[f]["independence_group"]
                                           for p in passing for f in failing) else "FAILED"
        elif failing:
            state = "FAILED"
        elif strong and all(st[t] == "PASS" for t in mand):
            state = "VERIFIED"
        elif strong:
            state = "PARTIALLY_VERIFIED"
        elif passing:
            state = "INSUFFICIENT_STRENGTH"
        elif any(st[t] in ("EVIDENCE_INVALID", "EVIDENCE_INCOMPLETE", "NO_VERDICT") for t in ts):
            state = "INCOMPLETE"
        elif any(st[t] == "BLOCKED" for t in ts):
            state = "BLOCKED"
        elif any(st[t] == "STALE" for t in ts):
            state = "STALE"
        else:
            state = "NOT_EXECUTED"
        out[oid] = {"state": state, "tests": ts, "test_states": st, "passing": passing, "strong": strong,
                    "failing": failing, "mandatory_tests": mand, "needs": need,
                    "passing_groups": sorted({tests[t]["independence_group"] for t in strong}),
                    "criticality": o.get("criticality", "normal"), "modules": o.get("modules") or []}
    return out


def requirement_states(reqs: Dict[str, Any], catalog: Dict[str, Any], objectives: Dict[str, Dict[str, Any]],
                       waived_objectives: Dict[str, List[str]]) -> Dict[str, Dict[str, Any]]:
    """``waived_objectives``: objective id -> ids of waivers in force for it."""
    mp = RQ.mapping(reqs, catalog)
    out = {}
    for r in reqs.get("requirements") or []:
        m = mp[r["id"]]
        os_ = {o: objectives[o]["state"] for o in m["objectives"]}
        unver = [o for o, s in os_.items() if s != "VERIFIED"]
        waived = {o: waived_objectives[o] for o in unver if waived_objectives.get(o)}
        if m["state"] == "UNMAPPED":
            st = "UNMAPPED"
        elif any(s in ("FAILED", "CONTRADICTORY") for s in os_.values()) and \
                not all(o in waived for o, s in os_.items() if s in ("FAILED", "CONTRADICTORY")):
            st = "FAILED"
        elif not unver and m["state"] == "MAPPED":
            st = "VERIFIED_WITH_EVIDENCE"
        elif unver and len(waived) == len(unver) and m["state"] == "MAPPED":
            st = "WAIVED"
        elif any(s == "BLOCKED" for o, s in os_.items() if o not in waived):
            st = "BLOCKED"
        elif all(s in ("NOT_EXECUTED", "UNTESTED") for s in os_.values()):
            st = "UNKNOWN"
        else:
            st = "INCOMPLETELY_VERIFIED"
        out[r["id"]] = {"state": st, "mapping": m["state"], "mandatory": bool(r.get("mandatory")),
                        "criticality": r.get("criticality", "normal"), "objectives": os_,
                        "missing_objectives": m["missing_objectives"], "untested_objectives": m["untested_objectives"],
                        "unverified_objectives": unver, "waived_objectives": waived, "modules": m["modules"],
                        "tests": m["tests"]}
    return out
