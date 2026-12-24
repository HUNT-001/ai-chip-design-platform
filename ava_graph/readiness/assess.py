"""One readiness assessment: checkout + catalog + requirements + policy + evidence -> gates and state.

    a = assess(repo=..., catalog=..., requirements=..., policy=..., evidence=idx, waivers=states,
               as_of="2026-12-24")

Every input is named in ``inputs`` with its digest, so the same inputs give the same
``assessment_digest`` (``as_of`` is an input: waiver expiry depends on it).  The engine
reads records; it does not run tools and it does not write anywhere.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ava_evidence import manifest as M

from ..planning import rtl as RTL
from . import closure as CL
from . import coverage as CV
from . import formal as FM
from . import freshness as FR
from . import gaps as GP
from . import policy as PO
from . import requirements as RQ
from . import trace as TR

SCHEMA = "ava-readiness-assessment/1.0"
ENGINE = "ava-readiness/1.0"


def _modules_of_files(repo: Path, files: List[str]) -> Dict[str, List[str]]:
    out = {}
    for f in files:
        p = Path(repo) / f
        if p.is_file() and not f.endswith(RTL.HEADER_SUFFIXES):
            out[f] = sorted(RTL.parse_text(p.read_text(encoding="utf-8", errors="replace"), f)["modules"])
    return out


def _artifact_problems(idx: Dict[str, Any], used: List[str]) -> List[Dict[str, Any]]:
    """Every output or log of the executions the assessment uses must still be present and hash-equal."""
    out = []
    for eid in sorted(set(used)):
        ex = idx["executions"].get(eid)
        if ex is None:
            out.append({"execution_id": eid, "problem": "execution is not in the evidence index"})
            continue
        work = Path(ex["work"]) if ex.get("work") else None
        for p, h in sorted(ex["outputs"].items()):
            if p.startswith(".evidence_logs/"):
                continue
            f = work / p if work else None
            if f is None or not f.is_file():
                out.append({"execution_id": eid, "artifact": p, "problem": "artifact is missing"})
            elif h and M.sha256_file(f) != h:
                out.append({"execution_id": eid, "artifact": p, "problem": "artifact no longer matches its record"})
    return out


def _property_results(inv, tests, by_result):
    out = {}
    for p in inv:
        st = tests.get(p["test"], {}).get("stages", {}).get(p["stage"])
        res = None
        if st:
            ids = st["failing"] or st["verdicts"] or st["results"]
            if ids:
                res = by_result.get(ids[-1])
            if st["state"] in ("STALE", "NOT_EXECUTED", "BLOCKED", "EVIDENCE_INVALID", "EVIDENCE_INCOMPLETE"):
                res = None if st["state"] != "BLOCKED" else {"classification": "NOT_RUN", "reason": st["blocked_reason"]}
        r = FM.property_result(p, res)
        out[p["property_id"]] = dict(p, **r, result_id=(res or {}).get("result_id"))
    return out


def assess(*, repo: Path, catalog: Dict[str, Any], requirements: Dict[str, Any], policy: Dict[str, Any],
           evidence: Dict[str, Any], waivers: Optional[Dict[str, Dict[str, Any]]] = None, as_of: str,
           mutation: Optional[Dict[str, Any]] = None, approvals: Optional[List[Dict[str, Any]]] = None,
           probe: Optional[Callable[[str], Dict[str, Any]]] = None, budget_s: Optional[float] = None,
           input_files: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    errs = RQ.validate(requirements, catalog) + PO.validate(policy, catalog)
    if errs:
        raise ValueError("; ".join(errs))
    repo = Path(repo)
    design_files = list(catalog["design"]["sources"])
    target = FR.target_identity(repo, design_files)
    mand = PO.mandatory_tests(policy, catalog)
    fresh = FR.check(evidence, repo, design_files, require_same_tools=bool(policy.get("require_same_tool_versions")),
                     probe=probe)
    tests = TR.test_states(catalog, evidence, fresh)
    objectives = TR.objective_states(catalog, tests, mand)
    obj_of_test = {t["id"]: [v["objective"] for v in t.get("verifies") or []] for t in catalog["tests"]}
    by_result = {r["result_id"]: r for r in evidence["results"]}
    inv = FM.inventory(catalog, repo, obj_of_test)
    props = _property_results(inv, tests, by_result)
    mof = _modules_of_files(repo, design_files)
    objs_of_mod: Dict[str, List[str]] = {}
    for o in catalog["objectives"]:
        for m in o.get("modules") or []:
            objs_of_mod.setdefault(m, []).append(o["id"])
    tb_mods = sorted({t.get("dut_top") for t in catalog["tests"]} | {s2.get("args", {}).get("top") for t in
                                                                      catalog["tests"] for s2 in t["stages"]} - {None})
    cov = CV.observations(evidence, design_files, mof, objs_of_mod, known_modules=tb_mods)
    for o in cov["observations"]:
        cur = target["design_sources"].get(o["identity"]["file"]) if o["identity"]["file"] in design_files else \
            FR.file_hashes(repo, [o["identity"]["file"]]).get(o["identity"]["file"])
        o["fresh"] = cur == o["identity"]["sha256"]
        if not o["fresh"]:
            o["integrity_before_freshness"], o["integrity"] = o["integrity"], "STALE"
    modules = sorted({m for ms in mof.values() for m in ms})
    cov["availability"] = CV.availability(modules, [o for o in cov["observations"] if o["fresh"]])
    cov["uncovered"] = [u for u in cov["uncovered"] if any(o["observation_id"] == u["observation_id"] and o["fresh"]
                                                            for o in cov["observations"])]
    ws = waivers or {}
    from . import waivers as WV
    force = WV.in_force_index(ws)
    waived_obj = {o: force[o] for o in objectives if o in force}
    reqs = TR.requirement_states(requirements, catalog, objectives, waived_obj)
    cov_req: Dict[str, Dict[str, float]] = {}
    for k in ("code_coverage", "functional_coverage"):
        for m, r in PO.coverage_required(policy, k).items():
            cov_req.setdefault(m, {}).update(r)
    gaps = GP.apply_waivers(GP.find(reqs, tests, objectives, props, cov, cov_req, mand), force)
    for wid, w in sorted(ws.items()):
        if w["in_force"]:
            continue
        hit = [g for g in gaps if not g["waived"] and (g["gap_id"] in (w["scope"].get("gaps") or []) or
                                                        g["objective"] in (w["scope"].get("objectives") or []))]
        for g in hit:
            ng = GP._gap("WAIVER_REQUIRED", f"{wid}:{g['gap_id']}", crit=g["severity"], reqs=g["requirements"],
                         objective=g["objective"], modules=g["modules"], mandatory=g["mandatory"],
                         why=f"{wid} covers {g['gap_id']} but is {w['state']}"
                             + (f" ({'; '.join(w['problems'])})" if w["problems"] else ""))
            gaps.append(ng)
    used = sorted({e for t in tests.values() for e in t["executions"]})
    eprobs = list(evidence.get("problems") or []) + _artifact_problems(evidence, used)
    ins = {"target": target, "catalog_sha256": PO.digest(catalog), "requirements_sha256": PO.digest(requirements),
           "policy": {"id": policy.get("id"), "version": policy.get("version"), "sha256": PO.digest(policy)},
           "records": {e: x["record_digest"] for e, x in sorted(evidence["executions"].items())},
           "waivers_sha256": PO.digest(ws), "as_of": as_of, "mutation_sha256": PO.digest(mutation) if mutation else None,
           "files": input_files or {}}
    inputs_digest = PO.digest(ins)
    ctx = {"requirements": reqs, "tests": tests, "objectives": objectives, "gaps": gaps, "mandatory_tests": mand,
           "coverage": cov, "properties": props, "executions": evidence["executions"], "evidence_problems": eprobs,
           "freshness_summary": FR.summary(fresh), "mutation": mutation, "approvals": approvals or [],
           "inputs_digest": inputs_digest, "design_sources": target["design_sources"]}
    gates = PO.evaluate(policy, ctx)
    ready = PO.readiness(gates, bool(used))
    cov_tests: Dict[str, List[str]] = {}
    for t in catalog["tests"]:
        if any(s["kind"] == "verilator_run" and (s.get("args") or {}).get("coverage") for s in t["stages"]):
            for e in t.get("exercises") or []:
                cov_tests.setdefault(e["module"], []).append(t["id"])
    cplan = CL.plan(gaps, catalog, mand, budget_s=budget_s, coverage_tests=cov_tests)
    body = {"schema": SCHEMA, "engine": ENGINE, "design": catalog["design"]["name"], "inputs": ins,
            "inputs_digest": inputs_digest, "readiness": ready, "gates": gates, "requirements": reqs,
            "objectives": objectives, "tests": tests, "properties": props,
            "property_findings": FM.quality(inv, props), "formal_not_implemented": list(FM.NOT_IMPLEMENTED),
            "coverage": cov, "freshness": fresh, "freshness_summary": FR.summary(fresh), "gaps": gaps,
            "waivers": ws, "closure_plan": cplan, "mutation": mutation, "evidence_problems": eprobs,
            "mandatory_tests": mand, "campaigns": evidence.get("campaigns") or {}}
    body["assessment_digest"] = PO.digest(body)
    return body


def counts(a: Dict[str, Any]) -> Dict[str, Any]:
    rs = [r["state"] for r in a["requirements"].values()]
    return {"requirements": {s: rs.count(s) for s in sorted(set(rs))},
            "gaps_open": sum(1 for g in a["gaps"] if not g["waived"]),
            "gaps_waived": sum(1 for g in a["gaps"] if g["waived"]),
            "gates": {o: sum(1 for g in a["gates"] if g["outcome"] == o) for o in PO.OUTCOMES}}
