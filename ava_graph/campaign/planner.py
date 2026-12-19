"""Campaign planning: from an objective to an ordered, explained, unexecuted campaign.

    plan(g, {"kind": "changed_module", "files": [...]}, catalog=..., constraints={"budget_s": 2.0})

Objective kinds: ``changed_module``, ``transitive_dependents``, ``new_regression``
(``test`` = the failing test), ``patch_validation`` (``files`` = the patched files),
``broad_regression``, ``historical_failure_pattern`` (``module`` or ``signature``).
Any kind may carry ``config_changes`` ({test: {...}}).

The plan follows nine recorded steps (``steps``) and returns a manifest whose
state is ``PLANNED``.  Durations are estimates built from *measured* run times;
a test that was never measured has no duration, and the campaign estimate is
then marked a lower bound.  Nothing is executed: ``scheduler`` runs a campaign
only after an engineer approves it.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..store import GraphStore
from ..intel import history as H
from ..intel import recommend as R
from . import common as C
from . import optimize as O
from . import risk as RK

SCHEMA = "ava-campaign-plan/1.0"
KINDS = ("changed_module", "transitive_dependents", "new_regression", "patch_validation",
         "broad_regression", "historical_failure_pattern")
REPRODUCE = 3


class PlanError(ValueError):
    pass


def _seed(v: Any) -> int:
    """The graph keeps seeds as text; a record needs an integer (ava-evidence validation)."""
    try:
        return int(str(v))
    except (TypeError, ValueError):
        return 1


def _toposort(tests: List[str], requires: Dict[str, List[str]]) -> List[List[str]]:
    left, waves, done = set(tests), [], set()
    while left:
        wave = sorted(t for t in left if all(r in done or r not in tests for r in requires.get(t, [])))
        if not wave:
            raise PlanError(f"dependency cycle among {sorted(left)}")
        waves.append(wave)
        done |= set(wave)
        left -= set(wave)
    return waves


def _fix_budget(sel: Dict[str, Any], order: List[str], chosen: set, requires: Dict[str, List[str]],
                costs: Dict[str, Dict[str, Any]], repeats: Dict[str, int], budget: Optional[float]) -> None:
    """Account for prerequisites added after selection, and keep the suggested cut runnable.

    A cut that keeps a test but leaves its prerequisite unrun would only block that
    test, so ``if_cut_to_budget`` keeps a mandatory test only with its prerequisites."""
    def c(t: str) -> float:
        x = costs[t]["seconds"]
        return 0.0 if x is None else x * repeats.get(t, 1)

    sel["planned_cost_s"] = round(sum(c(t) for t in order), 4)
    if budget is not None and sel["planned_cost_s"] > budget + 1e-9 and not sel["over_budget"]:
        sel["over_budget"] = True
        sel["over_budget_reason"] = "declared prerequisites of selected tests push the campaign past the budget"
    if not sel["over_budget"] or budget is None:
        return

    def needs(t: str, seen: set) -> List[str]:
        out: List[str] = []
        for r in requires.get(t, []):
            if r in chosen and r not in seen:
                seen.add(r)
                out += needs(r, seen) + [r]
        return out

    fit: List[str] = []
    cut: List[str] = []
    acc = 0.0
    for t in [x for x in order if x in sel["mandatory"]]:
        if t in fit:
            continue
        group = [r for r in needs(t, set()) if r not in fit] + [t]
        extra = sum(c(x) for x in group)
        if acc + extra <= budget + 1e-9:
            fit += group
            acc += extra
        else:
            cut.append(t)
    sel["if_cut_to_budget"] = {
        "would_run": fit, "would_leave_unrun": cut,
        "note": "not applied: leaving a mandatory test unrun is the engineer's decision; "
                "a kept test keeps its prerequisites"}


def plan(g: GraphStore, objective: Dict[str, Any], catalog: Optional[Dict[str, Any]] = None,
         constraints: Optional[Dict[str, Any]] = None, source_revision: Optional[str] = None,
         strategy: str = "combined") -> Dict[str, Any]:
    """Plan a campaign (see the module docstring); execution facts are memoised for the call."""
    with H.memoized(g):
        return _plan(g, objective, catalog=catalog, constraints=constraints, source_revision=source_revision,
                     strategy=strategy)


def _plan(g: GraphStore, objective: Dict[str, Any], catalog: Optional[Dict[str, Any]] = None,
          constraints: Optional[Dict[str, Any]] = None, source_revision: Optional[str] = None,
          strategy: str = "combined") -> Dict[str, Any]:
    kind = objective.get("kind")
    if kind not in KINDS:
        raise PlanError(f"objective kind must be one of {KINDS}")
    if strategy not in O.STRATEGIES:
        raise PlanError(f"unknown strategy {strategy}")
    catalog = catalog or {"tests": {}, "resources": {}}
    cons = dict(constraints or {})
    budget = cons.get("budget_s")
    cat = catalog.get("tests", {})
    cfg = dict(objective.get("config_changes") or {})
    universe = sorted(set(C.all_tests(g)) | set(cat))
    steps: Dict[str, Any] = {}

    # 1 modules
    files = list(objective.get("files") or [])
    if kind == "new_regression":
        test = objective.get("test")
        if test not in universe:
            raise PlanError(f"no test {test!r} in the graph or catalog")
        evs = [e for e in H.regression_events(g) if e["test"] == test]
        if evs:
            files = sorted(set(files) | set(evs[-1]["repo_files_changed"]))
    rk = RK.assess(g, files=files or None, commit=objective.get("commit"),
                   modules=objective.get("modules") or ([objective["module"]] if objective.get("module") else None),
                   config_changes=cfg)
    steps["1_modules"] = {"files": rk["change"]["files"], "modules": rk["affected_modules"],
                          "unknown_files": rk["change"]["unknown_files"]}

    # 2 tests
    recs = R.recommend_tests(g, files=files or None, commit=objective.get("commit"),
                             modules=objective.get("modules")) if (files or objective.get("commit") or objective.get("modules")) else \
        {"recommendations": [], "excluded": [], "missing": []}
    why: Dict[str, List[str]] = {}
    prio: Dict[str, str] = {}
    repeats: Dict[str, int] = {}

    def want(t: str, p: str, reason: str, n: int = 1):
        if t not in universe:
            return
        why.setdefault(t, []).append(reason)
        if t not in prio or O.TIER.get(p, 3) < O.TIER.get(prio[t], 3):
            prio[t] = p
        repeats[t] = max(repeats.get(t, 1), n)

    for x in recs["recommendations"]:
        if kind == "transitive_dependents" or x["priority"] != "optional" or cons.get("include_baseline_restores"):
            want(x["test"], x["priority"], f"{x['priority']}: {x['why_selected']}", x["repeats"])
    if kind == "transitive_dependents":
        for row in rk["modules"]:
            if row["relation"] == "transitive":
                for t in row["impact"]["tests_reading"]:
                    want(t, "high", f"reads {row['module']}, which instantiates a changed module (heuristic)")
    if kind == "new_regression":
        want(objective["test"], "mandatory", "the failing test: reproduce it before diagnosing", REPRODUCE)
    if kind == "broad_regression":
        for t in universe:
            want(t, "mandatory", "broad regression: every test runs")
    if kind == "historical_failure_pattern":
        mod, sig = objective.get("module"), objective.get("signature")
        ann = C.failures_annotated(g).get(mod, []) if mod else []
        hits = {C._p(g, n)["id"] for a in ann for n in [g.find("Execution", id=a["execution"])] if n}
        for f in H.executions_of(g):
            if (sig and sig in (f["signatures"] or [])) or f["execution"] in hits:
                want(f["test"], "mandatory", f"failed before with this pattern ({f['execution']})")
    for t in sorted(cfg):
        want(t, "mandatory", "its configuration is in the change set")
    if kind in ("patch_validation", "broad_regression"):
        for t, spec in sorted(cat.items()):
            if spec.get("signoff"):
                want(t, "mandatory", "sign-off test in the catalog")
    for t in cons.get("mandatory") or []:
        want(t, "mandatory", "named mandatory in the request")
    steps["2_tests"] = {"candidates": sorted(why), "from_recommendation": len(recs["recommendations"])}

    # 3 history
    flaky = H.intermittency(g)
    hist = {t: {"recorded_runs": len(C.runs(g, t)),
                "failures": sum(1 for f in C.runs(g, t) if f["outcome"] == "fail"),
                "intermittent": t in flaky,
                "latest": (lambda f: f and {"execution": f["execution"], "outcome": f["outcome"],
                                            "trust": f["trust"]})(C.latest(g, t))} for t in universe}
    for t in why:
        if hist[t]["intermittent"]:
            repeats[t] = max(repeats.get(t, 1), R.REPEATS_FOR_INTERMITTENT)
    steps["3_history"] = {t: hist[t] for t in sorted(why)}

    # 4 dependencies (declared in the catalog)
    requires = {t: list(cat.get(t, {}).get("requires") or []) for t in universe}
    added = True
    while added:
        added = False
        for t in list(why):
            for r in requires.get(t, []):
                if r not in why and r in universe:
                    want(r, prio[t] if prio[t] == "mandatory" else "high", f"required before {t} by the catalog")
                    added = True
    steps["4_dependencies"] = {t: requires[t] for t in sorted(why) if requires.get(t)}

    # 5 coverage and risk
    risk_of = {}
    for row in rk["modules"]:
        for t in row["impact"]["tests_reading"]:
            if risk_of.get(t, (0,))[0] < row["score"]:
                risk_of[t] = (row["score"], row["module"], row["level"])
    cov = {t: C.coverage(g, t) for t in why}
    steps["5_coverage_and_risk"] = {"overall_risk": rk["overall"], "assessment": rk["assessment_id"],
                                    "no_coverage_data": sorted(t for t, c in cov.items() if c is None)}

    # 6 cost from measured history
    costs = {t: C.cost(g, t) for t in universe}
    steps["6_cost"] = {t: costs[t] for t in sorted(why)}

    # 7 prioritize
    mandatory = sorted(t for t, p in prio.items() if p == "mandatory")
    ctx = {"g": g, "tests": sorted(why) if strategy == "combined" else universe, "files": rk["change"]["files"],
           "risk": rk, "recs": recs, "costs": costs, "mandatory": mandatory, "seed": cons.get("seed", 0)}
    ranking = O.STRATEGIES[strategy](ctx)
    ranking = [t for t in ranking if t in why] + [t for t in ranking if t not in why]
    steps["7_prioritize"] = {"strategy": strategy, "ranking": ranking}

    # 8 ordered campaign under the budget
    full = O.select(ranking, costs, None, mandatory, repeats, cutoff=sorted(why))
    sel = O.select(ranking, costs, budget, mandatory, repeats, cutoff=sorted(why),
                   allow_unmeasured=cons.get("allow_unmeasured", False))
    chosen = set(sel["selected"])
    for t in list(chosen):  # a selected test brings its declared prerequisites
        for r in requires.get(t, []):
            if r in universe and r not in chosen:
                chosen.add(r)
                sel["selected"].append(r)
                sel["dropped"] = [d for d in sel["dropped"] if d["test"] != r]
    waves = _toposort(sorted(chosen), requires)
    stage = {t: i for i, w in enumerate(waves) for t in w}
    order = sorted(chosen, key=lambda t: (stage[t], ranking.index(t) if t in ranking else 999, t))
    steps["8_order"] = {"stages": waves}
    _fix_budget(sel, order, chosen, requires, costs, repeats, budget)

    # 9 explain
    selected = []
    for t in order:
        rec = next((x for x in recs["recommendations"] if x["test"] == t), None)
        selected.append({
            "test": t, "priority": prio.get(t, "dependency"), "stage": stage[t], "reasons": why.get(t, []),
            "repeats": repeats.get(t, 1), "requires": [r for r in requires.get(t, []) if r in chosen],
            "resources": cat.get(t, {}).get("resources") or {"cpu": 1},
            "runner": cat.get(t, {}).get("runner", "unspecified"),
            "config": cfg.get(t), "seed": _seed(((rec or {}).get("suggested_setup") or {}).get("seed")),
            "cost": costs[t], "estimated_s": (None if costs[t]["seconds"] is None else
                                              round(costs[t]["seconds"] * repeats.get(t, 1), 4)),
            "diagnostic_value": (rec or {}).get("diagnostic_value", "low" if t not in prio or prio[t] != "mandatory" else "medium"),
            "risk": risk_of.get(t) and {"score": risk_of[t][0], "module": risk_of[t][1], "level": risk_of[t][2]},
            "coverage": cov.get(t), "history": hist[t]})
    excluded = [{"test": d["test"], "reason": d["reason"]} for d in sel["dropped"] if d["test"] not in chosen]
    for x in recs.get("excluded", []):
        if x["test"] not in chosen:
            excluded.append({"test": x["test"], "reason": "not affected: " + x["why"]})
    for t in universe:
        if t not in chosen and all(e["test"] != t for e in excluded):
            excluded.append({"test": t, "reason": "no rule links it to the objective"})
    est = [s["estimated_s"] for s in selected]
    unmeasured = [s["test"] for s in selected if s["estimated_s"] is None]
    seq = round(sum(e for e in est if e is not None), 4)
    par = _parallel_estimate(selected, catalog.get("resources") or {}, cons.get("max_parallel", 1))
    order_lv = {"high": 0, "medium": 1, "low": 2}
    campaign_priority = ("critical" if rk["overall"] == "high" and any(s["priority"] == "mandatory" for s in selected)
                         else {"high": "high", "medium": "normal", "low": "low"}[rk["overall"]])
    if kind == "broad_regression":
        campaign_priority = "normal"
    body = {"objective": {**objective, "kind": kind}, "source_revision": source_revision,
            "selected": [s["test"] for s in selected], "repeats": repeats, "graph": C.fingerprint(g),
            "budget": budget, "strategy": strategy}
    steps["9_explain"] = {"selected": len(selected), "excluded": len(excluded)}
    trade = O.trade_offs(sel, full, ctx)
    return {
        "schema": SCHEMA, "campaign_id": "CP-" + C.digest(body)[:12], "state": "PLANNED",
        "objective": {**objective, "kind": kind}, "source_revision": source_revision,
        "target_modules": [m["module"] for m in rk["affected_modules"]],
        "risk": {"assessment_id": rk["assessment_id"], "overall": rk["overall"],
                 "modules": rk["affected_modules"], "missing_information": rk["missing_information"]},
        "selected_tests": selected, "excluded_tests": excluded, "priority": campaign_priority,
        "dependencies": [{"test": s["test"], "requires": s["requires"]} for s in selected if s["requires"]],
        "estimated_duration": {
            "sequential_s": seq, "parallel_s": par["makespan_s"], "lower_bound": bool(unmeasured),
            "unmeasured_tests": unmeasured,
            "basis": "median of measured run times per test x planned repeats; "
                     + ("tests without a measured run add nothing, so this is a lower bound"
                        if unmeasured else "every selected test has a measured run"),
            "measured_duration_s": None, "note": "measured duration is filled in only after execution"},
        "expected_diagnostic_value": {
            "high": [s["test"] for s in selected if s["diagnostic_value"] == "high"],
            "medium": [s["test"] for s in selected if s["diagnostic_value"] == "medium"],
            "low": [s["test"] for s in selected if s["diagnostic_value"] == "low"],
            "meaning": "from the recommendation rules (regressed before here, annotated failures, direct link); "
                       "not a probability"},
        "resource_requirements": {"pool": catalog.get("resources") or {}, "peak": par["peak"],
                                  "per_test": {s["test"]: s["resources"] for s in selected}},
        "execution_constraints": {"approval_required": True, "max_parallel": cons.get("max_parallel", 1),
                                  "runners": sorted({s["runner"] for s in selected}),
                                  "external_execution": "refused without an explicit approval naming it",
                                  "timeout_s": cons.get("timeout_s", 120), "retries_on_error": cons.get("retries", 1),
                                  "retry_policy": "only runs that ended without a verdict are retried; a fail is a result"},
        "evidence_requirements": ["one sealed ava-evidence/1.0 record per run, ingested into the graph",
                                  "clean source tree (dirty=False) at the source revision",
                                  f"{R.REPEATS_FOR_INTERMITTENT} runs for intermittent tests",
                                  "a failing run keeps its bug report; a run with no verdict is retried, never counted"],
        "budget": {"budget_s": budget, "full_plan": {"tests": full["selected"], "cost_s": full["planned_cost_s"]},
                   "within_budget": {"tests": sel["selected"], "cost_s": sel["planned_cost_s"]},
                   "over_budget": sel["over_budget"], "if_cut_to_budget": sel.get("if_cut_to_budget"),
                   "trade_offs": trade},
        "module_readers": {r["module"]: r["impact"]["tests_reading"] for r in rk["modules"]},
        "steps": steps, "executed": False,
        "note": "a plan is not a campaign result: nothing has run"}


def _parallel_estimate(selected: List[Dict[str, Any]], pool: Dict[str, int], max_parallel: int) -> Dict[str, Any]:
    """List-schedule the measured durations on the resource pool (an estimate, not a run)."""
    import heapq
    if any(s["estimated_s"] is None for s in selected):
        known = [s for s in selected if s["estimated_s"] is not None]
    else:
        known = selected
    finish: Dict[str, float] = {}
    running: List[tuple] = []
    free = dict(pool)
    t_now, peak = 0.0, {}
    pending = list(known)
    while pending or running:
        started = False
        for s in list(pending):
            ready = all(r in finish for r in s["requires"] if any(k["test"] == r for k in known))
            need = s["resources"]
            fits = all(free.get(k, 0) >= v for k, v in need.items() if k in pool)
            if ready and fits and len(running) < max(1, max_parallel):
                for k, v in need.items():
                    if k in pool:
                        free[k] -= v
                heapq.heappush(running, (t_now + s["estimated_s"], s["test"]))
                pending.remove(s)
                started = True
                use = {k: pool[k] - free[k] for k in pool}
                peak = {k: max(peak.get(k, 0), use[k]) for k in pool}
        if not started:
            if not running:
                break
            t_now, done = heapq.heappop(running)
            finish[done] = t_now
            for k, v in next(s for s in known if s["test"] == done)["resources"].items():
                if k in pool:
                    free[k] += v
    return {"makespan_s": round(max(finish.values(), default=0.0), 4), "peak": peak}
