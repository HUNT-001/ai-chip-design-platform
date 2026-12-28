"""Versioned verification policy, the gate engine and the readiness state machine.

A policy (``ava-verification-policy/1.0``) has an id, a version, the tests that are
mandatory whatever any optimizer says, and a list of gates.  Thresholds live in the
policy file, not in code: no gate has a built-in coverage number.

Gate outcomes: PASS, FAIL, BLOCKED, INCOMPLETE, WAIVED, NOT_APPLICABLE, UNKNOWN.  Every
gate result carries the policy version, the conditions it checked, what it measured, the
evidence it rests on, its violations, the waivers it used and its rationale.

Readiness (``READINESS``), decided from the gate outcomes only, in this order:

    NOT_ASSESSED                  no usable execution evidence at all
    NOT_READY                     at least one gate FAILs
    BLOCKED                       no FAIL, at least one gate is BLOCKED
    INCOMPLETE                    no FAIL or BLOCKED, at least one INCOMPLETE or UNKNOWN
    CONDITIONALLY_READY           every gate PASS, NOT_APPLICABLE or WAIVED, at least one WAIVED
    READY_FOR_ENGINEERING_REVIEW  every gate PASS or NOT_APPLICABLE

READY_FOR_ENGINEERING_REVIEW means: under this policy version, the recorded evidence for
this revision satisfies every configured gate, so the design can be put in front of an
engineer for review.  It is not tapeout approval, signoff, or a proof of correctness.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional

SCHEMA = "ava-verification-policy/1.0"
# The policy a run uses when none is named (#281). 1.1.0 leaves readiness INCOMPLETE while any requirement is
# unmapped; 1.0.0 (phase18/policy.json) is unchanged and still loads when named.
DEFAULT_POLICY = "phase18/policy-1.1.0.json"
OUTCOMES = ("PASS", "FAIL", "BLOCKED", "INCOMPLETE", "WAIVED", "NOT_APPLICABLE", "UNKNOWN")
READINESS = ("NOT_ASSESSED", "BLOCKED", "INCOMPLETE", "NOT_READY", "CONDITIONALLY_READY",
             "READY_FOR_ENGINEERING_REVIEW")
KINDS = ("traceability", "requirement_verification", "mandatory_tests", "regression", "evidence_completeness",
         "evidence_integrity", "evidence_freshness", "code_coverage", "functional_coverage", "assertions",
         "formal", "critical_defects", "gap_closure", "mutation", "reproducibility", "human_review")
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
# What an open traceability gap makes the gate.  Never PASS: an unmapped requirement has no evidence.
UNMAPPED_OUTCOMES = ("FAIL", "INCOMPLETE")
NOT_CLAIMED = ("tapeout or silicon signoff readiness", "timing closure", "DRC/LVS or physical verification",
               "complete formal verification", "design correctness")


class PolicyError(ValueError):
    pass


def validate(pol: Any, catalog: Dict[str, Any]) -> List[str]:
    errs: List[str] = []
    if not isinstance(pol, dict) or pol.get("schema") != SCHEMA:
        return [f"schema must be {SCHEMA}"]
    if not VERSION.match(str(pol.get("version", ""))):
        errs.append("version must be MAJOR.MINOR.PATCH")
    tids = {t["id"] for t in catalog.get("tests") or []}
    for t in pol.get("mandatory_tests") or []:
        if t not in tids:
            errs.append(f"mandatory test {t} is not in the catalog")
    gids = []
    for g in pol.get("gates") or []:
        if g.get("kind") not in KINDS:
            errs.append(f"gate {g.get('id')}: kind must be one of {KINDS}")
        gids.append(g.get("id"))
        if (g.get("params") or {}).get("unmapped_outcome", "FAIL") not in UNMAPPED_OUTCOMES:
            errs.append(f"gate {g.get('id')}: unmapped_outcome must be one of {UNMAPPED_OUTCOMES}")
        for mod, req in ((g.get("params") or {}).get("minimum") or {}).items():
            for t, v in req.items():
                if not isinstance(v, (int, float)) or not 0 <= v <= 100:
                    errs.append(f"gate {g.get('id')}: {mod}.{t} minimum must be a percentage")
    if len(gids) != len(set(gids)) or not gids:
        errs.append("gate ids must be unique and there must be at least one gate")
    return errs


def digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def mandatory_tests(pol: Dict[str, Any], catalog: Dict[str, Any]) -> List[str]:
    """Policy mandatory tests plus the catalog policy's always-run and release-gate tests."""
    cp = catalog.get("policy") or {}
    return sorted(set(pol.get("mandatory_tests") or []) | set(cp.get("always_run") or [])
                  | (set(cp.get("release_gate") or []) if pol.get("include_release_gate", True) else set()))


def coverage_required(pol: Dict[str, Any], kind: str) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for g in pol.get("gates") or []:
        if g["kind"] == kind:
            for m, req in ((g.get("params") or {}).get("minimum") or {}).items():
                out.setdefault(m, {}).update(req)
    return out


def _g(gate: Dict[str, Any], pol: Dict[str, Any], outcome: str, *, required: Any, measured: Any,
       evidence: Optional[List[str]] = None, violations: Optional[List[Any]] = None,
       waivers: Optional[List[str]] = None, why: str = "") -> Dict[str, Any]:
    return {"gate_id": gate["id"], "kind": gate["kind"], "policy_id": pol.get("id"),
            "policy_version": pol.get("version"), "outcome": outcome, "required": required, "measured": measured,
            "evidence": sorted(set(evidence or [])), "violations": violations or [], "waivers": sorted(set(waivers or [])),
            "rationale": why}


def _gap_gate(gate, pol, gaps: List[Dict[str, Any]], classes: List[str], required: Any, measured: Any,
              evidence: List[str], fail_outcome: str, why_ok: str, why_bad: str) -> Dict[str, Any]:
    hit = [g for g in gaps if g["class"] in classes]
    open_ = [g for g in hit if not g["waived"]]
    if open_:
        return _g(gate, pol, fail_outcome, required=required, measured=measured, evidence=evidence,
                  violations=[{"gap_id": g["gap_id"], "class": g["class"], "subject": g["subject"], "why": g["why"]}
                              for g in open_], why=why_bad)
    if hit:
        return _g(gate, pol, "WAIVED", required=required, measured=measured, evidence=evidence,
                  violations=[{"gap_id": g["gap_id"], "class": g["class"], "subject": g["subject"], "waived": True}
                              for g in hit], waivers=[w for g in hit for w in g["waivers"]],
                  why="every violation is covered by a waiver in force; the gaps stay open and are listed")
    return _g(gate, pol, "PASS", required=required, measured=measured, evidence=evidence, why=why_ok)


def evaluate(pol: Dict[str, Any], ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every gate of the policy against one assessment context (see assess.build_context)."""
    reqs, tests, gaps = ctx["requirements"], ctx["tests"], ctx["gaps"]
    mand = ctx["mandatory_tests"]
    ex_all = sorted({e for t in tests.values() for e in t["executions"]})
    out = []
    for gate in pol.get("gates") or []:
        k, p = gate["kind"], gate.get("params") or {}
        if p.get("enabled") is False:
            out.append(_g(gate, pol, "NOT_APPLICABLE", required="disabled by policy", measured=None,
                          why="this gate is switched off in this policy version"))
            continue
        if k == "traceability":
            scope = p.get("scope", "mandatory")
            bad = [r for r, v in reqs.items() if (scope == "all" or v["mandatory"]) and v["mapping"] != "MAPPED"]
            out.append(_gap_gate(gate, pol, [g for g in gaps if any(r in bad for r in g["requirements"]) or
                                             g["subject"] in bad], ["REQUIREMENT_UNMAPPED", "OBJECTIVE_UNTESTED"],
                                 f"{scope} requirements MAPPED", {r: reqs[r]["mapping"] for r in sorted(reqs)}, [],
                                 p.get("unmapped_outcome", "FAIL"),
                                 "every requirement in scope maps to objectives that have tests",
                                 f"requirements not fully mapped: {bad}"))
        elif k == "requirement_verification":
            scope = p.get("scope", "mandatory")
            inscope = {r: v for r, v in reqs.items() if scope == "all" or v["mandatory"]}
            sts = {r: v["state"] for r, v in inscope.items()}
            vals = set(sts.values())
            ev = sorted({e for r in inscope.values() for o in r["tests"].values() for t in o
                         for e in tests[t]["executions"]})
            if vals <= {"VERIFIED_WITH_EVIDENCE"}:
                oc, why = "PASS", "every requirement in scope is verified with fresh, valid evidence"
            elif "FAILED" in vals:
                oc, why = "FAIL", "a requirement in scope failed"
            elif vals <= {"VERIFIED_WITH_EVIDENCE", "WAIVED"}:
                oc, why = "WAIVED", "the rest is waived; waived requirements are not verified"
            elif "BLOCKED" in vals:
                oc, why = "BLOCKED", "verification of a requirement in scope is blocked"
            elif vals & {"UNKNOWN"} and not vals - {"UNKNOWN", "UNMAPPED"}:
                oc, why = "UNKNOWN", "no evidence for the requirements in scope"
            else:
                oc, why = "INCOMPLETE", "requirements in scope are not all verified"
            out.append(_g(gate, pol, oc, required=f"{scope} requirements VERIFIED_WITH_EVIDENCE", measured=sts,
                          evidence=ev, violations=[{"requirement": r, "state": s} for r, s in sorted(sts.items())
                                                   if s != "VERIFIED_WITH_EVIDENCE"],
                          waivers=[w for r in inscope.values() for ws in r["waived_objectives"].values() for w in ws],
                          why=why))
        elif k == "mandatory_tests":
            st = {t: tests[t]["state"] for t in mand}
            waived_tests = {t for t in mand if st[t] != "PASS" and
                            [g for g in gaps if t in g["tests"]] and all(g["waived"] for g in gaps if t in g["tests"])}
            vals = {v for t, v in st.items() if t not in waived_tests}
            oc = "PASS" if vals <= {"PASS"} else "FAIL" if "FAIL" in vals else "BLOCKED" if "BLOCKED" in vals \
                else "INCOMPLETE"
            if oc == "PASS" and waived_tests:
                oc = "WAIVED"
            out.append(_g(gate, pol, oc, required="every mandatory test has a fresh, valid PASS", measured=st,
                          evidence=[e for t in mand for e in tests[t]["executions"]],
                          violations=[{"test": t, "state": s2, "waived": t in waived_tests}
                                      for t, s2 in st.items() if s2 != "PASS"],
                          waivers=[w for g in gaps if set(g["tests"]) & waived_tests for w in g["waivers"]],
                          why="mandatory tests are protected from optimisation: each must be run on the target"
                          + ("; failures covered by waivers stay listed" if waived_tests else "")))
        elif k == "regression":
            fails = sorted(t for t, v in tests.items() if v["state"] == "FAIL")
            out.append(_gap_gate(gate, pol, gaps, ["TEST_FAILED", "CONTRADICTORY_RESULTS"], "no fresh FAIL verdict",
                                 {"failing_tests": fails}, ex_all, "FAIL", "no test fails on the target",
                                 f"failing on the target: {fails}"))
        elif k == "evidence_completeness":
            out.append(_gap_gate(gate, pol, gaps, ["EVIDENCE_INCOMPLETE"], "every verdict's VOE evidence complete",
                                 None, ex_all, "INCOMPLETE", "every verdict used has complete VOE evidence",
                                 "some verdicts lack complete evidence"))
        elif k == "evidence_integrity":
            probs = ctx.get("evidence_problems") or []
            g = _gap_gate(gate, pol, gaps, ["EVIDENCE_INVALID"], "no invalid evidence; every record matches its "
                          "digest; every cited artifact present and hash-equal", {"problems": probs}, ex_all,
                          "FAIL", "records and artifacts check out", "invalid evidence")
            if probs and g["outcome"] in ("PASS", "WAIVED"):
                g.update(outcome="FAIL", violations=g["violations"] + probs,
                         rationale="records or artifacts the assessment cites are missing or changed")
            out.append(g)
        elif k == "evidence_freshness":
            stale = sorted(t for t in mand if tests[t]["state"] == "STALE")
            out.append(_g(gate, pol, "INCOMPLETE" if stale else "PASS", required="mandatory evidence is fresh",
                          measured={"stale_mandatory_tests": stale, "freshness": ctx.get("freshness_summary")},
                          violations=stale, why="stale evidence is not reused" if stale else
                          "no mandatory test rests only on stale evidence"))
        elif k in ("code_coverage", "functional_coverage"):
            req = coverage_required({"gates": [gate]}, k)
            mods = [f"{m}:{t}" for m, r in req.items() for t in r]
            sub = [g for g in gaps if g["class"] in ("COVERAGE_UNMEASURED", "COVERAGE_INSUFFICIENT")
                   and g["subject"] in mods]
            meas = {f"{o['module']}:{o['coverage_type']}": f"{o['numerator']}/{o['denominator']}"
                    for o in ctx["coverage"].get("observations") or [] if f"{o['module']}:{o['coverage_type']}" in mods
                    and o["integrity"] == "VALID" and o.get("fresh", True)}
            insufficient = [g for g in sub if g["class"] == "COVERAGE_INSUFFICIENT" and not g["waived"]]
            unmeasured = [g for g in sub if g["class"] == "COVERAGE_UNMEASURED" and not g["waived"]]
            if not req:
                g = _g(gate, pol, "NOT_APPLICABLE", required="no minimum configured", measured=meas,
                       why="this policy sets no minimum for this coverage kind")
            elif insufficient:
                g = _g(gate, pol, "FAIL", required=req, measured=meas,
                       violations=[x["why"] for x in insufficient], why="measured coverage is below the policy minimum")
            elif unmeasured:
                g = _g(gate, pol, "INCOMPLETE", required=req, measured=meas,
                       violations=[x["why"] for x in unmeasured], why="required coverage was not measured (unknown)")
            elif sub:
                g = _g(gate, pol, "WAIVED", required=req, measured=meas, waivers=[w for x in sub for w in x["waivers"]],
                       violations=[x["why"] for x in sub], why="shortfalls are waived, not closed")
            else:
                g = _g(gate, pol, "PASS", required=req, measured=meas, why="every required metric meets its minimum")
            g["evidence"] = sorted({e for o in ctx["coverage"].get("observations") or []
                                    if f"{o['module']}:{o['coverage_type']}" in mods for e in o["execution_ids"]})
            out.append(g)
        elif k == "assertions":
            props = ctx["properties"]
            act = {p: v for p, v in props.items() if v["kind"] == "assert"}
            out.append(_gap_gate(gate, pol, gaps, ["ASSERTION_NOT_EVALUATED"], "every assertion evaluated",
                                 {p: v["result"] for p, v in sorted(act.items())}, [], "INCOMPLETE",
                                 "every assertion of every formal harness was evaluated",
                                 "assertions not evaluated or disabled"))
        elif k == "formal":
            default = p.get("required_result", "PROVEN")
            per = p.get("required") or {}
            bounds = p.get("min_bound") or {}
            props = {pid: v for pid, v in ctx["properties"].items() if v["kind"] == "assert"
                     and (not p.get("tests") or v["test"] in p["tests"])}
            res, bad, short, need_of = {}, {}, {}, {}
            for pid, v in props.items():
                need = per.get(v["test"], default)
                need_of[pid] = need
                r = v["result"]
                res[pid] = r if r != "BOUNDED_PROVEN" else f"BOUNDED_PROVEN@{v.get('bound')}"
                if r in ("DISPROVEN", "BOUNDED_COUNTEREXAMPLE"):
                    bad[pid] = r
                elif r == "PROVEN":
                    continue
                elif need == "BOUNDED_PROVEN" and r == "BOUNDED_PROVEN" and \
                        int(v.get("bound") or 0) >= int(bounds.get(v["test"], 0)):
                    continue
                else:
                    short[pid] = r
            oc = "FAIL" if bad else ("INCOMPLETE" if short else "PASS")
            if not props:
                oc = "UNKNOWN"
            out.append(_g(gate, pol, oc, required={"default": default, "per_test": per, "min_bound": bounds},
                          measured=res,
                          violations=[{"property": k2, "result": v2, "required": need_of[k2]}
                                      for k2, v2 in sorted({**bad, **short}.items())],
                          why="a counterexample was found" if bad else (
                              "some properties do not reach the result the policy requires (bounded results are "
                              "not counted as proofs)" if short else
                              "every property meets the result this policy requires; bounded results stay labelled "
                              "bounded")))
        elif k == "critical_defects":
            levels = p.get("criticality", ["critical", "high"])
            failing = [r for r, v in reqs.items() if v["state"] == "FAILED" and v["criticality"] in levels]
            out.append(_gap_gate(gate, pol, [g for g in gaps if g["severity"] in levels],
                                 ["TEST_FAILED", "CONTRADICTORY_RESULTS"], f"no open failure at {levels}",
                                 {"failed_requirements": failing}, ex_all, "FAIL",
                                 "no open failure on a critical or high requirement", "open failures"))
        elif k == "gap_closure":
            levels = p.get("severity", ["critical", "high"])
            scope = [g for g in gaps if g["severity"] in levels and (g["mandatory"] or p.get("scope") == "all")]
            out.append(_gap_gate(gate, pol, scope, list({g["class"] for g in scope}), f"no open gap at {levels}",
                                 {"open": sum(1 for g in scope if not g["waived"]),
                                  "waived": sum(1 for g in scope if g["waived"])}, [], "INCOMPLETE",
                                 "no open gap in scope", "open verification gaps"))
        elif k == "mutation":
            m = ctx.get("mutation")
            tgt = ctx.get("design_sources") or {}
            stale = sorted(f for f, h in ((m or {}).get("design_sources") or {}).items() if tgt.get(f) != h)
            if m is None:
                out.append(_g(gate, pol, "INCOMPLETE", required=p, measured=None, why="no mutation run was supplied"))
            elif not m.get("design_sources") or stale:
                out.append(_g(gate, pol, "INCOMPLETE", required=p, measured={"score": m.get("score")},
                              violations=stale or ["the mutation run records no design file hashes"],
                              why="the mutation run is not of this revision's design files"))
            else:
                score, valid = m.get("score"), m.get("valid")
                oc = "INCOMPLETE" if score is None else ("PASS" if score >= p.get("min_score", 0) else "FAIL")
                out.append(_g(gate, pol, oc, required={"min_score": p.get("min_score", 0)},
                              measured={"score": score, "valid": valid, "killed": m.get("killed"),
                                        "survived": m.get("survived")}, evidence=m.get("campaigns") or [],
                              violations=m.get("survivors") or [], why="score over valid mutants only"))
        elif k == "reproducibility":
            need = p.get("required", False)
            if not need:
                out.append(_g(gate, pol, "NOT_APPLICABLE", required="not required by this policy", measured=None,
                              why="reproduction is not part of this policy version"))
            else:
                st = {e: (ctx["executions"].get(e) or {}).get("voe", {}).get("reproducibility")
                      for t in mand for e in tests[t]["executions"]}
                bad = {e: s for e, s in st.items() if s != "SUCCEEDED"}
                out.append(_g(gate, pol, "INCOMPLETE" if bad else "PASS", required="SUCCEEDED reproduction",
                              measured=st, violations=sorted(bad), why="mandatory executions reproduced"
                              if not bad else "not every mandatory execution has a successful reproduction"))
        elif k == "human_review":
            need = p.get("required", False)
            apps = ctx.get("approvals") or []
            if not need and not apps:
                out.append(_g(gate, pol, "NOT_APPLICABLE", required="not required", measured=None,
                              why="engineering review comes after this assessment"))
            else:
                ok = [a for a in apps if a.get("inputs_digest") == ctx.get("inputs_digest")]
                out.append(_g(gate, pol, "PASS" if ok else "INCOMPLETE", required="an approval of these exact inputs",
                              measured=[a.get("engineer") for a in ok], why="recorded approval of this assessment"
                              if ok else "no approval recorded for these inputs"))
    return out


def readiness(gates: List[Dict[str, Any]], has_evidence: bool) -> Dict[str, Any]:
    oc = [g["outcome"] for g in gates]
    if not has_evidence:
        st, why = "NOT_ASSESSED", "no usable execution evidence"
    elif "FAIL" in oc:
        st, why = "NOT_READY", "a gate fails"
    elif "BLOCKED" in oc:
        st, why = "BLOCKED", "a gate is blocked"
    elif "INCOMPLETE" in oc or "UNKNOWN" in oc:
        st, why = "INCOMPLETE", "a gate is incomplete or unknown"
    elif "WAIVED" in oc:
        st, why = "CONDITIONALLY_READY", "every gate passes or is waived; waived gates are listed"
    else:
        st, why = "READY_FOR_ENGINEERING_REVIEW", "every configured gate passes"
    return {"state": st, "rationale": why, "gates": {g["gate_id"]: g["outcome"] for g in gates},
            "means": "evidence satisfies the configured gates for this revision; ready for an engineer to review"
            if st == "READY_FOR_ENGINEERING_REVIEW" else None, "not_claimed": list(NOT_CLAIMED)}
