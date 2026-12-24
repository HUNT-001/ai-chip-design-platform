"""Unified failure triage: what kind of failure each non-passing result is, before any RTL diagnosis.

    t = triage(view, catalog, model, baseline=None)

``view`` is ``evidence.load_campaign`` of the failing campaign.  ``baseline``
(optional) is ``{"view": <load_campaign of a passing campaign>, "diff":
<planning.revdiff.diff(baseline revision, failing revision)>}``.

Every non-passing result gets one ``ava-failure-triage/1.0`` record with a
category, a subcategory, the rules that decided it, the evidence it rests on
(each item with its provenance) and its uncertainty.  The order of the rules
matters and is fixed:

T1  the record does not match its digest, or VOE marks its evidence invalid  -> INCONCLUSIVE
T2  the stage never started because an earlier stage of its test failed      -> consequence of that
    failure (not a failure of its own; listed under ``consequences``)
T3  the Day 13 error class is a tool or infrastructure class                 -> INFRASTRUCTURE
T4  Day 14 recorded a nondeterministic disagreement on the check             -> INCONCLUSIVE
T5  the RTL bytes this test read equal the passing baseline's, and the files
    that changed are verification files                                       -> VERIFICATION
T6  the run configuration differs from the baseline's and the RTL bytes are
    identical                                                                 -> VERIFICATION
T7  an exhaustive proof of an objective this check verifies passed on the same
    RTL bytes                                                                 -> INCONCLUSIVE (one of the
    two engines is wrong; the records cannot say which)
T8  the testbench reported a failing check or the prover a counterexample     -> DESIGN, subcategory from
    the objective categories the catalog gives the check (never from the test's name)
T9  anything else                                                             -> UNKNOWN

A DESIGN category is a statement about where the evidence points, not that
the RTL is wrong: the root-cause step can still conclude the testbench is.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from ..planning import knowledge as K
from ..planning import revdiff as D
from . import evidence as EV

SCHEMA = "ava-failure-triage/1.0"
CATEGORIES = {
    "DESIGN": ("FUNCTIONAL_MISMATCH", "ASSERTION_VIOLATION", "STATE_TRANSITION", "DATAPATH_MISMATCH",
               "INTERFACE_PROTOCOL", "RESET_INITIALIZATION", "MEMORY_BEHAVIOR", "TIMING_VIOLATION",
               "FORMAL_COUNTEREXAMPLE"),
    "VERIFICATION": ("TESTBENCH_DEFECT", "INCORRECT_EXPECTATION", "INVALID_REFERENCE_MODEL",
                     "INCONSISTENT_CONFIGURATION", "INADEQUATE_ASSUMPTIONS", "INCORRECT_STIMULUS"),
    "INFRASTRUCTURE": ("COMPILATION_FAILURE", "TOOL_CRASH", "TIMEOUT", "MISSING_DEPENDENCY",
                       "ENVIRONMENT_CONFIGURATION", "RESOURCE_EXHAUSTION", "MALFORMED_OUTPUT",
                       "ARTIFACT_COLLECTION"),
    "UNKNOWN": ("UNKNOWN",),
    "INCONCLUSIVE": ("INCONCLUSIVE",),
}
OK_CLASSES = {"PASS", "SKIPPED", "CANCELLED"}
# Day 13 error class -> infrastructure subcategory
INFRA = {"TOOL_NOT_FOUND": "MISSING_DEPENDENCY", "MISSING_SOURCE": "MISSING_DEPENDENCY",
         "INVALID_CONFIG": "ENVIRONMENT_CONFIGURATION", "COMPILE_ERROR": "COMPILATION_FAILURE",
         "ELABORATION_ERROR": "COMPILATION_FAILURE", "TIMEOUT": "TIMEOUT", "RESOURCE_LIMIT": "RESOURCE_EXHAUSTION",
         "OUTPUT_MISSING": "ARTIFACT_COLLECTION"}
# objective category (catalog) -> design subcategory
ASPECT = {"arithmetic_correctness": "DATAPATH_MISMATCH", "memory_behavior": "MEMORY_BEHAVIOR",
          "state_machine": "STATE_TRANSITION", "interface_protocol": "INTERFACE_PROTOCOL",
          "reset_initialization": "RESET_INITIALIZATION", "timing_properties": "TIMING_VIOLATION",
          "formal_properties": "FORMAL_COUNTEREXAMPLE", "concurrency_ordering": "FUNCTIONAL_MISMATCH",
          "integration_correctness": "FUNCTIONAL_MISMATCH", "functional_correctness": "FUNCTIONAL_MISMATCH",
          "safety_error_handling": "STATE_TRANSITION", "pipeline_behavior": "FUNCTIONAL_MISMATCH"}
NEXT = {
    "DESIGN": "root-cause analysis on the RTL the test exercises (rootcause.analyse)",
    "VERIFICATION": "inspect the changed testbench, reference model or configuration; do not patch RTL",
    "INFRASTRUCTURE": "fix the tool or environment and rerun with the same manifest; no RTL diagnosis",
    "UNKNOWN": "read the raw logs; rerun with the identical manifest to see whether it reproduces",
    "INCONCLUSIVE": "settle the evidence first: rerun with the identical manifest, or run an independent engine",
}


def fid(campaign: str, result_id: str) -> str:
    return "F-" + hashlib.sha256(f"{campaign}|{result_id}".encode()).hexdigest()[:12]


def _ev(kind: str, detail: str, prov: str, **kw: Any) -> Dict[str, Any]:
    return {"kind": kind, "detail": detail[:300], "provenance": prov, **kw}


def _rel(path: str, known: List[str]) -> str:
    """A tool prints absolute paths; map one back to the repo path it ends with."""
    for k in known:
        if path == k or path.endswith("/" + k):
            return k
    return path


def _stage_files(stage: Dict[str, Any]) -> List[str]:
    a = stage.get("args") or {}
    out = list(a.get("sources") or [])
    for k in ("module_file", "harness", "tb", "file", "script"):
        if isinstance(a.get(k), str):
            out.append(a[k])
    return sorted(set(out))


def _test_files(test: Dict[str, Any]) -> List[str]:
    return sorted({f for st in test["stages"] for f in _stage_files(st)})


def _objective_categories(catalog: Dict[str, Any], objectives: List[str]) -> Dict[str, str]:
    by = {o["id"]: o for o in catalog.get("objectives") or []}
    return {o: by[o].get("category", "functional_correctness") for o in objectives if o in by}


def _baseline_result(baseline: Optional[Dict[str, Any]], stage: str) -> Optional[Dict[str, Any]]:
    if not baseline or not baseline.get("view"):
        return None
    rs = [r for r in baseline["view"]["analysis"].get("results") or [] if r.get("stage") == stage]
    return rs[-1] if rs else None


def _config_digest(view: Dict[str, Any], eid: Optional[str]) -> Optional[str]:
    rec = (view.get("records") or {}).get(eid or "")
    return ((rec or {}).get("test") or {}).get("config_sha256")


def _conflicts_for(view: Dict[str, Any], rid: str) -> List[Dict[str, Any]]:
    out = []
    for c in view["analysis"].get("conflicts") or []:
        ids = set(c.get("results") or []) | {x.get("result_id") for x in c.get("observations") or [] if isinstance(x, dict)}
        if rid in ids or rid in str(c.get("results")):
            out.append(c)
    return out


def _exhaustive_pass_on_same_rtl(view: Dict[str, Any], r: Dict[str, Any], baseline: Optional[Dict[str, Any]]):
    for other in view["analysis"].get("results") or []:
        if (other is not r and other.get("classification") == "PASS" and other.get("strength") == "exhaustive"
                and other.get("design_digest") and other.get("design_digest") == r.get("design_digest")
                and set(other.get("objectives") or []) & set(r.get("objectives") or [])):
            return other
    return None


def triage(view: Dict[str, Any], catalog: Dict[str, Any], model: Dict[str, Any],
           baseline: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    owner = K.stage_owner(catalog)
    tests = {t["id"]: t for t in catalog["tests"]}
    stages = {s["id"]: s for t in catalog["tests"] for s in t["stages"]}
    design_sources = set(catalog["design"].get("sources") or [])
    cid = view.get("campaign_id") or ""
    voe = view["analysis"].get("voe") or {}
    results = view["analysis"].get("results") or []
    failed_stage = {r["stage"]: r for r in results if r.get("classification") not in OK_CLASSES
                    and r.get("classification") not in ("NOT_RUN",)}
    changed = {}
    if baseline and baseline.get("diff"):
        changed = {f["path"]: f for f in baseline["diff"].get("files") or [] if f.get("status") != "unchanged"}
    failures, consequences = [], []
    for r in results:
        c = r.get("classification")
        if c in OK_CLASSES:
            continue
        sid = r.get("stage")
        tid = owner.get(sid)
        stage = stages.get(sid) or {}
        eid = r.get("execution_id")
        rec = (view.get("records") or {}).get(eid or "")
        exe = (view.get("executions") or {}).get(eid or "") or {}
        prov = EV.provenance(rec, eid)
        ecls = exe.get("error_class") or "UNKNOWN"
        # T2: a consequence of an upstream failure in the same test
        if c == "NOT_RUN":
            reason = str(r.get("reason") or "")
            ups = [failed_stage[x] for x in stage.get("requires") or [] if x in failed_stage]
            if ups and "unavailable" not in reason and "not on PATH" not in reason:
                consequences.append({"result_id": r["result_id"], "stage": sid, "test": tid,
                                     "consequence_of": fid(cid, ups[0]["result_id"]), "reason": reason[:200]})
                continue
        text = EV.log_text(view, eid)
        mism = EV.mismatches(text)
        known = sorted({f for t in catalog["tests"] for f in _test_files(t)} | design_sources)
        locs = [dict(lo, path=_rel(lo["path"], known)) for lo in EV.tool_locations(text)]
        objectives = sorted(set(r.get("objectives") or []) | set(stage.get("objectives") or []))
        ocats = _objective_categories(catalog, objectives)
        modules = K.test_modules(model, tid) if tid else {}
        evidence: List[Dict[str, Any]] = [_ev("normalized_result", f"{sid}: {c} ({r.get('reason') or ''})".strip(),
                                              prov, result_id=r["result_id"])]
        if exe and not exe.get("error"):
            evidence.append(_ev("error_class", f"Day 13 error class {ecls}: {'; '.join(exe.get('error_evidence') or [])}",
                                prov))
        for m in mism[:5]:
            evidence.append(_ev("mismatch", m["line"], prov))
        for lo in locs[:5]:
            evidence.append(_ev("tool_location", lo["text"], prov, path=lo["path"], line=lo["line"]))
        rules, unc = [], []
        cat, sub = None, None
        vstate = ((exe.get("evidence") or {}).get("voe_state"))
        overall = (voe.get(eid or "") or {}).get("overall")
        if rec is not None and not EV.record_ok(rec):
            cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
            rules.append("T1: the record does not match its digest")
        elif c in ("INVALID",) or overall in ("INVALID", "CONTRADICTORY"):
            cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
            rules.append(f"T1: the evidence is not valid (result {c}, VOE {overall})")
        if vstate == "INVALID" and cat is None:
            # Day 13 hashes sources against the checkout it was handed, not the record's commit, so a run at
            # another revision reads as modified there.  Day 14's sealed intake is the authority; keep a note.
            unc.append("Day 13 VOE view marks the evidence invalid relative to the current checkout")
        if cat is None:
            infra = INFRA.get(ecls)
            if c == "NOT_RUN":
                infra = "MISSING_DEPENDENCY"
            if c == "TIMEOUT":
                infra = "TIMEOUT"
            if ecls == "SIMULATION_FAILURE":
                joined = " ".join(exe.get("error_evidence") or [])
                if "Assertion" in joined or "$fatal" in joined or "%Fatal" in joined:
                    cat, sub = "DESIGN", "ASSERTION_VIOLATION"
                    rules.append("T8: the simulation stopped on an assertion or $fatal")
                    unc.append("an assertion can sit in the testbench as well as in the RTL")
                elif "Segmentation" in joined or "core dumped" in joined:
                    infra = "TOOL_CRASH"
                else:
                    infra = "MALFORMED_OUTPUT"
            if ecls in ("INTERRUPTED",):
                cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
                rules.append("T3: killed by a signal nothing in the campaign sent")
            elif ecls == "PROOF_INCONCLUSIVE" or c in ("UNPROVEN", "INCONCLUSIVE"):
                cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
                rules.append("T3: the proof ended without proof or counterexample")
            elif ecls == "RECORD_TAMPERED":
                cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
                rules.append("T1: the record does not match its digest")
            elif infra and cat is None:
                cat, sub = "INFRASTRUCTURE", infra
                rules.append(f"T3: error class {ecls} / result {c} is a tool or environment class")
                if infra == "COMPILATION_FAILURE":
                    where = sorted({lo["path"] for lo in locs})
                    in_design = [p for p in where if p in design_sources]
                    if in_design:
                        unc.append(f"the compiler points at design source {in_design}: the RTL text may be "
                                   "malformed; localisation applies, functional root cause does not")
        if cat is None:
            nd = [x for x in _conflicts_for(view, r["result_id"]) if x.get("type") == "NONDETERMINISTIC"]
            if nd:
                cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
                rules.append("T4: Day 14 recorded the same check disagreeing at the same tool and configuration")
        if cat is None and baseline:
            base = _baseline_result(baseline, sid)
            test = tests.get(tid) or {}
            read = set(_test_files(test)) | design_sources
            touched = sorted(p for p in changed if p in read)
            rtl_changed = [p for p in touched if p in design_sources]
            ver_changed = [p for p in touched if D.file_category(p) == "verification_only"]
            if base and base.get("classification") == "PASS":
                same_rtl = base.get("design_digest") and base.get("design_digest") == r.get("design_digest")
                if same_rtl and ver_changed and not rtl_changed:
                    cat = "VERIFICATION"
                    lines = " ".join(" ".join(changed[p].get("added") or []) for p in ver_changed)
                    if any(k in lines.lower() for k in ("golden", "model", "expect")) or \
                            any(p.endswith(".py") for p in ver_changed):
                        sub = "INVALID_REFERENCE_MODEL"
                    elif any(k in lines for k in ("$urandom", "corners", "stimul")):
                        sub = "INCORRECT_STIMULUS"
                    else:
                        sub = "TESTBENCH_DEFECT"
                    rules.append("T5: the RTL bytes equal the passing baseline's; only verification files the "
                                 f"test reads changed ({ver_changed})")
                    evidence.append(_ev("baseline_pass", f"{sid} passed at the baseline on the same RTL digest",
                                        EV.provenance((baseline['view']['records'] or {}).get(base.get('execution_id')),
                                                      base.get("execution_id"))))
                elif same_rtl and not touched:
                    bcfg = _config_digest(baseline["view"], base.get("execution_id"))
                    cfg = _config_digest(view, eid)
                    if bcfg and cfg and bcfg != cfg:
                        cat, sub = "VERIFICATION", "INCONSISTENT_CONFIGURATION"
                        rules.append("T6: same RTL bytes as the passing baseline, different run configuration")
        if cat is None:
            other = _exhaustive_pass_on_same_rtl(view, r, baseline)
            if other is not None and c == "FAIL" and r.get("strength") != "exhaustive":
                cat, sub = "INCONCLUSIVE", "INCONCLUSIVE"
                rules.append(f"T7: an exhaustive proof ({other['stage']}) of the same objective passed on the same "
                             "RTL bytes; the testbench/reference or the formal harness is wrong")
                evidence.append(_ev("contradiction", f"{other['stage']} PASS exhaustive on the same design digest",
                                    EV.provenance((view.get("records") or {}).get(other.get("execution_id")),
                                                  other.get("execution_id"))))
        if cat is None and c == "FAIL" and ecls in ("TEST_FAILURE", "PROPERTY_VIOLATION", "NONE", "UNKNOWN"):
            cat = "DESIGN"
            if r.get("kind") == "formal" or ecls == "PROPERTY_VIOLATION":
                sub = "FORMAL_COUNTEREXAMPLE"
            else:
                aspects = sorted({ASPECT.get(v, "FUNCTIONAL_MISMATCH") for v in ocats.values()}) or ["FUNCTIONAL_MISMATCH"]
                sub = aspects[0] if len(aspects) == 1 else "FUNCTIONAL_MISMATCH"
                if len(aspects) > 1:
                    unc.append(f"the check verifies objectives of several categories {aspects}")
            if EV.has_unknown_bits([m.get("observed") for m in mism]):
                sub = "RESET_INITIALIZATION"
                rules.append("T8: the DUT output holds X/Z bits: an uninitialised or undriven value")
            rules.append(f"T8: the check ran and failed ({ecls}); subcategory from the objective categories "
                         f"{sorted(set(ocats.values()))}")
            if not baseline:
                unc.append("no passing baseline to compare against: verification-side causes not excluded")
            if ecls in ("NONE", "UNKNOWN"):
                unc.append(f"Day 13 error class is {ecls}, not a test failure class")
            for x in _conflicts_for(view, r["result_id"]):
                unc.append(f"Day 14 conflict {x.get('type')} on {x.get('check')}")
        if cat is None:
            cat, sub = "UNKNOWN", "UNKNOWN"
            rules.append(f"T9: no rule fits (result {c}, error class {ecls})")
        level = "high" if cat in ("UNKNOWN", "INCONCLUSIVE") else ("medium" if unc else "low")
        failures.append({
            "schema": SCHEMA, "failure_id": fid(cid, r["result_id"]), "campaign_id": cid, "execution_id": eid,
            "result_id": r["result_id"], "stage": sid, "test": tid, "check": r.get("check"), "kind": r.get("kind"),
            "revision": r.get("revision") or {}, "source_hashes": EV.source_hashes(rec), "tools": r.get("tools") or [],
            "seed": r.get("seed"), "config_digest": _config_digest(view, eid), "design_digest": r.get("design_digest"),
            "classification": c, "error_class": ecls, "category": cat, "subcategory": sub,
            "failure_signatures": r.get("failure_signatures") or [], "objectives": objectives,
            "objective_categories": ocats, "modules": modules,
            "raw_evidence": r.get("raw") or [], "normalized_evidence": {"mismatches": mism, "tool_locations": locs,
                                    "counterexample": (r.get("tool_specific") or {}).get("counterexample")},
            "evidence": evidence, "rationale": rules, "uncertainty": {"level": level, "reasons": unc},
            "next_action": NEXT[cat]})
    return {"schema": "ava-triage-report/1.0", "campaign_id": cid, "failures": failures,
            "consequences": consequences,
            "counts": {k: sum(1 for f in failures if f["category"] == k) for k in CATEGORIES}}
