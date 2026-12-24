"""Verification gaps: the difference between intended and demonstrated verification.

Each gap has one class (``CLASSES``), a subject (requirement, objective, test, property,
module or execution), a severity from the criticality it touches, the records it rests
on, its confidence limits and the closure action it calls for.  A gap is a verification
gap, never a design defect: TEST_FAILED says a check failed, not where the bug is.
A waiver in force marks a gap ``waived``; it does not remove it.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

CLASSES = ("REQUIREMENT_UNMAPPED", "OBJECTIVE_UNTESTED", "TEST_NOT_EXECUTED", "TEST_FAILED", "COVERAGE_UNMEASURED",
           "COVERAGE_INSUFFICIENT", "PROPERTY_UNPROVEN", "ASSERTION_NOT_EVALUATED", "EVIDENCE_INCOMPLETE",
           "EVIDENCE_INVALID", "CONTRADICTORY_RESULTS", "STALE_EVIDENCE", "WAIVER_REQUIRED",
           "BLOCKED_BY_DEPENDENCY", "UNKNOWN_GAP")
SEVERITY = {"critical": 4, "high": 3, "normal": 2, "low": 1}
ACTION = {
    "REQUIREMENT_UNMAPPED": ("correct_objective_mapping", "requirements review"),
    "OBJECTIVE_UNTESTED": ("request_human_review", "write a test or property for the objective"),
    "TEST_NOT_EXECUTED": ("execute_existing_test", "Day 14 campaign"),
    "STALE_EVIDENCE": ("execute_existing_test", "Day 14 campaign (re-run on the target)"),
    "EVIDENCE_INCOMPLETE": ("execute_existing_test", "Day 14 campaign (re-run with complete evidence)"),
    "EVIDENCE_INVALID": ("repair_verification_infrastructure", "VOE findings, then re-run"),
    "TEST_FAILED": ("request_human_review", "Day 16 triage and root-cause workflow"),
    "CONTRADICTORY_RESULTS": ("run_reference_model_comparison", "independent check, then review"),
    "PROPERTY_UNPROVEN": ("run_formal_property", "formal stage in prove mode / deeper induction"),
    "ASSERTION_NOT_EVALUATED": ("execute_missing_assertion", "enable and run the harness"),
    "COVERAGE_UNMEASURED": ("collect_missing_coverage", "Verilator run with --coverage"),
    "COVERAGE_INSUFFICIENT": ("expand_test_suite", "more seeds or directed stimulus for the module"),
    "BLOCKED_BY_DEPENDENCY": ("repair_verification_infrastructure", "install the tool or fix the prerequisite"),
    "WAIVER_REQUIRED": ("request_human_review", "renew the waiver or close the gap"),
    "UNKNOWN_GAP": ("request_human_review", "inspect the records"),
}


def _gid(cls: str, subject: str) -> str:
    return "GAP-" + hashlib.sha256(f"{cls}\x1f{subject}".encode()).hexdigest()[:12]


def _gap(cls: str, subject: str, *, crit: str, reqs: List[str], objective: Optional[str] = None,
         modules: Optional[List[str]] = None, tests: Optional[List[str]] = None, records: Optional[List[str]] = None,
         why: str = "", limits: str = "", mandatory: bool = False) -> Dict[str, Any]:
    act, flow = ACTION[cls]
    return {"gap_id": _gid(cls, subject), "class": cls, "subject": subject, "requirements": sorted(set(reqs)),
            "objective": objective, "modules": sorted(set(modules or [])), "tests": sorted(set(tests or [])),
            "records": sorted(set(records or [])), "severity": crit, "severity_rank": SEVERITY.get(crit, 2),
            "mandatory": mandatory, "why": why, "confidence_limits": limits, "recommended_action": act,
            "workflow": flow, "waived": False, "waivers": []}


def find(trace: Dict[str, Any], tests: Dict[str, Dict[str, Any]], objectives: Dict[str, Dict[str, Any]],
         props: Dict[str, Dict[str, Any]], cov: Dict[str, Any], cov_required: Dict[str, Dict[str, float]],
         policy_mandatory_tests: List[str]) -> List[Dict[str, Any]]:
    """All gaps.  ``cov_required``: module -> coverage type -> minimum percentage the policy asks for."""
    reqs_of_obj: Dict[str, List[str]] = {}
    mand_obj = set()
    crit_of_req = {}
    for rid, r in trace.items():
        crit_of_req[rid] = r["criticality"]
        for o in r["objectives"]:
            reqs_of_obj.setdefault(o, []).append(rid)
            if r["mandatory"]:
                mand_obj.add(o)
    out: Dict[str, Dict[str, Any]] = {}

    def add(g: Dict[str, Any]) -> None:
        out.setdefault(g["gap_id"], g)

    def crit_of(oid: str) -> str:
        cs = [objectives[oid]["criticality"]] + [crit_of_req[r] for r in reqs_of_obj.get(oid, [])]
        return max(cs, key=lambda c: SEVERITY.get(c, 2))

    for rid, r in sorted(trace.items()):
        if r["mapping"] == "UNMAPPED" or r["missing_objectives"]:
            add(_gap("REQUIREMENT_UNMAPPED", rid, crit=r["criticality"], reqs=[rid], modules=r["modules"],
                     mandatory=r["mandatory"],
                     why="no catalog objective" if r["mapping"] == "UNMAPPED" else
                     f"names objectives the catalog lacks: {r['missing_objectives']}",
                     limits="mapping is read from the requirement file and the catalog only"))
    for oid, o in sorted(objectives.items()):
        rq = reqs_of_obj.get(oid, [])
        c = crit_of(oid)
        mand = oid in mand_obj
        s = o["state"]
        if s == "UNTESTED":
            add(_gap("OBJECTIVE_UNTESTED", oid, crit=c, reqs=rq, objective=oid, modules=o["modules"], mandatory=mand,
                     why="no catalog test verifies the objective"))
        for t in o["tests"]:
            ts = tests[t]
            tst = ts["state"]
            ex = ts["executions"]
            base = dict(crit=c, reqs=rq, objective=oid, modules=o["modules"], tests=[t], records=ex,
                        mandatory=mand or t in policy_mandatory_tests)
            if tst == "NOT_EXECUTED":
                add(_gap("TEST_NOT_EXECUTED", f"{t}", why=f"{t} has no result on any revision", **base))
            elif tst == "STALE":
                add(_gap("STALE_EVIDENCE", f"{t}", why=f"{t} has results only from changed inputs",
                         limits="stale results are shown, not counted", **base))
            elif tst == "FAIL":
                add(_gap("TEST_FAILED", f"{t}", why=f"{t} reached a FAIL verdict on the target",
                         limits="a failed check says the design or the test is wrong, not which", **base))
            elif tst == "EVIDENCE_INCOMPLETE":
                add(_gap("EVIDENCE_INCOMPLETE", f"{t}", why=f"{t} passed but VOE did not find its evidence complete",
                         **base))
            elif tst == "EVIDENCE_INVALID":
                add(_gap("EVIDENCE_INVALID", f"{t}", why=f"VOE found {t}'s evidence invalid or contradictory", **base))
            elif tst == "BLOCKED":
                add(_gap("BLOCKED_BY_DEPENDENCY", f"{t}", why=f"{t} could not run: "
                         f"{next((v['blocked_reason'] for v in ts['stages'].values() if v['blocked_reason']), 'prerequisite')}",
                         **base))
            elif tst == "NO_VERDICT":
                add(_gap("EVIDENCE_INCOMPLETE", f"{t}", why=f"{t} ran but reached no verdict", **base))
        if s == "CONTRADICTORY":
            add(_gap("CONTRADICTORY_RESULTS", oid, crit=c, reqs=rq, objective=oid, modules=o["modules"],
                     tests=o["passing"] + o["failing"], mandatory=mand,
                     why=f"passes in {o['passing']} and fails in {o['failing']} on the same target"))
        if s == "INSUFFICIENT_STRENGTH":
            add(_gap("PROPERTY_UNPROVEN", oid, crit=c, reqs=rq, objective=oid, modules=o["modules"],
                     tests=o["passing"], mandatory=mand,
                     why=f"needs {o['needs']}; the passing evidence is "
                         f"{sorted({tests[t]['strength'] for t in o['passing']})}",
                     limits="a bounded pass says nothing beyond its depth"))
        if s == "PARTIALLY_VERIFIED":
            missing = [t for t in o["mandatory_tests"] if o["test_states"][t] != "PASS"]
            add(_gap("TEST_NOT_EXECUTED" if all(o["test_states"][t] in ("NOT_EXECUTED", "STALE") for t in missing)
                     else "EVIDENCE_INCOMPLETE", f"{oid}:mandatory", crit=c, reqs=rq, objective=oid,
                     modules=o["modules"], tests=missing, mandatory=True,
                     why=f"mandatory verifying tests without a fresh pass: {missing}"))
        if s == "UNKNOWN":
            add(_gap("UNKNOWN_GAP", oid, crit=c, reqs=rq, objective=oid, why="objective state unknown"))
    for pid, p in sorted(props.items()):
        rq = sorted({r for o in p.get("objectives") or [] for r in reqs_of_obj.get(o, [])})
        c = max([crit_of(o) for o in p.get("objectives") or [] if o in objectives] or ["normal"],
                key=lambda c: SEVERITY.get(c, 2))
        if p["result"] in ("DISABLED", "NOT_RUN") and p["kind"] == "assert":
            add(_gap("ASSERTION_NOT_EVALUATED", pid, crit=c, reqs=rq, tests=[p["test"]], why=p["why"],
                     objective=(p.get("objectives") or [None])[0]))
        elif p["result"] in ("UNPROVEN", "INCONCLUSIVE", "ERROR", "INVALID_CONFIGURATION") and p["kind"] == "assert":
            add(_gap("PROPERTY_UNPROVEN", pid, crit=c, reqs=rq, tests=[p["test"]], why=f"{p['result']}: {p['why']}",
                     objective=(p.get("objectives") or [None])[0]))
    avail = cov.get("availability") or {}
    obs = {(o["module"], o["coverage_type"]): o for o in cov.get("observations") or [] if o["integrity"] == "VALID"
           and o.get("fresh", True)}
    for mod, req in sorted(cov_required.items()):
        for t, minimum in sorted(req.items()):
            o = obs.get((mod, t))
            objs = sorted(o2 for o2, ob in objectives.items() if mod in ob["modules"])
            rq = sorted({r for x in objs for r in reqs_of_obj.get(x, [])})
            c = max([crit_of(x) for x in objs] or ["normal"], key=lambda c: SEVERITY.get(c, 2))
            if o is None and (avail.get(mod) or {}).get(t) == "NO_POINTS":
                continue      # instrumented, but the module has no point of this type: nothing to cover
            if o is None:
                add(_gap("COVERAGE_UNMEASURED", f"{mod}:{t}", crit=c, reqs=rq, modules=[mod],
                         why=f"policy asks for {t} coverage >= {minimum}% of {mod}; no valid fresh measurement "
                             f"({(avail.get(mod) or {}).get(t, 'NOT_MEASURED')})",
                         limits="an unmeasured metric is unknown, not zero"))
            elif (o["percentage"] or 0) < minimum:
                add(_gap("COVERAGE_INSUFFICIENT", f"{mod}:{t}", crit=c, reqs=rq, modules=[mod],
                         records=o["execution_ids"],
                         why=f"{t} coverage of {mod} is {o['numerator']}/{o['denominator']} "
                             f"({o['percentage']}%), policy asks for {minimum}%",
                         limits="uncovered points may be missing stimulus, configuration or unreachable logic"))
    return sorted(out.values(), key=lambda g: (-g["severity_rank"], not g["mandatory"], g["class"], g["subject"]))


def apply_waivers(gaps: List[Dict[str, Any]], in_force: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """``in_force``: gap id or objective id -> waiver ids.  Marks gaps waived; never deletes them."""
    for g in gaps:
        ws = sorted(set(in_force.get(g["gap_id"], []) + (in_force.get(g["objective"], []) if g["objective"] else [])))
        if ws:
            g["waived"], g["waivers"] = True, ws
    return gaps
