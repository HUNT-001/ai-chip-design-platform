"""Evidence-driven root cause: competing hypotheses for one correlated failure group.

    rep = analyse(group, failures, localizations, ctx)
    rep = apply_experiment(rep, experiment_result)        # after experiments.run

Day 6/7 (``ava_graph.intel.investigate``) grade hypotheses about a failing run
recorded in the Day 4 bug-report format: commit, configuration, environment.
Day 14 campaigns write no bug reports, so that engine has no Failure node to
start from (DAY_16_READINESS_AND_HISTORICAL_AUDIT.md, G1).  This module works
on the Day 16 triage records instead and keeps the Day 6/7 rules:

* the tier names (``intel.investigate.TIERS``) and their meaning: tiers grade
  evidence, not probability;
* the Day 7 confirmation rule: ``confirmed`` needs an independent check.  Here
  that is an intervention: restoring one region made every failing test of the
  group pass at otherwise identical setups, and the failure reproduced when
  rerun unchanged.  A label, a commit message or a fault name never confirms;
* a baseline that is not a strong pass cannot support a regression claim.

Hypothesis kinds compete with each other in every group: an RTL region, an RTL
module (no region found), a header define, the testbench or reference model,
the run configuration, the toolchain, nondeterminism.  Each carries supporting
and contradicting evidence with provenance, the tests on each side, and its
limitations.  The ranking score is an ordinal sum of the listed points (see
``POINTS``), shown in full; it is not a probability and was not calibrated.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from ..intel import investigate as INV
from ..planning import knowledge as K

SCHEMA = "ava-rootcause/1.0"
TIERS = INV.TIERS                     # confirmed, strongly_supported, weak, insufficient_evidence
STATUS = {"confirmed": "CONFIRMED", "strongly_supported": "STRONGLY_SUPPORTED", "weak": "WEAK",
          "insufficient_evidence": "UNRESOLVED"}
POINTS = {"tool_location": 4, "op_decode": 3, "changed_since_baseline": 3, "unreset_register": 3,
          "changed_header_define": 2, "independent_failing_check": 1, "regression_confirmed": 1,
          "verification_changed": 4, "engines_disagree": 2, "config_differs": 3, "tools_differ": 3,
          "outcome_varies": 3, "experiment_supports": 6,
          "contradiction_strong": -6, "contradiction_medium": -2, "contradiction_weak": -1}
MARGIN = 2


def _hid(group_id: str, kind: str, key: str) -> str:
    return "H-" + hashlib.sha256(f"{group_id}|{kind}|{key}".encode()).hexdigest()[:10]


def _ev(kind: str, detail: str, prov: str, weight: str) -> Dict[str, Any]:
    return {"kind": kind, "detail": detail[:300], "provenance": prov, "weight": weight}


def _prov(f: Dict[str, Any]) -> str:
    return next((e["provenance"] for e in f.get("evidence") or [] if e.get("provenance")), "derived:triage")


def _score(h: Dict[str, Any]) -> None:
    """Each kind of support counts once (ten failing tests saying the same thing are one reason);
    each distinct contradiction counts."""
    seen, pts = set(), []
    for e in h["supporting"]:
        if e["weight"] not in seen:
            seen.add(e["weight"])
            pts.append((e["kind"], POINTS.get(e["weight"], 0)))
    cseen = set()
    for e in h["contradicting"]:
        k = (e["kind"], e["detail"])
        if k not in cseen:
            cseen.add(k)
            pts.append((e["kind"], POINTS.get(f"contradiction_{e['weight']}", 0)))
    h["score"] = {"points": sum(p for _, p in pts), "breakdown": pts, "meaning": "ordinal ranking only"}


def _tier(h: Dict[str, Any], top: bool, unique: bool, group_ok: bool) -> str:
    strong_contra = any(e["weight"] == "strong" for e in h["contradicting"])
    rules = {e["weight"] for e in h["supporting"]}
    if not group_ok or not h["supporting"]:
        return "insufficient_evidence"
    if h.get("experiment_confirms") and h.get("reproduced") and not strong_contra:
        return "confirmed"
    independent = rules - {"regression_confirmed"}   # several failing engines of different kinds count once
    if top and unique and not strong_contra and len(independent) >= 2:
        return "strongly_supported"
    if top and unique and not strong_contra and h["kind"] in ("TESTBENCH_OR_REFERENCE", "CONFIGURATION",
                                                             "TOOLCHAIN") and independent:
        return "strongly_supported"
    return "weak"


def analyse(group: Dict[str, Any], failures: Dict[str, Dict[str, Any]], localizations: Dict[str, Dict[str, Any]],
            ctx: Dict[str, Any]) -> Dict[str, Any]:
    """``ctx``: view (failing campaign), regression (correlate), baseline (optional: view + diff),
    hunks (changes since the passing baseline), model."""
    gid = group["group_id"]
    members = [failures[i] for i in group["members"]]
    cats = {f["category"] for f in members}
    view = ctx["view"]
    results = view["analysis"].get("results") or []
    reg = ctx.get("regression") or {}
    hyps: Dict[str, Dict[str, Any]] = {}

    def hyp(kind: str, key: str, **kw: Any) -> Dict[str, Any]:
        hid = _hid(gid, kind, key)
        if hid not in hyps:
            hyps[hid] = {"hypothesis_id": hid, "group_id": gid, "kind": kind, "key": key, "supporting": [],
                         "contradicting": [], "tests_supporting": [], "tests_contradicting": [],
                         "historical": [], "source_changes": [], "limitations": [], **kw}
        return hyps[hid]

    if cats <= {"INFRASTRUCTURE"}:
        return {"schema": SCHEMA, "group_id": gid, "status": "NOT_APPLICABLE", "hypotheses": [],
                "reason": "every failure in the group is a tool or environment failure: no RTL diagnosis",
                "members": group["members"]}
    # RTL regions and modules from localisation
    for f in members:
        loc = localizations.get(f["failure_id"]) or {}
        for c in loc.get("candidates") or []:
            kind = "HEADER_DEFINE" if c["kind"] == "define" else "RTL_REGION"
            h = hyp(kind, c["region_id"], module=c.get("module"), path=c["path"],
                    region={"first_line": c["first_line"], "last_line": c["last_line"], "text": c["text"],
                            "text_sha": c["text_sha"], "file_sha256": c["file_sha256"], "kind": c["kind"]},
                    revision=loc.get("revision"), localization_level=c["level"],
                    behavior=f"{c['kind']} at {c['path']}:{c['first_line']}-{c['last_line']} computes the wrong value "
                             f"for {f['check']}")
            for b in c["basis"]:
                if not any(e["kind"] == b["rule"] and e.get("failure") == f["failure_id"] for e in h["supporting"]):
                    h["supporting"].append({**_ev(b["rule"], b["detail"], _prov(f), b["rule"]),
                                            "failure": f["failure_id"]})
                if b["rule"] in ("changed_since_baseline", "changed_header_define"):
                    h["source_changes"].append(b["detail"])
            if f["test"] not in h["tests_supporting"]:
                h["tests_supporting"].append(f["test"])
        for m in (loc.get("modules") or {}).get("declared") or []:
            h = hyp("RTL_MODULE", m, module=m, path=ctx["model"]["index"]["module_file"].get(m),
                    behavior=f"{m} misbehaves somewhere the localisation could not narrow")
            if f["test"] not in h["tests_supporting"]:
                h["tests_supporting"].append(f["test"])
                h["supporting"].append(_ev("declared_module", f"{f['test']} declares {m} and failed ({f['stage']})",
                                           _prov(f), "independent_failing_check"))
            h["limitations"].append("module-level only: no region evidence")
    # several failing checks on independent engines support every RTL hypothesis they share
    engines = {}
    for f in members:
        if f["category"] == "DESIGN":
            engines.setdefault(f["kind"], f)
    for h in hyps.values():
        if h["kind"] in ("RTL_REGION", "HEADER_DEFINE") and len(engines) > 1:
            h["supporting"].append(_ev("independent_failing_check",
                                       f"{len(engines)} engines fail on the same RTL ({sorted(engines)})",
                                       "derived:correlation", "independent_failing_check"))
    # regression status
    for f in members:
        rs = reg.get(f["failure_id"]) or {}
        for h in hyps.values():
            if rs:
                h["historical"].append({"failure": f["failure_id"], **rs})
            if rs.get("status") == "CONFIRMED_REGRESSION" and h["kind"] in ("RTL_REGION", "HEADER_DEFINE") and \
                    h["source_changes"]:
                h["supporting"].append(_ev("regression_confirmed", rs["detail"], _prov(f), "regression_confirmed"))
    # contradictions for RTL hypotheses: passing checks on the same RTL bytes
    digests = {f.get("design_digest") for f in members}
    for r in results:
        if r.get("classification") != "PASS" or r.get("design_digest") not in digests or r.get("role") == "build":
            continue
        tid = ctx.get("owner", {}).get(r["stage"])
        tmods = K.test_modules(ctx["model"], tid) if tid else {}
        mods = set(tmods)
        for h in hyps.values():
            if h["kind"] not in ("RTL_REGION", "RTL_MODULE") or h.get("module") not in mods:
                continue
            declared = tmods.get(h["module"]) != "inferred"
            if r.get("strength") == "exhaustive" and declared and set(r.get("objectives") or []) & \
                    {o for f in members for o in f["objectives"]}:
                w = "strong"
                d = f"{r['stage']} proved the same objective on the same RTL bytes (exhaustive)"
            elif declared:
                w = "weak"
                d = f"{r['stage']} passed on the same RTL ({r.get('strength')}); it may not reach this region"
            else:
                continue
            h["contradicting"].append(_ev("passing_check", d, f"record:{r.get('execution_id')}@{r.get('record_digest')}",
                                          w))
            if tid and tid not in h["tests_contradicting"]:
                h["tests_contradicting"].append(tid)
    # a region unchanged since the passing baseline cannot explain a new failure on its own
    new = any((reg.get(f["failure_id"]) or {}).get("status") in ("CONFIRMED_REGRESSION", "REGRESSION_CANDIDATE")
              for f in members)
    if ctx.get("hunks") is not None:
        for h in hyps.values():
            if h["kind"] == "RTL_REGION" and not h["source_changes"] and new:
                h["contradicting"].append(_ev("unchanged_region", "these bytes equal the passing baseline's, and the "
                                              "failure is new since that baseline", "derived:revdiff", "medium"))
    # competing explanations outside the RTL
    base = ctx.get("baseline") or {}
    tb = hyp("TESTBENCH_OR_REFERENCE", "tb", behavior="the testbench, its reference model or its stimulus is wrong")
    cfg = hyp("CONFIGURATION", "cfg", behavior="the run configuration (defines, parameters) differs from what passed")
    tool = hyp("TOOLCHAIN", "tool", behavior="a tool version or a simulator's semantics changed the outcome")
    nd = hyp("NONDETERMINISM", "nd", behavior="the outcome depends on the seed or varies at an identical setup")
    for f in members:
        p = _prov(f)
        if f["category"] == "VERIFICATION":
            tb["supporting"].append(
                _ev("verification_changed", "; ".join(f["rationale"]), p, "verification_changed"))
            tb["tests_supporting"].append(f["test"])
            if f["subcategory"] == "INCONSISTENT_CONFIGURATION":
                cfg["supporting"].append(_ev("config_differs", "; ".join(f["rationale"]), p, "config_differs"))
        if f["category"] == "INCONCLUSIVE" and any(r.startswith("T7") for r in f["rationale"]):
            tb["supporting"].append(_ev("engines_disagree", "; ".join(f["rationale"]), p, "engines_disagree"))
            for h in hyps.values():
                if h["kind"] in ("RTL_REGION", "RTL_MODULE"):
                    h["contradicting"].append(_ev("engines_disagree", "an exhaustive proof passed on the same RTL",
                                                  p, "strong"))
        rs = reg.get(f["failure_id"]) or {}
        if rs.get("status") == "TOOLCHAIN_ASSOCIATED":
            tool["supporting"].append(_ev("tools_differ", rs["detail"], p, "tools_differ"))
        if rs.get("status") in ("SEED_DEPENDENT", "INTERMITTENT"):
            nd["supporting"].append(_ev("outcome_varies", rs["detail"], p, "outcome_varies"))
    if engines and len({f["kind"] for f in members if f["category"] == "DESIGN"}) > 1:
        tb["contradicting"].append(_ev("independent_references_agree",
                                       f"independent checkers ({sorted(engines)}) each fail on the same RTL; one wrong "
                                       "reference would not explain all of them", "derived:correlation", "strong"))
    if base.get("diff") is not None and not any(f["category"] == "VERIFICATION" for f in members):
        tb["contradicting"].append(_ev("verification_unchanged", "no verification file the tests read changed since "
                                       "the passing baseline", "derived:revdiff", "medium"))
        cfg["contradicting"].append(_ev("config_same", "no configuration difference to the passing baseline was "
                                        "recorded", "derived:triage", "medium"))
    sims = [r for r in results if r.get("kind") in ("verilator_run", "icarus_run") and r.get("design_digest") in digests]
    by_check: Dict[str, set] = {}
    for r in sims:
        by_check.setdefault(r.get("check"), set()).add((r["kind"], r["classification"]))
    for chk, s in by_check.items():
        if {c for _, c in s} >= {"PASS", "FAIL"} and len({k for k, _ in s}) > 1:
            tool["supporting"].append(_ev("simulators_disagree", f"check {chk}: {sorted(s)} on the same RTL",
                                          "derived:day14-conflict", "engines_disagree"))
            tool["limitations"].append("two simulators disagreeing can be 2-state vs 4-state semantics exposing an "
                                       "RTL initialisation defect, not a tool bug")
    for h in hyps.values():
        _score(h)
    ranked = sorted(hyps.values(), key=lambda h: (-h["score"]["points"], h["kind"], h["key"]))
    ranked = [h for h in ranked if h["supporting"] or h["kind"] not in ("NONDETERMINISM", "TOOLCHAIN", "CONFIGURATION")]
    group_ok = not (cats <= {"UNKNOWN", "INCONCLUSIVE"}) or any(h["kind"] == "TESTBENCH_OR_REFERENCE" and
                                                                 h["supporting"] for h in ranked)
    for i, h in enumerate(ranked):
        nxt = ranked[i + 1]["score"]["points"] if i + 1 < len(ranked) else None
        prev = ranked[i - 1]["score"]["points"] if i else None
        unique = (nxt is None or h["score"]["points"] - nxt >= MARGIN) and (prev is None or prev - h["score"]["points"]
                                                                          >= MARGIN)
        h["tier"] = _tier(h, i == 0, unique, group_ok)
        if h["kind"] == "RTL_REGION" and h.get("localization_level") != "EXACT_SOURCE_REFERENCE":
            h["limitations"].append("region found by structural match, not by a tool-reported line")
        h["limitations"].append("score is an uncalibrated ordinal sum; tiers grade evidence, not probability")
        h["recommended_experiment"] = _recommend(h)
    return dict(_summarise(gid, group, ranked), group_ok=group_ok)


def _recommend(h: Dict[str, Any]) -> str:
    return {"RTL_REGION": "REVERT_REGION" if h["source_changes"] else "INDEPENDENT_ENGINE",
            "HEADER_DEFINE": "REVERT_REGION", "RTL_MODULE": "INDEPENDENT_ENGINE",
            "TESTBENCH_OR_REFERENCE": "BASELINE_RTL_CURRENT_TB", "CONFIGURATION": "RERUN_IDENTICAL",
            "TOOLCHAIN": "RERUN_IDENTICAL", "NONDETERMINISM": "RESEED"}[h["kind"]]


def _summarise(gid: str, group: Dict[str, Any], ranked: List[Dict[str, Any]]) -> Dict[str, Any]:
    top = ranked[0] if ranked else None
    status = STATUS[top["tier"]] if top else "UNRESOLVED"
    close = [h["hypothesis_id"] for h in ranked[1:] if top and top["score"]["points"] - h["score"]["points"] < MARGIN
             and h["supporting"]]
    if close and status in ("WEAK", "UNRESOLVED"):
        status = "MULTIPLE_PLAUSIBLE"
    return {"schema": SCHEMA, "group_id": gid, "members": group["members"], "status": status,
            "top": top["hypothesis_id"] if top else None, "competing": close, "hypotheses": ranked,
            "unresolved": [h["hypothesis_id"] for h in ranked if h["tier"] in ("weak", "insufficient_evidence")]}


def apply_experiment(rep: Dict[str, Any], exp: Dict[str, Any]) -> Dict[str, Any]:
    """Fold an executed experiment into the hypotheses and re-tier them.  ``exp`` is experiments.run output."""
    hyps = {h["hypothesis_id"]: h for h in rep["hypotheses"]}
    prov = f"derived:experiment:{exp['experiment_id']}"
    for hid, verdict in (exp.get("verdicts") or {}).items():
        h = hyps.get(hid)
        if not h:
            continue
        if verdict == "supports":
            h["supporting"].append(_ev("experiment", exp["summary"], prov, "experiment_supports"))
            if exp["type"] in ("REVERT_REGION",):
                h["experiment_confirms"] = True
        elif verdict == "weakens":
            h["contradicting"].append(_ev("experiment", exp["summary"], prov, "strong"))
    if exp["type"] == "RERUN_IDENTICAL":
        for h in hyps.values():
            if exp.get("reproduced"):
                h["reproduced"] = True
    for h in hyps.values():
        _score(h)
    ranked = sorted(hyps.values(), key=lambda h: (-h["score"]["points"], h["kind"], h["key"]))
    for i, h in enumerate(ranked):
        nxt = ranked[i + 1]["score"]["points"] if i + 1 < len(ranked) else None
        prev = ranked[i - 1]["score"]["points"] if i else None
        unique = (nxt is None or h["score"]["points"] - nxt >= MARGIN) and (prev is None or prev - h["score"]["points"]
                                                                          >= MARGIN)
        h["tier"] = _tier(h, i == 0, unique, rep.get("group_ok", True))
    out = _summarise(rep["group_id"], {"members": rep["members"]}, ranked)
    out["group_ok"] = rep.get("group_ok", True)
    out["experiments"] = (rep.get("experiments") or []) + [exp["experiment_id"]]
    return out
