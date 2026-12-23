"""Campaign results, conflicts and assessments in the verification graph, and the queries over them.

``ingest_campaign`` first ingests every stage record through the existing
``ingest.records.ingest_record`` (the same path every other execution takes),
then adds the Day 14 nodes and edges (schema.py, "Day 14").  Every edge
carries provenance: ``record:<execution_id>@<digest>`` for what a record
says, ``derived:ava_graph.vcampaign.<rule>@<campaign>`` for what analysis
computed, ``annotation:vcampaign-spec@<spec sha256>`` for what the spec says.

Queries answer one question each and return the ids of the nodes behind the
answer, so any answer can be followed back to executions and files.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from .. import schema as S
from ..ingest import records as IR
from ..store import GraphStore


def _rprov(rec: Dict[str, Any]) -> str:
    return f"record:{rec['execution_id']}@{rec['record_digest']}"


def assessment_digest(a: Dict[str, Any]) -> str:
    return hashlib.sha256(M.canonical_json(a)).hexdigest()


def ingest_campaign(g: GraphStore, analysis: Dict[str, Any], records: Dict[str, Dict[str, Any]],
                    bases: Dict[str, Dict[str, Path]], repo_url: Optional[str] = None) -> Dict[str, Any]:
    cid = analysis["campaign_id"]
    spec = analysis["spec"]
    dprov = [f"derived:ava_graph.vcampaign.analyze@{cid}"]
    sprov = [f"annotation:vcampaign-spec@{analysis['spec_sha256']}"]
    ingested = {}
    for eid, rec in sorted(records.items()):
        ingested[eid] = IR.ingest_record(g, rec, bases.get(eid)).status
    camp, _ = g.upsert_node("Campaign", {"id": cid}, {"vstate": analysis["vstate"],
                                                     "design": spec["design"]["name"],
                                                     "spec_sha256": analysis["spec_sha256"]})
    for rec in records.values():
        x = g.find("Execution", id=rec["execution_id"])
        rv = [e["dst"] for e in g.out_edges(x, "EXECUTION_AT_REVISION")] if x else []
        for r in rv:
            g.upsert_edge("CAMPAIGN_TARGETS_REVISION", camp, r, strength=S.RECORDED, provenance=[_rprov(rec)])
        for up in (rec.get("lineage") or {}).get("upstream") or []:
            u = g.find("Execution", id=up["execution_id"])
            if x and u:
                g.upsert_edge("EXECUTION_DEPENDS_ON_EXECUTION", x, u, strength=S.RECORDED,
                              provenance=[_rprov(rec)], props={"stage": up["stage"]})
    objs = {}
    for o in spec["objectives"]:
        oid, _ = g.upsert_node("Objective", {"campaign": cid, "id": o["id"]},
                               {"claim": o.get("claim"), "needs": o.get("needs", "any_strength"),
                                "required": bool(o.get("required", True))})
        g.upsert_edge("CAMPAIGN_HAS_OBJECTIVE", camp, oid, strength=S.RECORDED, provenance=sprov)
        objs[o["id"]] = oid
    for ob in analysis["assessment"]["objectives"]:
        g.upsert_node("Objective", {"campaign": cid, "id": ob["id"]},
                      {"status": ob["status"], "best_strength": ob["best_strength"]})
    res_ids = {}
    design_mod = None
    srcs = spec["design"].get("sources") or []
    if srcs and repo_url:
        design_mod, _ = g.upsert_node("Module", {"repo": repo_url, "path": srcs[0], "name": spec["design"]["name"]})
    for r in analysis["results"]:
        rid, _ = g.upsert_node("Result", {"id": r["result_id"]}, {
            "campaign": cid, "stage": r["stage"], "kind": r["kind"], "check": r.get("check"), "item": r["item"],
            "classification": r["classification"], "strength": r.get("strength"), "reason": r.get("reason"),
            "tools": [f"{t['name']}={t['version']}" for t in r["tools"]], "design_digest": r.get("design_digest"),
            "raw": [f"{x['path']}@{x['sha256']}" for x in r.get("raw") or [] if x.get("sha256")],
            "signatures": r.get("failure_signatures") or []})
        res_ids[r["result_id"]] = rid
        rec = records.get(r.get("execution_id") or "")
        x = g.find("Execution", id=r["execution_id"]) if r.get("execution_id") else None
        if x and rec:
            g.upsert_edge("EXECUTION_HAS_RESULT", x, rid, strength=S.DERIVED, provenance=dprov + [_rprov(rec)])
        for o in r.get("objectives") or []:
            if o in objs:
                g.upsert_edge("RESULT_ADDRESSES_OBJECTIVE", rid, objs[o], strength=S.RECORDED, provenance=sprov)
        if design_mod and r["classification"] == "FAIL" and r["role"] != "build":
            g.upsert_edge("RESULT_AFFECTS_MODULE", rid, design_mod, strength=S.INFERRED,
                          provenance=[f"annotation:vcampaign-design-top@{analysis['spec_sha256']}"])
    for c in analysis["conflicts"]:
        cn, _ = g.upsert_node("Conflict", {"id": c["conflict_id"]}, {
            "type": c["type"], "check": c.get("check"), "explanation": c["explanation"],
            "resolved": bool(c.get("resolved")), "campaign": cid})
        g.upsert_edge("CONFLICT_IN_CAMPAIGN", cn, camp, strength=S.DERIVED, provenance=dprov)
        for side in ("pass", "fail", "results"):
            for rr in c.get(side) or []:
                if rr in res_ids:
                    g.upsert_edge("CONFLICT_INVOLVES_RESULT", cn, res_ids[rr], strength=S.DERIVED,
                                  provenance=dprov, props={"side": side})
        for p in c.get("pass") or []:
            for f in c.get("fail") or []:
                if p in res_ids and f in res_ids:
                    g.upsert_edge("RESULT_CONTRADICTS_RESULT", res_ids[p], res_ids[f], strength=S.DERIVED,
                                  provenance=dprov, props={"conflict": c["conflict_id"]})
    for c in analysis["correlations"]:
        ids = c.get("results") or [c.get("passing"), c.get("failing")]
        rs = [res_ids.get(x) or g.find("Result", id=x) for x in ids]  # a regression pair may span campaigns
        rs = [r for r in rs if r]
        strength = S.DERIVED if c["strength"] == "derived" else S.INFERRED
        for a, b in zip(rs, rs[1:]):
            g.upsert_edge("RESULT_CORRELATES_WITH_RESULT", a, b, strength=strength, provenance=dprov,
                          props={"type": c["type"], "correlation": c["correlation_id"],
                                 "confirmed": bool(c.get("confirmed"))})  # no score on an edge (schema rule)
    a = analysis["assessment"]
    dig = assessment_digest(a)
    an, _ = g.upsert_node("CampaignAssessment", {"campaign": cid, "digest": dig},
                          {"overall": a["overall"], "rule": a["rule"],
                           "design_correctness": a["claims"]["design_correctness"],
                           "consistency": a["dimensions"]["cross_tool_consistency"],
                           "provenance": a["dimensions"]["provenance_integrity"]})
    g.upsert_edge("CAMPAIGN_HAS_ASSESSMENT", camp, an, strength=S.DERIVED, provenance=dprov)
    counted = {x for o in a["objectives"] for x in o["pass_results"] + o["fail_results"]}
    for rr in counted:
        if rr in res_ids:
            g.upsert_edge("RESULT_SUPPORTS_ASSESSMENT", res_ids[rr], an, strength=S.DERIVED, provenance=dprov)
    return {"campaign": camp, "assessment": an, "records": ingested, "results": len(res_ids),
            "conflicts": len(analysis["conflicts"])}


# ── queries ──────────────────────────────────────────────────────────────────

def _p(g: GraphStore, n: str) -> Dict[str, Any]:
    return g.nodes[n]["props"]


def _results(g: GraphStore, cid: str) -> List[str]:
    return sorted(n for n in g.of_kind("Result") if _p(g, n).get("campaign") == cid)


def tools_for_revision(g: GraphStore, commit: str) -> Dict[str, Any]:
    """Q1 which tools reached a verdict on this revision (not only ran)."""
    out: Dict[str, List[str]] = {}
    for rv in g.of_kind("Revision"):
        if _p(g, rv).get("commit") != commit:
            continue
        for e in g.in_edges(rv, "EXECUTION_AT_REVISION"):
            x = e["src"]
            for r in g.out(x, "EXECUTION_HAS_RESULT"):
                if _p(g, r).get("classification") in ("PASS", "FAIL") and _p(g, r).get("kind") != "build":
                    for t in _p(g, r).get("tools") or []:
                        out.setdefault(t, []).append(r)
    return {"commit": commit, "tools": {k: sorted(set(v)) for k, v in sorted(out.items())}}


def objectives(g: GraphStore, cid: str) -> Dict[str, Any]:
    """Q2/Q3 objectives completed and still unverified, with the results behind each."""
    camp = g.find("Campaign", id=cid)
    if camp is None:
        return {"campaign": cid, "found": False}
    done, open_ = [], []
    for o in g.out(camp, "CAMPAIGN_HAS_OBJECTIVE"):
        p = _p(g, o)
        row = {"objective": p["id"], "status": p.get("status"), "results": sorted(g.inn(o, "RESULT_ADDRESSES_OBJECTIVE"))}
        (done if p.get("status") == "MET" else open_).append(row)
    return {"campaign": cid, "found": True, "met": sorted(done, key=lambda r: r["objective"]),
            "not_met": sorted(open_, key=lambda r: r["objective"])}


def recurring_failures(g: GraphStore, min_count: int = 2) -> List[Dict[str, Any]]:
    """Q4/Q5 modules and failure signatures that recur across independent results."""
    mods: Dict[str, List[str]] = {}
    sigs: Dict[str, List[str]] = {}
    for r in g.of_kind("Result"):
        p = _p(g, r)
        if p.get("classification") != "FAIL":
            continue
        for m in g.out(r, "RESULT_AFFECTS_MODULE"):
            mods.setdefault(m, []).append(r)
        for s in p.get("signatures") or []:
            sigs.setdefault(s, []).append(r)
    out = [{"module": _p(g, m).get("name"), "node": m, "results": sorted(rs), "strength": S.INFERRED}
           for m, rs in sorted(mods.items()) if len(rs) >= min_count]
    out += [{"signature": s, "results": sorted(rs), "stages": sorted({_p(g, r)["stage"] for r in rs}),
             "kinds": sorted({_p(g, r)["kind"] for r in rs})}
            for s, rs in sorted(sigs.items()) if len({_p(g, r)["stage"] for r in rs}) >= min_count]
    return out


def disagreements(g: GraphStore, cid: Optional[str] = None) -> List[Dict[str, Any]]:
    """Q6 results that disagree across tools, as conflict records with both sides."""
    out = []
    for c in sorted(g.of_kind("Conflict")):
        p = _p(g, c)
        if cid and p.get("campaign") != cid:
            continue
        sides: Dict[str, List[str]] = {}
        for e in g.out_edges(c, "CONFLICT_INVOLVES_RESULT"):
            sides.setdefault(e["props"].get("side"), []).append(e["dst"])
        out.append({"conflict": c, "type": p["type"], "check": p.get("check"), "resolved": p.get("resolved"),
                    "sides": {k: sorted(v) for k, v in sorted(sides.items())}})
    return out


def weak_evidence(g: GraphStore, cid: str) -> List[Dict[str, Any]]:
    """Q7 executions of the campaign whose evidence is not at least SUPPORTED, and results without a verdict."""
    camp = g.find("Campaign", id=cid)
    out = []
    if camp is None:
        return out
    for e in g.in_edges(camp, "EXECUTION_IN_CAMPAIGN"):
        x = e["src"]
        trust = _p(g, x).get("trust")
        bad = [r for r in g.out(x, "EXECUTION_HAS_RESULT") if _p(g, r).get("classification") not in ("PASS", "FAIL")]
        if trust not in ("SUPPORTED", "VERIFIED") or bad:
            out.append({"execution": x, "trust": trust, "results_without_verdict": sorted(bad)})
    return sorted(out, key=lambda r: r["execution"])


def regression_candidates(g: GraphStore) -> List[Dict[str, Any]]:
    """Q8 result pairs a regression rule linked, with what differs.  Inferred: where to look, not why."""
    out = []
    for e in g.edges.values():
        if e["kind"] == "RESULT_CORRELATES_WITH_RESULT" and e["props"].get("type") in ("REGRESSION_CANDIDATE", "FIX_CANDIDATE"):
            out.append({"type": e["props"]["type"], "from": e["src"], "to": e["dst"], "strength": e["strength"],
                        "correlation": e["props"].get("correlation")})
    return sorted(out, key=lambda r: (r["from"], r["to"]))


def assessment_support(g: GraphStore, cid: str) -> Dict[str, Any]:
    """Q9/Q10 the evidence behind the campaign assessment, traced to records and files."""
    camp = g.find("Campaign", id=cid)
    if camp is None:
        return {"campaign": cid, "found": False}
    ans = g.out(camp, "CAMPAIGN_HAS_ASSESSMENT")
    if not ans:
        return {"campaign": cid, "found": True, "assessment": None}
    an = max(ans, key=lambda n: g.nodes[n]["props"].get("digest"))
    chain, broken = [], []
    for r in sorted(g.inn(an, "RESULT_SUPPORTS_ASSESSMENT")):
        xs = g.inn(r, "EXECUTION_HAS_RESULT")
        if not xs:
            broken.append(r)
            continue
        x = xs[0]
        ev = sorted(e["dst"] for e in g.out_edges(x, "EXECUTION_PRODUCES_EVIDENCE"))
        rv = [e["dst"] for e in g.out_edges(x, "EXECUTION_AT_REVISION")]
        ups = g.out(x, "EXECUTION_DEPENDS_ON_EXECUTION")
        chain.append({"result": r, "classification": _p(g, r).get("classification"), "execution": x,
                      "record_digest": _p(g, x).get("record_digest"), "trust": _p(g, x).get("trust"),
                      "revision": [_p(g, v).get("commit") for v in rv], "evidence": ev, "depends_on": sorted(ups),
                      "raw": _p(g, r).get("raw")})
    return {"campaign": cid, "found": True, "assessment": an, "overall": _p(g, an).get("overall"),
            "results": chain, "traceable": not broken and all(c["evidence"] and c["revision"] for c in chain),
            "untraced": broken}


def dump(obj: Any) -> str:
    return json.dumps(obj, indent=1, sort_keys=True)
