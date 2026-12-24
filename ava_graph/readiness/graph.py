"""Readiness facts in the verification graph (the existing GraphStore; no second graph).

    export(g, assessment, requirements, catalog, repo_url, requirements_path)
"""
from __future__ import annotations

from typing import Any, Dict

from .. import schema as SC
from ..store import GraphStore


def export(g: GraphStore, a: Dict[str, Any], requirements: Dict[str, Any], repo_url: str,
           requirements_path: str) -> Dict[str, int]:
    rprov = [f"file:{requirements_path}"]
    dprov = [f"derived:ava_graph.readiness@{a['assessment_digest'][:16]}"]
    n = 0
    aid, _ = g.upsert_node("ReadinessAssessment", {"digest": a["assessment_digest"]},
                           {"state": a["readiness"]["state"], "policy": a["inputs"]["policy"]["id"],
                            "policy_version": a["inputs"]["policy"]["version"], "as_of": a["inputs"]["as_of"],
                            "dirty_design_files": a["inputs"]["target"]["dirty_design_files"]})
    if a["inputs"]["target"]["commit"]:
        c, _ = g.upsert_node("Commit", {"sha": a["inputs"]["target"]["commit"]})
        g.upsert_edge("ASSESSMENT_OF_COMMIT", aid, c, strength=SC.DERIVED, provenance=dprov)
        n += 1
    objs = {}
    for oid in a["objectives"]:
        objs[oid], _ = g.upsert_node("VerificationObjective", {"id": oid})
    reqs = {}
    for r in requirements["requirements"]:
        reqs[r["id"]], _ = g.upsert_node("Requirement", {"id": r["id"]},
                                         {"title": r.get("title"), "criticality": r.get("criticality", "normal"),
                                          "mandatory": bool(r.get("mandatory"))})
        if r.get("spec_section"):
            s, _ = g.upsert_node("SpecSection", {"id": r["spec_section"]})
            g.upsert_edge("REQUIREMENT_CITES_SECTION", reqs[r["id"]], s, strength=SC.RECORDED, provenance=rprov)
            n += 1
        for o in r.get("objectives") or []:
            if o in objs:
                g.upsert_edge("REQUIREMENT_DEFINES_OBJECTIVE", reqs[r["id"]], objs[o], strength=SC.RECORDED,
                              provenance=rprov)
                g.upsert_edge("OBJECTIVE_ADDRESSES_REQUIREMENT", objs[o], reqs[r["id"]], strength=SC.RECORDED,
                              provenance=rprov)
                n += 2
        st = a["requirements"][r["id"]]
        g.upsert_edge("ASSESSMENT_EVALUATES_REQUIREMENT", aid, reqs[r["id"]], strength=SC.DERIVED, provenance=dprov,
                      props={"state": st["state"], "mapping": st["mapping"]})
        n += 1
    for pid, p in a["properties"].items():
        pn, _ = g.upsert_node("Property", {"id": pid}, {"kind": p["kind"], "harness": p["harness"],
                                                         "line": p["line"], "result": p["result"]})
        for o in p.get("objectives") or []:
            if o in objs:
                g.upsert_edge("PROPERTY_VERIFIES_OBJECTIVE", pn, objs[o], strength=SC.DERIVED, provenance=dprov)
                n += 1
        if p.get("result_id"):
            eid = p["result_id"].split("#", 1)[0]
            e = g.find("Execution", id=eid)
            if e:
                g.upsert_edge("EXECUTION_EVALUATES_PROPERTY", e, pn, strength=SC.DERIVED, provenance=dprov,
                              props={"result": p["result"]})
                n += 1
    for o in a["coverage"]["observations"]:
        cn, _ = g.upsert_node("CoverageObservation", {"id": o["observation_id"]},
                              {k: o[k] for k in ("module", "coverage_type", "numerator", "denominator", "unit",
                                                 "integrity", "fresh", "tool_version")})
        for eid in o["execution_ids"]:
            e = g.find("Execution", id=eid)
            if e:
                g.upsert_edge("EXECUTION_PRODUCES_COVERAGE", e, cn, strength=SC.DERIVED, provenance=dprov)
                n += 1
        for ob in o["objectives"]:
            if ob in objs:
                g.upsert_edge("COVERAGE_SUPPORTS_OBJECTIVE", cn, objs[ob], strength=SC.INFERRED, provenance=dprov,
                              props={"rule": "module-level"})
                n += 1
    for t in a["tests"].values():
        if t["state"] not in ("PASS", "FAIL"):
            continue
        for eid in t["executions"]:
            e = g.find("Execution", id=eid)
            if e:
                g.upsert_edge("EVIDENCE_SUPPORTS_VERIFICATION_CLAIM", e, aid, strength=SC.DERIVED, provenance=dprov)
                n += 1
    for oid, ob in a["objectives"].items():
        for tid in ob.get("failing") or []:
            for sv in a["tests"][tid]["stages"].values():
                for rid in sv["failing"]:
                    rn = g.find("Result", id=rid)
                    if rn:
                        g.upsert_edge("FAILURE_AFFECTS_OBJECTIVE", rn, objs[oid], strength=SC.DERIVED,
                                      provenance=dprov)
                        n += 1
    gaps = {}
    for gp in a["gaps"]:
        gaps[gp["gap_id"]], _ = g.upsert_node("VerificationGap", {"id": gp["gap_id"]},
                                              {"class": gp["class"], "severity": gp["severity"],
                                               "waived": gp["waived"], "subject": gp["subject"]})
        g.upsert_edge("ASSESSMENT_FINDS_GAP", aid, gaps[gp["gap_id"]], strength=SC.DERIVED, provenance=dprov)
        n += 1
        if gp["objective"] in objs:
            g.upsert_edge("GAP_CONCERNS_OBJECTIVE", gaps[gp["gap_id"]], objs[gp["objective"]], strength=SC.DERIVED,
                          provenance=dprov)
            n += 1
        for r in gp["requirements"]:
            if r in reqs:
                g.upsert_edge("GAP_CONCERNS_REQUIREMENT", gaps[gp["gap_id"]], reqs[r], strength=SC.DERIVED,
                              provenance=dprov)
                n += 1
    for wid, w in a["waivers"].items():
        wn, _ = g.upsert_node("Waiver", {"id": wid}, {"state": w["state"], "in_force": w["in_force"],
                                                     "requested_by": w["requested_by"],
                                                     "approved_by": w["approved_by"], "review_by": w["review_by"]})
        wprov = [f"derived:ava_graph.readiness.waivers@{(w['history'] or ['none'])[-1][:16]}"]
        for o in w["scope"].get("objectives") or []:
            if o in objs:
                g.upsert_edge("WAIVER_EXEMPTS_OBJECTIVE", wn, objs[o], strength=SC.RECORDED, provenance=wprov,
                              props={"in_force": w["in_force"]})
                n += 1
        for gp in a["gaps"]:
            if gp["gap_id"] in (w["scope"].get("gaps") or []) or gp["objective"] in (w["scope"].get("objectives") or []):
                g.upsert_edge("WAIVER_COVERS_GAP", wn, gaps[gp["gap_id"]], strength=SC.RECORDED, provenance=wprov,
                              props={"in_force": w["in_force"]})
                n += 1
    for gr in a["gates"]:
        gn, _ = g.upsert_node("GateResult", {"assessment": a["assessment_digest"], "gate": gr["gate_id"]},
                              {"kind": gr["kind"], "outcome": gr["outcome"], "policy_version": gr["policy_version"]})
        g.upsert_edge("ASSESSMENT_HAS_GATE", aid, gn, strength=SC.DERIVED, provenance=dprov)
        n += 1
    return {"edges": n, "requirements": len(reqs), "gaps": len(gaps)}
