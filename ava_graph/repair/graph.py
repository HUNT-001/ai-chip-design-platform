"""A Day 16 case in the verification graph, and the queries an engineer asks of it.

    export_case(g, case_dir, repo_url)        triaged failures, groups, hypotheses, evidence, regions,
                                              experiments, candidates, validations, assessments, approvals
    q = queries(g)                            the ten questions of DAY_16_REPAIR_GRAPH_INTEGRATION.md

Executions, campaigns, tests, modules and files are the same nodes Day 14 and
Day 15 write (same natural keys), so a case joins the existing graph instead of
starting a second store.  Every edge's provenance names the case file and its
sha256, or the record it was read from.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from .. import schema as SC
from ..intel import patch as P
from ..store import GraphStore
from . import repair as RP


def _ld(p: Path) -> Any:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _prov(case: Path, name: str) -> List[str]:
    f = Path(case) / name
    return [f"report:{Path(case).name}/{name}@{M.sha256_file(f)[:16]}"] if f.is_file() else \
        [f"derived:{Path(case).name}/{name}"]


def _mod(g: GraphStore, repo: str, path: Optional[str], name: str) -> str:
    nid, _ = g.upsert_node("Module", {"repo": repo, "path": path or "?", "name": name})
    return nid


def _ev(g: GraphStore, e: Dict[str, Any]) -> str:
    key = hashlib.sha256(json.dumps({k: e.get(k) for k in ("kind", "detail", "provenance")},
                                    sort_keys=True).encode()).hexdigest()[:20]
    nid, _ = g.upsert_node("EvidenceItem", {"id": key}, {"kind": e["kind"], "detail": e["detail"],
                                                         "source": e.get("provenance")})
    return nid


def export_case(g: GraphStore, case: Path, repo_url: str) -> Dict[str, int]:
    case = Path(case)
    man, tri, cor, rs = (_ld(case / n) for n in ("case.json", "triage.json", "correlation.json", "rootcause.json"))
    n = 0
    tp, cp, rp = _prov(case, "triage.json"), _prov(case, "correlation.json"), _prov(case, "rootcause.json")
    fnode = {}
    for f in tri["failures"]:
        nid, _ = g.upsert_node("TriagedFailure", {"id": f["failure_id"]},
                               {"category": f["category"], "subcategory": f["subcategory"], "stage": f["stage"],
                                "test": f["test"], "uncertainty": f["uncertainty"]["level"],
                                "revision": (f.get("revision") or {}).get("commit"),
                                "regression": (cor["regression"].get(f["failure_id"]) or {}).get("status")})
        fnode[f["failure_id"]] = nid
        if f.get("execution_id"):
            x, _ = g.upsert_node("Execution", {"id": f["execution_id"]})
            g.upsert_edge("FAILURE_OBSERVED_IN_EXECUTION", nid, x, strength=SC.RECORDED,
                          provenance=[e["provenance"] for e in f["evidence"][:1] if
                                      e["provenance"].startswith("record:")] or tp)
            n += 1
    for r in cor["relations"]:
        if r["relation"] in ("EXACT_DUPLICATE", "STRONGLY_CORRELATED", "POTENTIALLY_RELATED"):
            g.upsert_edge("FAILURE_GROUPED_WITH_FAILURE", fnode[r["a"]], fnode[r["b"]],
                          strength=SC.DERIVED if r["strength"] == "derived" else SC.INFERRED, provenance=cp,
                          props={"relation": r["relation"], "rule": r["rule"]})
            n += 1
    hnode = {}
    for rep in rs["groups"]:
        for h in rep["hypotheses"]:
            hid, _ = g.upsert_node("RootCauseHypothesis", {"id": h["hypothesis_id"]},
                                   {"kind": h["kind"], "key": h["key"], "tier": h["tier"],
                                    "score": h["score"]["points"], "group": rep["group_id"],
                                    "status_of_group": rep["status"], "top": h["hypothesis_id"] == rep.get("top")})
            hnode[h["hypothesis_id"]] = hid
            for fid in rep["members"]:
                g.upsert_edge("FAILURE_HAS_HYPOTHESIS", fnode[fid], hid, strength=SC.DERIVED, provenance=rp)
                n += 1
            for e in h["supporting"]:
                g.upsert_edge("HYPOTHESIS_SUPPORTED_BY_EVIDENCE", hid, _ev(g, e), strength=SC.DERIVED,
                              provenance=rp, props={"weight": e["weight"]})
                n += 1
            for e in h["contradicting"]:
                g.upsert_edge("HYPOTHESIS_CONTRADICTED_BY_EVIDENCE", hid, _ev(g, e), strength=SC.DERIVED,
                              provenance=rp, props={"weight": e["weight"]})
                n += 1
            if h.get("module"):
                g.upsert_edge("HYPOTHESIS_REFERENCES_MODULE", hid, _mod(g, repo_url, h.get("path"), h["module"]),
                              strength=SC.DERIVED, provenance=rp)
                n += 1
            if h.get("region"):
                reg = h["region"]
                rn, _ = g.upsert_node("SourceRegion", {"repo": repo_url, "path": h["path"],
                                                       "file_sha256": reg["file_sha256"],
                                                       "first_line": reg["first_line"], "last_line": reg["last_line"]},
                                      {"text": reg["text"][:400], "revision": h.get("revision")})
                sf, _ = g.upsert_node("SourceFile", {"repo": repo_url, "path": h["path"]})
                g.upsert_edge("REGION_IN_FILE", rn, sf, strength=SC.RECORDED,
                              provenance=[f"file:{h['path']}@{reg['file_sha256']}"])
                g.upsert_edge("HYPOTHESIS_REFERENCES_SOURCE_REGION", hid, rn, strength=SC.DERIVED, provenance=rp)
                n += 2
    xdir = case / "experiments"
    for x in sorted(xdir.glob("X-*.json")) if xdir.is_dir() else []:
        e = _ld(x)
        xn, _ = g.upsert_node("DiagnosticExperiment", {"id": e["experiment_id"]},
                              {"type": e["type"], "summary": e.get("summary"), "executed": e.get("executed")})
        xp = [f"report:{case.name}/experiments/{x.name}@{M.sha256_file(x)[:16]}"]
        for hid in e.get("tests_hypotheses") or []:
            if hid in hnode:
                g.upsert_edge("DIAGNOSTIC_EXPERIMENT_TESTS_HYPOTHESIS", xn, hnode[hid], strength=SC.DERIVED,
                              provenance=xp, props={"verdict": (e.get("verdicts") or {}).get(hid)})
                n += 1
        if e.get("campaign_id"):
            c, _ = g.upsert_node("Campaign", {"id": e["campaign_id"]})
            g.upsert_edge("EXPERIMENT_RAN_CAMPAIGN", xn, c, strength=SC.RECORDED, provenance=xp)
            n += 1
    cdir = case / "candidates"
    for d in sorted(cdir.glob("RP-*")) if cdir.is_dir() else []:
        try:
            rec = RP.load(d)
        except RP.RepairError:
            continue
        pp = [f"report:{case.name}/candidates/{d.name}/candidate.json@{M.sha256_file(d / 'candidate.json')[:16]}"]
        pn, _ = g.upsert_node("CandidatePatch", {"id": rec["candidate_id"]},
                              {"state": rec["state"], "strategy": rec["strategy"], "engine": rec["engine"],
                               "diff_sha256": rec["diff_sha256"], "revision": rec["revision"]})
        if rec.get("hypothesis_id") in hnode:
            g.upsert_edge("REPAIR_ADDRESSES_HYPOTHESIS", pn, hnode[rec["hypothesis_id"]], strength=SC.DERIVED,
                          provenance=pp)
            n += 1
        req = _ld(d / "request.json")
        mod = (req.get("top_hypothesis") or {}).get("module")
        for f in rec["changed_files"]:
            sf, _ = g.upsert_node("SourceFile", {"repo": repo_url, "path": f})
            g.upsert_edge("PATCH_MODIFIES_FILE", pn, sf, strength=SC.RECORDED, provenance=pp)
            n += 1
            if mod:
                g.upsert_edge("PATCH_MODIFIES_MODULE", pn, _mod(g, repo_url, f, mod), strength=SC.DERIVED,
                              provenance=pp)
                n += 1
        if (d / "validation.json").is_file():
            val = _ld(d / "validation.json")
            vp = [f"report:{case.name}/candidates/{d.name}/validation.json@{M.sha256_file(d / 'validation.json')[:16]}"]
            from ..vcampaign import orchestrate as O
            from . import assess as AS
            execs = []
            for cid, info in AS._validation_campaigns(val).items():
                if Path(info["cdir"]).is_dir():
                    for eid in O.load_records(Path(info["cdir"])):
                        x, _ = g.upsert_node("Execution", {"id": eid})
                        g.upsert_edge("PATCH_VALIDATED_BY_EXECUTION", pn, x, strength=SC.RECORDED, provenance=vp,
                                      props={"side": info["side"], "campaign": cid})
                        execs.append(x)
                        n += 1
            for t, row in ((val.get("steps") or {}).get("comparison") or {}).get("tests", {}).items():
                tn, _ = g.upsert_node("Test", {"id": t})
                g.upsert_edge("PATCH_INTRODUCES_RESULT", pn, tn, strength=SC.DERIVED, provenance=vp,
                              props={"control": row["control"], "candidate": row["candidate"], "change": row["change"]})
                n += 1
                if val["outcome"] == "PATCH_REJECTED" and row["change"] in ("still_failing", "newly_failing"):
                    g.upsert_edge("PATCH_REJECTED_DUE_TO_FAILURE", pn, tn, strength=SC.DERIVED, provenance=vp,
                                  props={"change": row["change"]})
                    n += 1
            if (d / "assessment.json").is_file():
                a = _ld(d / "assessment.json")
                ap = [f"report:{case.name}/candidates/{d.name}/assessment.json@"
                      f"{M.sha256_file(d / 'assessment.json')[:16]}"]
                an, _ = g.upsert_node("RepairAssessment", {"id": M.sha256_file(d / "assessment.json")[:20]},
                                      {"candidate": rec["candidate_id"], "validation": a["validation_outcome"],
                                       "voe": a["dimensions"]["evidence_completeness"]["voe"]})
                g.upsert_edge("REPAIR_ASSESSMENT_OF_PATCH", an, pn, strength=SC.DERIVED, provenance=ap)
                n += 1
                for x in execs:
                    g.upsert_edge("REPAIR_ASSESSMENT_REFERENCES_EVIDENCE", an, x, strength=SC.DERIVED, provenance=ap)
                    n += 1
        for e in P.read_log(d / "audit.jsonl"):
            if e["action"] in ("approve", "reject") and e["actor"] != "system":
                hn, _ = g.upsert_node("HumanApproval", {"id": e["hash"][:20]},
                                      {"engineer": e["actor"], "decision": e["action"], "at": e["at"],
                                       "note": (e.get("data") or {}).get("note")})
                g.upsert_edge("HUMAN_APPROVAL_AUTHORIZES_PATCH", hn, pn, strength=SC.RECORDED,
                              provenance=[f"report:{case.name}/candidates/{d.name}/audit.jsonl@{e['hash'][:16]}"],
                              props={"decision": e["action"]})
                n += 1
    return {"edges": n, "failures": len(fnode), "hypotheses": len(hnode)}


def _p(g: GraphStore, nid: str) -> Dict[str, Any]:
    return g.nodes[nid]["props"]


def evidence_for(g: GraphStore, hid: str) -> Dict[str, Any]:
    h = g.find("RootCauseHypothesis", id=hid)
    if not h:
        return {"found": False}
    return {"hypothesis": _p(g, h),
            "supporting": [dict(_p(g, e["dst"]), weight=e["props"].get("weight"))
                           for e in g.out_edges(h, "HYPOTHESIS_SUPPORTED_BY_EVIDENCE")],
            "contradicting": [dict(_p(g, e["dst"]), weight=e["props"].get("weight"))
                              for e in g.out_edges(h, "HYPOTHESIS_CONTRADICTED_BY_EVIDENCE")]}


def queries(g: GraphStore) -> Dict[str, Any]:
    hyps = sorted(g.of_kind("RootCauseHypothesis"))
    pats = sorted(g.of_kind("CandidatePatch"))
    out: Dict[str, Any] = {}
    tops = [h for h in hyps if _p(g, h).get("top")]
    out["q1_evidence_for_suspected_cause"] = {_p(g, h)["id"]: evidence_for(g, _p(g, h)["id"]) for h in tops}
    out["q2_unresolved_hypotheses"] = sorted(_p(g, h)["id"] for h in hyps
                                             if _p(g, h)["tier"] in ("weak", "insufficient_evidence")
                                             and any(True for _ in g.out_edges(h, "HYPOTHESIS_SUPPORTED_BY_EVIDENCE")))
    out["q3_experiments_by_hypothesis"] = {
        _p(g, h)["id"]: [{"experiment": _p(g, e["src"])["id"], "type": _p(g, e["src"])["type"],
                          "verdict": e["props"].get("verdict")} for e in g.in_edges(h, "DIAGNOSTIC_EXPERIMENT_TESTS_HYPOTHESIS")]
        for h in hyps if any(True for _ in g.in_edges(h, "DIAGNOSTIC_EXPERIMENT_TESTS_HYPOTHESIS"))}
    fix = {}
    for p in pats:
        for h in g.out(p, "REPAIR_ADDRESSES_HYPOTHESIS"):
            for e in g.in_edges(h, "FAILURE_HAS_HYPOTHESIS"):
                fix.setdefault(_p(g, e["src"])["id"], []).append(_p(g, p)["id"])
    out["q4_patches_by_failure"] = {k: sorted(set(v)) for k, v in fix.items()}
    out["q5_patch_changes"] = {_p(g, p)["id"]: {"files": [_p(g, f)["path"] for f in g.out(p, "PATCH_MODIFIES_FILE")],
                                                "modules": [_p(g, m)["name"] for m in g.out(p, "PATCH_MODIFIES_MODULE")]}
                               for p in pats}
    out["q6_validating_executions"] = {_p(g, p)["id"]: sorted(
        f"{e['props'].get('side')}:{_p(g, e['dst'])['id']}" for e in g.out_edges(p, "PATCH_VALIDATED_BY_EXECUTION"))
        for p in pats}
    out["q7_new_failures"] = {_p(g, p)["id"]: sorted(_p(g, e["dst"])["id"] for e in g.out_edges(p, "PATCH_INTRODUCES_RESULT")
                                                     if e["props"].get("change") == "newly_failing") for p in pats}
    unv = {}
    for f in g.of_kind("TriagedFailure"):
        tops_f = [h for h in g.out(f, "FAILURE_HAS_HYPOTHESIS") if _p(g, h).get("top")]
        if not tops_f or _p(g, tops_f[0])["tier"] not in ("confirmed", "strongly_supported"):
            unv[_p(g, f)["id"]] = _p(g, tops_f[0])["tier"] if tops_f else "no hypothesis"
    out["q8_unverified_failures"] = unv
    out["q9_assessment_evidence"] = {_p(g, e["dst"])["id"]: len(list(g.out_edges(a, "REPAIR_ASSESSMENT_REFERENCES_EVIDENCE")))
                                     for a in g.of_kind("RepairAssessment") for e in g.out_edges(a, "REPAIR_ASSESSMENT_OF_PATCH")}
    out["q10_human_approval"] = {_p(g, p)["id"]: [{"engineer": _p(g, e["src"])["engineer"],
                                                    "decision": _p(g, e["src"])["decision"], "at": _p(g, e["src"])["at"]}
                                                   for e in g.in_edges(p, "HUMAN_APPROVAL_AUTHORIZES_PATCH")] for p in pats}
    return out
