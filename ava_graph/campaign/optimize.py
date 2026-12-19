"""Seven test-ordering strategies and a budgeted selection that never drops a mandatory test.

Every strategy returns a full ranking of the candidate tests; ``select`` turns a
ranking into a campaign under a time budget.  Strategies:

``run_all``        every test, in name order
``random``         a seeded shuffle
``dependency``     tests whose latest run read a changed file, then the rest
``historical``     most recorded failures first
``risk_weighted``  highest risk score among the modules a test reads, cheapest first on ties
``recommendation`` the Day 6 ``recommend_tests`` order (mandatory, high, optional)
``combined``       mandatory tier, then recommendation tier, risk, diagnostic value,
                   failure history, then measured cost

Costs are measured medians (``common.cost``).  A test with no measured run has
cost ``None``: it is never assumed cheap.  ``select`` keeps it only when it is
mandatory or the caller allows unmeasured tests, and says so.
"""
from __future__ import annotations

import random as _random
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import common as C

STRATEGIES: Dict[str, Callable[[Dict[str, Any]], List[str]]] = {}
VALUE = {"high": 0, "medium": 1, "low": 2}
TIER = {"mandatory": 0, "high": 1, "optional": 2}


def strategy(name: str):
    def deco(fn):
        STRATEGIES[name] = fn
        return fn
    return deco


def _rest(sel: List[str], tests: Sequence[str]) -> List[str]:
    return list(dict.fromkeys(list(sel) + sorted(t for t in tests if t not in sel)))


@strategy("run_all")
def run_all(ctx: Dict[str, Any]) -> List[str]:
    return sorted(ctx["tests"])


@strategy("random")
def random_order(ctx: Dict[str, Any]) -> List[str]:
    ts = sorted(ctx["tests"])
    _random.Random(ctx.get("seed", 0)).shuffle(ts)
    return ts


def dependency_selected(g, tests: Sequence[str], files: Sequence[str]) -> List[str]:
    """Tests whose latest recorded run read a changed file (as ``intel.selection``, for any test id)."""
    return [t for t in sorted(tests) if set(C.reads(g, t)) & set(files)]


def failure_counts(g, tests: Sequence[str]) -> Dict[str, int]:
    return {t: sum(1 for f in C.runs(g, t) if f["outcome"] == "fail") for t in tests}


@strategy("dependency")
def dependency(ctx: Dict[str, Any]) -> List[str]:
    return _rest(dependency_selected(ctx["g"], ctx["tests"], ctx["files"]), ctx["tests"])


@strategy("historical")
def historical(ctx: Dict[str, Any]) -> List[str]:
    n = failure_counts(ctx["g"], ctx["tests"])
    return sorted(ctx["tests"], key=lambda t: (-n[t], t))


def _risk_of(ctx: Dict[str, Any]) -> Dict[str, int]:
    rk = ctx["risk"]
    out: Dict[str, int] = {}
    for row in rk["modules"]:
        for t in row["impact"]["tests_reading"]:
            out[t] = max(out.get(t, 0), row["score"])
    return out


def _cost_key(ctx: Dict[str, Any], t: str) -> float:
    c = ctx["costs"].get(t, {}).get("seconds")
    return float("inf") if c is None else c


@strategy("risk_weighted")
def risk_weighted(ctx: Dict[str, Any]) -> List[str]:
    r = _risk_of(ctx)
    return sorted(ctx["tests"], key=lambda t: (-r.get(t, 0), _cost_key(ctx, t), t))


@strategy("recommendation")
def recommendation(ctx: Dict[str, Any]) -> List[str]:
    recs = sorted(ctx["recs"]["recommendations"], key=lambda x: (TIER[x["priority"]],
                                                                 VALUE[x["diagnostic_value"]], x["test"]))
    return _rest([x["test"] for x in recs if x["test"] in ctx["tests"]], ctx["tests"])


@strategy("combined")
def combined(ctx: Dict[str, Any]) -> List[str]:
    r = _risk_of(ctx)
    rec = {x["test"]: x for x in ctx["recs"]["recommendations"]}
    fails = failure_counts(ctx["g"], ctx["tests"])
    mand = set(ctx.get("mandatory") or ())

    def key(t: str):
        x = rec.get(t)
        return (0 if t in mand else 1, TIER[x["priority"]] if x else 3, -r.get(t, 0),
                VALUE[x["diagnostic_value"]] if x else 3, -fails.get(t, 0), _cost_key(ctx, t), t)
    return sorted(ctx["tests"], key=key)


def select(ranking: Sequence[str], costs: Dict[str, Dict[str, Any]], budget_s: Optional[float],
           mandatory: Sequence[str] = (), repeats: Optional[Dict[str, int]] = None,
           cutoff: Optional[Sequence[str]] = None, allow_unmeasured: bool = False) -> Dict[str, Any]:
    """Choose tests from ``ranking`` within ``budget_s`` seconds of measured cost.

    ``cutoff`` limits the non-mandatory candidates to a strategy's own selection
    (for example only the recommended tests); ``None`` lets every ranked test fill
    the budget.  Mandatory tests are always selected, even past the budget; then
    the result is marked over budget and ``if_cut_to_budget`` shows which mandatory
    tests a cut would leave unrun.  That cut is a decision for the engineer, never
    applied here."""
    repeats = repeats or {}
    mand = [t for t in ranking if t in set(mandatory)] + [t for t in mandatory if t not in ranking]
    allowed = None if cutoff is None else set(cutoff) | set(mand)

    def c(t: str) -> Optional[float]:
        s = costs.get(t, {}).get("seconds")
        return None if s is None else s * repeats.get(t, 1)

    chosen: List[str] = []
    dropped: List[Dict[str, Any]] = []
    spent, unknown = 0.0, []
    for t in mand:
        chosen.append(t)
        if c(t) is None:
            unknown.append(t)
        else:
            spent += c(t)
    for t in ranking:
        if t in chosen:
            continue
        if allowed is not None and t not in allowed:
            dropped.append({"test": t, "reason": "not selected by this strategy"})
            continue
        if c(t) is None and not allow_unmeasured:
            dropped.append({"test": t, "reason": "no measured cost, so it cannot be shown to fit the budget"})
            continue
        if budget_s is not None and c(t) is not None and spent + c(t) > budget_s + 1e-9:
            dropped.append({"test": t, "reason": f"budget: {c(t):.3f} s would exceed the {budget_s:.3f} s budget "
                                                 f"({spent:.3f} s already planned)"})
            continue
        chosen.append(t)
        if c(t) is None:
            unknown.append(t)
        else:
            spent += c(t)
    mcost = sum(c(t) or 0.0 for t in mand)
    over = budget_s is not None and mcost > budget_s + 1e-9
    out: Dict[str, Any] = {"selected": chosen, "dropped": dropped, "mandatory": mand,
                           "planned_cost_s": round(spent, 4), "budget_s": budget_s,
                           "unmeasured_selected": unknown, "over_budget": over}
    if over:
        fit, cut, acc = [], [], 0.0
        for t in mand:
            if acc + (c(t) or 0.0) <= budget_s + 1e-9:
                fit.append(t)
                acc += c(t) or 0.0
            else:
                cut.append(t)
        out["if_cut_to_budget"] = {"would_run": fit, "would_leave_unrun": cut,
                                   "note": "not applied: leaving a mandatory test unrun is the engineer's decision"}
    return out


def trade_offs(sel: Dict[str, Any], full: Dict[str, Any], ctx: Dict[str, Any]) -> List[str]:
    out = []
    rec = {x["test"]: x for x in ctx["recs"]["recommendations"]}
    left = [d for d in sel["dropped"] if d["reason"].startswith("budget")]
    if left:
        hi = [d["test"] for d in left if rec.get(d["test"], {}).get("priority") == "high"]
        saved = sum((ctx["costs"].get(d["test"], {}).get("seconds") or 0.0) for d in left)
        out.append(f"{len(left)} test(s) left out for the budget, saving {saved:.3f} s measured"
                   + (f"; {len(hi)} of them have an inferred link to the change ({', '.join(hi)})" if hi else ""))
    if sel.get("over_budget_reason"):
        out.append(f"{sel['over_budget_reason']}: {sel['planned_cost_s']:.3f} s planned against {sel['budget_s']:.3f} s")
    elif sel["over_budget"]:
        out.append(f"mandatory tests alone need {sum((ctx['costs'].get(t, {}).get('seconds') or 0) for t in sel['mandatory']):.3f} s, "
                   f"over the {sel['budget_s']:.3f} s budget; all are kept")
    if sel["unmeasured_selected"]:
        out.append("cost unknown for " + ", ".join(sel["unmeasured_selected"]) + "; the duration is a lower bound")
    if not out:
        out.append("everything the strategy ranked fits the budget; nothing is traded off")
    return out
