"""Risk-aware test selection: the smallest defensible campaign, with every choice recorded.

    plan = select(model, impact, risk, constraints={"budget_s": 60, "tools": {...}})

Order of work:

1. **Mandatory tests** (rules ``M*``), from policy and the change; nothing later
   removes them.  If they do not fit the budget the plan is ``BLOCKED`` and the
   cut that would fit is shown, never applied.
2. **Risk-prioritised optional tests** (rules ``S*``): tests linked to an affected
   module or exposed objective, ranked by the risk of what they reach, how strong
   the link is, history, and what they add that the campaign does not already
   have.  A test that adds no new (objective, module) pair and no independent
   engine is excluded as redundant.
3. **Budget**: the Day 8 ``campaign.optimize.select`` fits the ranking into the
   budget; it never drops a mandatory test.
4. **Explanations**: one decision record per test (selected or excluded), with
   the rule, the input facts, the evidence, and the alternatives considered.

A full-regression plan (every runnable test) is always built next to the
optimised one, so the two can be compared.  Module-targeted selection is
described as such: without measured coverage it is not coverage closure.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from typing import Any, Dict, List, Optional, Set, Tuple

from ..campaign import optimize as O
from . import knowledge as K

SCHEMA = "ava-vplan/1.0"
RULES = {
    "M1": "policy.always_run",
    "M2": "release gate (policy.release_gate with constraints.release)",
    "M3": "named mandatory in the request",
    "M4": "required objective exposed by the change: its strongest verifying test (one per independence group if critical)",
    "M5": "test declared (or measured) to exercise a directly changed module",
    "M6": "change-class rule (policy.class_rules) for a class present in the change",
    "M7": "unknown impact: policy.unknown_impact = full_regression",
    "M8": "prerequisite of a mandatory test",
    "M9": "its own definition or a verification file it reads changed",
    "S1": "linked to an affected module or exposed objective; ranked by risk and marginal contribution",
    "S2": "adds an independent engine (formal vs simulation) for a high-risk module",
    "X1": "no rule links it to the change; earlier evidence applies if its cache identity still matches",
    "X2": "redundant: adds no objective, module or engine the campaign lacks",
    "X3": "left out by the budget (Day 8 select)",
    "X4": "a required tool is not available here",
    "X5": "linked only by an inferred rule to a potentially affected module and below the risk threshold",
}
BAND_W = {"direct": 3, "indirect": 2, "unknown": 2, "potential": 1}
BASIS_W = {"measured_coverage": 4, "recorded_execution": 3, "declared": 3, "historical_failure": 2, "inferred": 1}


def digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def costs(model: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Per test: the median of recorded durations; else the catalog hint (marked estimated); else None."""
    hs = K.history_stats(model)
    out = {}
    for tid, t in model["tests"].items():
        ds = hs[tid]["durations"]
        if ds:
            out[tid] = {"seconds": round(statistics.median(ds), 4), "basis": f"median of {len(ds)} recorded run(s)"}
        elif isinstance(t.get("cost_hint_s"), (int, float)):
            out[tid] = {"seconds": float(t["cost_hint_s"]), "basis": "catalog hint (estimated, never measured)"}
        else:
            out[tid] = {"seconds": None, "basis": "unmeasured"}
    return out


def _engine(t: Dict[str, Any]) -> str:
    return "formal" if t.get("kind") == "formal" else "simulation"


def _closure(tids: Set[str], tests: Dict[str, Any]) -> Set[str]:
    out, stack = set(tids), list(tids)
    while stack:
        for r in tests[stack.pop()].get("requires") or []:
            if r not in out:
                out.add(r)
                stack.append(r)
    return out


def select(model: Dict[str, Any], imp: Dict[str, Any], rk: Dict[str, Any],
           constraints: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cons = dict(constraints or {})
    tests = model["tests"]
    pol = model.get("policy") or {}
    budget = cons.get("budget_s")
    tools = cons.get("tools")            # {tool: version or None}; None = assume available
    cost = cons.get("costs") or costs(model)
    ot = K.objective_tests(model)
    om = K.objective_modules(model)
    bands = imp["bands"]
    reasons: Dict[str, List[Dict[str, Any]]] = {}

    def why(t: str, rule: str, detail: str, facts: Optional[Dict[str, Any]] = None) -> None:
        reasons.setdefault(t, []).append({"rule": rule, "meaning": RULES[rule], "detail": detail,
                                          "facts": facts or {}})

    unavailable = {}
    for tid, t in tests.items():
        miss = [x for x in t.get("tools") or [] if tools is not None and not tools.get(x)]
        if miss:
            unavailable[tid] = miss

    # 1 mandatory
    mand: Set[str] = set()
    for tid in pol.get("always_run") or []:
        mand.add(tid)
        why(tid, "M1", "the policy runs it on every change")
    if cons.get("release"):
        for tid in pol.get("release_gate") or []:
            mand.add(tid)
            why(tid, "M2", "release-gating test")
    for tid in cons.get("mandatory") or []:
        if tid in tests:
            mand.add(tid)
            why(tid, "M3", "named in the request")
    required = set(pol.get("required_objectives") or [])
    for oid, o in imp["objectives"].items():
        if oid not in required or o["exposure"] == "potential":
            continue
        vt = {t: b for t, b in ot.get(oid, {}).items() if b != "inferred"}
        if not vt:
            continue
        crit = model["objectives"][oid].get("criticality") == "critical"

        def best(ts):
            return min(ts, key=lambda t: (K.BASIS_RANK[vt[t]], cost[t]["seconds"] if cost[t]["seconds"] is not None
                                          else float("inf"), t))
        if crit:   # one strongest test per independence group (tests sharing a testbench only correlate)
            groups: Dict[str, List[str]] = {}
            for t in vt:
                groups.setdefault(tests[t].get("independence_group") or t, []).append(t)
            pick = sorted(best(ts) for ts in groups.values())
        else:
            pick = [best(list(vt))]
        for t in pick:
            mand.add(t)
            why(t, "M4", f"required objective {oid} is exposed ({o['exposure']}); basis {vt[t]}",
                {"objective": oid, "exposure": o["exposure"], "critical": crit})
    direct = {r["module"] for r in imp["modules"]["direct"]}
    for tid in tests:
        for m, b in K.test_modules(model, tid, "historical_failure").items():
            if m in direct and b in ("measured_coverage", "declared"):
                mand.add(tid)
                why(tid, "M5", f"linked to changed module {m} ({b})", {"module": m, "basis": b})
                break
    classes = set(imp["summary"]["classes"])
    for cls, rule in sorted((pol.get("class_rules") or {}).items()):
        if cls in classes:
            for tid, t in tests.items():
                if set(rule.get("tags") or []) & set(t.get("tags") or []) or tid in (rule.get("tests") or []):
                    mand.add(tid)
                    why(tid, "M6", f"change class {cls} requires {rule}", {"class": cls})
    if imp["global_unknown"] or (imp["modules"]["unknown"] and pol.get("unknown_impact") == "full_regression"):
        if pol.get("unknown_impact", "full_regression") == "full_regression":
            for tid in tests:
                mand.add(tid)
                why(tid, "M7", "impact is unknown for part of the design", {"unknown": imp["uncertainty"][:5]})
    vfiles = {f["path"] for f in imp["files"] if f["category"] == "verification_only"}
    for tid, t in tests.items():
        reads = set()
        for st in t["stages"]:
            a = st.get("args") or {}
            reads |= set(a.get("sources") or [])
            if a.get("test_dir"):
                reads |= {p for p in vfiles if p.startswith(a["test_dir"].rstrip("/") + "/")}
        hit = sorted(reads & vfiles)
        if hit:
            mand.add(tid)
            why(tid, "M9", "verification input changed: " + ", ".join(hit), {"files": hit})
        if tid in (cons.get("changed_definitions") or []):
            mand.add(tid)
            why(tid, "M9", "its catalog definition changed")
    for t in sorted(_closure(mand, tests) - mand):
        why(t, "M8", "prerequisite of a mandatory test")
    mand = _closure(mand, tests)

    # 2 risk-prioritised optional
    trisk = rk["tests"]
    covered: Set[Tuple[str, str]] = set()        # (objective|module, id)
    engines: Dict[str, Set[str]] = {}            # module -> engines already in the campaign

    def contributes(tid: str) -> Tuple[Set[Tuple[str, str]], Set[str]]:
        mods = {m for m, b in K.test_modules(model, tid).items() if bands.get(m) in BAND_W}
        objs = {o for o in imp["objectives"] if tid in ot.get(o, {})}
        pairs = {("module", m) for m in mods} | {("objective", o) for o in objs}
        return pairs, mods

    for t in sorted(mand):
        pairs, mods = contributes(t)
        covered |= pairs
        for m in mods:
            engines.setdefault(m, set()).add(_engine(tests[t]))
    cands = [t for t in imp["tests"] if t not in mand]
    hs = K.history_stats(model)

    def score(t: str) -> float:
        links = K.test_modules(model, t)
        best = 0.0
        for m, b in links.items():
            if bands.get(m) in BAND_W:
                best = max(best, BAND_W[bands[m]] * BASIS_W[b])
        r = (trisk.get(t) or {}).get("score", 0)
        new = len(contributes(t)[0] - covered)
        return best + r + 2 * new + min(2, hs[t]["fails"])

    order: List[str] = []
    left = list(cands)
    redundant: Dict[str, str] = {}
    lowlink: Dict[str, str] = {}
    thr = cons.get("potential_threshold", 3)
    while left:
        left.sort(key=lambda t: (-score(t), cost[t]["seconds"] if cost[t]["seconds"] is not None else 1e9, t))
        t = left.pop(0)
        pairs, mods = contributes(t)
        links = K.test_modules(model, t)
        only_potential = all(bands.get(m) == "potential" and links[m] == "inferred" for m in mods) and mods
        if only_potential and (trisk.get(t) or {}).get("score", 0) < thr and not (pairs - covered):
            lowlink[t] = "inferred link to potentially affected modules only"
            continue
        new = pairs - covered
        eng = _engine(tests[t])
        high_mods = [m for m in mods if (next((r for r in rk["modules"] if r["module"] == m), {}) or {}).get(
            "level") == "high"]
        new_engine = [m for m in high_mods if eng not in engines.get(m, set())]
        if not new and not new_engine:
            have = sorted(x for x in mand | set(order) if contributes(x)[0] & pairs)
            redundant[t] = "everything it reaches is already reached by " + ", ".join(have[:4])
            continue
        order.append(t)
        if new:
            why(t, "S1", f"adds {', '.join(f'{k} {v}' for k, v in sorted(new))}; risk "
                         f"{(trisk.get(t) or {}).get('level', 'n/a')}", {"adds": sorted(new)})
        if new_engine:
            why(t, "S2", f"adds the {eng} engine for high-risk {', '.join(new_engine)}", {"modules": new_engine})
        covered |= pairs
        for m in mods:
            engines.setdefault(m, set()).add(eng)
        for r in tests[t].get("requires") or []:
            if r not in mand and r not in order:
                order.insert(order.index(t), r)
                why(r, "M8", f"prerequisite of selected {t}")

    # 3 budget (Day 8 select): unavailable tests cannot run; mandatory ones block the plan
    runnable_mand = [t for t in sorted(mand) if t not in unavailable]
    ranking = runnable_mand + [t for t in order if t not in unavailable]
    sel = O.select(ranking, cost, budget, runnable_mand, cutoff=ranking, allow_unmeasured=True)
    chosen = list(dict.fromkeys(sel["selected"]))
    dropped_budget = {d["test"]: d["reason"] for d in sel["dropped"] if d["reason"].startswith("budget")}
    blocked_unavail = sorted(t for t in mand if t in unavailable)
    status = "READY"
    status_reasons = []
    if sel["over_budget"]:
        status = "BLOCKED"
        status_reasons.append("mandatory tests do not fit the budget; nothing mandatory was removed")
    if blocked_unavail:
        status = "BLOCKED"
        status_reasons.append("mandatory tests need unavailable tools: " +
                              ", ".join(f"{t} ({', '.join(unavailable[t])})" for t in blocked_unavail))

    # 4 explanations
    decisions = []
    for tid in sorted(tests):
        t = tests[tid]
        rs = reasons.get(tid, [])
        if tid in chosen:
            dec = "selected_mandatory" if tid in mand else "selected_risk"
        elif tid in unavailable:
            dec = "excluded"
            rs = rs + [{"rule": "X4", "meaning": RULES["X4"], "detail": "missing: " + ", ".join(unavailable[tid]),
                        "facts": {"mandatory": tid in mand}}]
        elif tid in dropped_budget:
            dec = "excluded"
            rs = rs + [{"rule": "X3", "meaning": RULES["X3"], "detail": dropped_budget[tid], "facts": {}}]
        elif tid in redundant:
            dec = "excluded"
            rs = [{"rule": "X2", "meaning": RULES["X2"], "detail": redundant[tid], "facts": {}}]
        elif tid in lowlink:
            dec = "excluded"
            rs = [{"rule": "X5", "meaning": RULES["X5"], "detail": lowlink[tid], "facts": {}}]
        else:
            dec = "excluded"
            rs = [{"rule": "X1", "meaning": RULES["X1"],
                   "detail": "it reaches no affected module and verifies no exposed objective", "facts": {}}]
        links = K.test_modules(model, tid)
        alts = sorted({x for m in links if bands.get(m) in BAND_W
                       for x in K.module_tests(model).get(m, {}) if x != tid})[:6]
        decisions.append({
            "test": tid, "decision": dec, "mandatory": tid in mand, "rules": [r["rule"] for r in rs],
            "reasons": rs,
            "input_facts": {"modules": {m: {"basis": b, "band": bands.get(m, "unaffected")} for m, b in links.items()},
                            "objectives": sorted(o for o in imp["objectives"] if tid in ot.get(o, {})),
                            "risk": trisk.get(tid), "cost": cost[tid], "tools": t.get("tools") or [],
                            "history": {k: hs[tid][k] for k in ("runs", "fails", "flaky")}},
            "alternatives_considered": alts,
            "evidence_refs": sorted({r.get("execution") for r in model["relations"]
                                     if r["src"] == tid and r.get("execution")})[:5]})

    def objcov(sel_tests: List[str]) -> Dict[str, Any]:
        out = {}
        for oid, o in imp["objectives"].items():
            vt = {t: b for t, b in ot.get(oid, {}).items() if t in sel_tests}
            out[oid] = {"exposure": o["exposure"], "criticality": o["criticality"], "tests": vt,
                        "status": "addressed" if any(b != "inferred" for b in vt.values()) else
                        "inferred_only" if vt else "unresolved"}
        return out

    def modcov(sel_tests: List[str]) -> Dict[str, Any]:
        out = {}
        for m, b in bands.items():
            if b not in BAND_W:
                continue
            lk = {t: K.test_modules(model, t).get(m) for t in sel_tests if K.test_modules(model, t).get(m)}
            out[m] = {"band": b, "tests": lk, "status": "targeted" if any(v != "inferred" for v in lk.values())
                      else "inferred_only" if lk else "untested"}
        return out

    def est(sel_tests: List[str]) -> Dict[str, Any]:
        known = [cost[t]["seconds"] for t in sel_tests if cost[t]["seconds"] is not None]
        unk = [t for t in sel_tests if cost[t]["seconds"] is None]
        hinted = [t for t in sel_tests if cost[t]["basis"].startswith("catalog hint")]
        return {"sequential_s": round(sum(known), 3), "lower_bound": bool(unk), "unmeasured": unk,
                "from_hints": hinted, "kind": "estimate", "actual_s": None}

    full = [t for t in sorted(tests) if t not in unavailable]
    oc = objcov(chosen)
    total_risk = sum(r["score"] for r in rk["modules"]) or 0
    reached = {m for m, v in modcov(chosen).items() if v["status"] == "targeted"}
    reduction = sum(r["score"] for r in rk["modules"] if r["module"] in reached)
    body = {"target": imp["target"], "base": imp["base"], "selected": chosen, "budget": budget}
    return {
        "schema": SCHEMA, "plan_id": "VP-" + digest(body)[:12], "status": status, "status_reasons": status_reasons,
        "base": imp["base"], "target": imp["target"],
        "selected": chosen, "mandatory": sorted(mand), "optional": [t for t in chosen if t not in mand],
        "excluded": [d["test"] for d in decisions if d["decision"] == "excluded"],
        "decisions": decisions,
        "objective_coverage": oc,
        "unresolved_objectives": sorted(o for o, v in oc.items() if v["status"] != "addressed"),
        "module_coverage": modcov(chosen),
        "coverage_semantics": "module-targeted: tests are linked to modules by the listed bases; this is not "
                              "measured coverage closure unless a link's basis is measured_coverage",
        "estimate": est(chosen),
        "budget": {"budget_s": budget, "over_budget": sel["over_budget"], "if_cut_to_budget": sel.get("if_cut_to_budget"),
                   "planned_cost_s": sel["planned_cost_s"]},
        "tools_unavailable": unavailable,
        "expected_risk_reduction": {"reached_risk_points": reduction, "total_risk_points": total_risk,
                                    "share": round(reduction / total_risk, 3) if total_risk else None,
                                    "meaning": "share of module risk points that have at least one selected test "
                                               "linked by a declared or stronger basis; a heuristic, not a probability"},
        "full_regression": {"selected": full, "estimate": est(full), "objective_coverage": objcov(full),
                            "unavailable": sorted(unavailable)},
        "reduction": {"tests": f"{len(chosen)}/{len(full)}",
                      "test_ratio": round(1 - len(chosen) / len(full), 3) if full else 0.0},
        "expansion_triggers": ["a selected test fails: add tests linked to the same modules and objectives (A3+)",
                               "a test ends without a verdict: retry once, never count it",
                               "contradictory results on one check: add an independent engine",
                               "a reused result fails revalidation: run it"],
        "rules": RULES, "executed": False,
        "note": "a plan is not a result: nothing has run",
    }
