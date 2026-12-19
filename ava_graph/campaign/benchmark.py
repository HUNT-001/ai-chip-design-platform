"""Day 8 benchmark: seven strategies on ten change scenarios with hidden labels.

    python -m ava_graph.campaign.benchmark --out results.json [--seeds 201 202 203]

For each seed a history is generated on the tinysoc-c fixture (``bench``): two
clean campaigns, then three episodes (a shifter regression, an intermittent
multiplier fault, a load/store fault), each restored.  Then each scenario
commits a change and **runs every test on the changed tree** (the multiplier
test eight times).  Those runs are the labels.  They are kept in ``truth`` and
never given to a strategy: a strategy sees only the history graph and the
change (files and configuration).  After scoring, the combined plan of each
scenario is executed for real through the scheduler.

Scenarios: small_change, multi_module, previous_regression, known_root_cause,
new_fault, intermittent, config_only, low_risk, high_impact, incomplete_coverage.

Everything is synthetic: the design, the simulator, the faults and the cost
scale.  The numbers say how these strategies behave on this fixture, nothing
about real designs.  The scenarios were written together with the engines,
so this is a development benchmark with hidden labels, not an independent
validation.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..intel import holdout as HO
from ..intel import recommend as R
from . import bench as B
from . import common as C
from . import effectiveness as E
from . import optimize as O
from . import planner as P
from . import risk as RK
from . import scheduler as S

SEEDS = (201, 202, 203)
DEV_SEED = 7
SCENARIOS = ["small_change", "multi_module", "previous_regression", "known_root_cause", "new_fault",
             "intermittent", "config_only", "low_risk", "high_impact", "incomplete_coverage"]
BUDGETS = (0.25, 0.5)
JITTER_RUNS = 8
RANDOM_SAMPLES = 200
ENGINE = ["common.py", "risk.py", "planner.py", "optimize.py", "adaptive.py", "scheduler.py"]


def _mut(rng: random.Random, expr: str) -> str:
    return rng.choice([x for x in HO._mutants(expr) if HO._differs(expr, x)])


def _campaign(tmp: Path, repo: Path, tag: str, plan: List[tuple]) -> List[tuple]:
    out = []
    for i, (test, opts) in enumerate(plan):
        eid = f"x-{tag}-{test}-{i}"
        out.append(B.run_test(tmp, repo, eid, f"k-{tag}", test, seed=opts.get("seed", 1), config=opts.get("config")))
    return out


def history(seed: int, tmp: Path) -> Dict[str, Any]:
    rng = random.Random(seed)
    repo = B.init_repo(tmp)
    expr = dict(B.EXPR)
    every = [(t, {}) for t in B.NAMES]
    runs = _campaign(tmp, repo, "base1", every) + _campaign(tmp, repo, "base2", every)
    day = 2
    episodes = [("h-shift", {"shifter": _mut(rng, expr["shifter"])}, every),
                ("h-mul", {"mul": "(a * b) & 0xFFFF"}, every + [("t-mul", {})] * 3),
                ("h-lsu", {"lsu": _mut(rng, expr["lsu"])}, every)]
    for tag, mods, plan in episodes:
        day += 1
        B.commit(repo, {f"rtl/{m}.sv": HO.rtl_text(m, e) for m, e in mods.items()}, day, "update")
        runs += _campaign(tmp, repo, tag, plan)
        day += 1
        B.commit(repo, {f"rtl/{m}.sv": HO.rtl_text(m, expr[m]) for m in mods}, day, "update")
        runs += _campaign(tmp, repo, tag + "-r", every)
    return {"repo": repo, "runs": runs, "day": day, "expr": expr, "rng": rng}


def scenario_change(name: str, rng: random.Random, expr: Dict[str, str]) -> Dict[str, Any]:
    f = lambda m, e: {f"rtl/{m}.sv": HO.rtl_text(m, e)}  # noqa: E731
    if name == "small_change":
        return {"files": f("alu_sub", _mut(rng, expr["alu_sub"]))}
    if name == "multi_module":
        return {"files": {**f("alu_and", _mut(rng, expr["alu_and"])), **f("agu", _mut(rng, expr["agu"]))}}
    if name == "previous_regression":
        return {"files": f("shifter", _mut(rng, expr["shifter"]))}
    if name == "known_root_cause":
        return {"files": f("lsu", _mut(rng, expr["lsu"]))}
    if name == "new_fault":
        return {"files": f("csr", _mut(rng, expr["csr"]))}
    if name == "intermittent":
        return {"files": f("mul", "(a * b) & 0xFFFF")}
    if name == "config_only":
        return {"files": {}, "config": {"t-add": {"check_overflow": True}}}
    if name == "low_risk":
        return {"files": {"README.md": f"tinysoc-c\n\nnotes {rng.randint(0, 999)}\n"}}
    if name == "high_impact":
        return {"files": f("decode", _mut(rng, expr["decode"]))}
    if name == "incomplete_coverage":
        return {"files": {"rtl/core.sv": B.core_text().replace("assign y = y_decode;", "assign y = y_decode ^ 1;")}}
    raise ValueError(name)


def label(tmp: Path, repo: Path, name: str, change: Dict[str, Any]) -> Dict[str, Any]:
    """Run every test on the changed tree.  These runs are the hidden labels."""
    out: Dict[str, Any] = {}
    for t in B.NAMES:
        n = JITTER_RUNS if t in B.JITTERED else 1
        rs = []
        for k in range(n):
            rec, _ = B.run_test(tmp, repo, f"truth-{name}-{t}-{k}", f"k-truth-{name}", t,
                                config=(change.get("config") or {}).get(t))
            rs.append({"outcome": rec["execution"]["outcome"], "duration_s": rec["execution"].get("duration_s") or 0.0})
        out[t] = rs
    return out


def _ctx(g, change, costs, recs, rk, mandatory, seed=0):
    return {"g": g, "tests": B.NAMES, "files": sorted(change["files"]), "risk": rk, "recs": recs, "costs": costs,
            "mandatory": mandatory, "seed": seed}


def _score(order: List[str], repeats: Dict[str, int], truth: Dict[str, Any], positives: set,
           srcs: Dict[str, tuple], truth_mods: set, readers: Dict[str, List[str]]) -> Dict[str, Any]:
    t_acc, ttff, detected, cost = 0.0, None, set(), 0.0
    for t in order:
        for k in range(repeats.get(t, 1)):
            r = truth[t][min(k, len(truth[t]) - 1)]
            t_acc += r["duration_s"]
            cost += r["duration_s"]
            if r["outcome"] == "fail" and t in positives:
                detected.add(t)
                if ttff is None:
                    ttff = round(t_acc, 4)
    seen, red = set(), 0
    for t in order:
        red += srcs[t] in seen
        seen.add(srcs[t])
    cov = {m for m in truth_mods if set(readers.get(m, [])) & set(order)}
    return {"selected": len(order), "detected_any": (bool(detected) if positives else None),
            "precision": (len(detected) / len(order) if order and positives else None),
            "recall": (len(detected) / len(positives) if positives else None),
            "cost_s": round(cost, 4), "time_to_first_failure_s": ttff,
            "redundancy": round(red / len(order), 3) if order else None,
            "coverage_retained": (round(len(cov) / len(truth_mods), 3) if truth_mods else None),
            "false_alarm_runs": (len(order) if not positives else None)}


def evaluate_seed(seed: int, execute: bool = True) -> List[Dict[str, Any]]:
    tmp = B.tmpdir("ava-day8-bench-")
    try:
        h = history(seed, tmp)
        repo, rng, expr = h["repo"], h["rng"], h["expr"]
        g = B.ingest(h["runs"], repo)
        costs = {t: C.cost(g, t) for t in B.NAMES}
        full_cost = sum(c["seconds"] or 0.0 for c in costs.values())
        readers = C.readers(g)
        srcs = {t: tuple(C.reads(g, t)) for t in B.NAMES}
        rows = []
        day = h["day"]
        for name in SCENARIOS:
            change = scenario_change(name, rng, expr)
            day += 1
            if change["files"]:
                B.commit(repo, change["files"], day, "update")
            truth = label(tmp, repo, name, change)            # hidden labels
            positives = {t for t, rs in truth.items() if any(r["outcome"] == "fail" for r in rs)}
            truth_mods = {Path(f).stem for f in change["files"] if f.startswith("rtl/")}
            truth_mods |= {m for t in (change.get("config") or {}) for m, ts in readers.items() if t in ts}
            # what the strategies see: the history graph and the change, nothing from ``truth``
            files = sorted(change["files"])
            cfg = change.get("config") or {}
            rk = RK.assess(g, files=files or None, config_changes=cfg)
            recs = R.recommend_tests(g, files=files) if files else {"recommendations": [], "excluded": []}
            plan = P.plan(g, {"kind": "changed_module", "files": files, "config_changes": cfg},
                          catalog=B.CATALOG, constraints={"max_parallel": 2})
            mandatory = [s["test"] for s in plan["selected_tests"] if s["priority"] == "mandatory"]
            ctx = _ctx(g, {"files": files}, costs, recs, rk, mandatory)
            own: Dict[str, Dict[str, Any]] = {}
            rec_rep = {x["test"]: x["repeats"] for x in recs["recommendations"]}
            plan_rep = {s["test"]: s["repeats"] for s in plan["selected_tests"]}
            natural = {
                "run_all": (B.NAMES, {}),
                "dependency": (O.dependency_selected(g, B.NAMES, files), {}),
                "historical": ([t for t in O.STRATEGIES["historical"](ctx) if O.failure_counts(g, [t])[t] > 0], {}),
                "risk_weighted": ([t for t in O.STRATEGIES["risk_weighted"](ctx)
                                   if any(t in r["impact"]["tests_reading"] and r["level"] != "low"
                                          for r in rk["modules"])], {}),
                "recommendation": ([x["test"] for x in sorted(recs["recommendations"], key=lambda x: (
                    O.TIER[x["priority"]], O.VALUE[x["diagnostic_value"]], x["test"])) if x["priority"] != "optional"],
                                   rec_rep),
                "combined": ([s["test"] for s in plan["selected_tests"]], plan_rep),
            }
            for sname, (order, rep) in natural.items():
                own[sname] = _score(list(order), rep, truth, positives, srcs, truth_mods, readers)
            rsamp = []
            for k in range(RANDOM_SAMPLES):
                ordr = O.STRATEGIES["random"]({**ctx, "seed": k})[:len(natural["combined"][0])]
                rsamp.append(_score(ordr, {}, truth, positives, srcs, truth_mods, readers))
            own["random"] = _mean(rsamp)
            own["random"]["note"] = (f"mean of {RANDOM_SAMPLES} seeded shuffles, each the size of the combined "
                                     f"selection")
            at_budget: Dict[str, Dict[str, Any]] = {}
            for frac in BUDGETS:
                b = frac * full_cost
                for sname in O.STRATEGIES:
                    if sname == "random":
                        vals = []
                        for k in range(RANDOM_SAMPLES):
                            rk_ = O.STRATEGIES["random"]({**ctx, "seed": k})
                            sel = O.select(rk_, costs, b, ())["selected"]
                            vals.append(_score(sel, {}, truth, positives, srcs, truth_mods, readers))
                        sc = _mean(vals)
                    else:
                        rk_ = O.STRATEGIES[sname](ctx)
                        rep = plan_rep if sname == "combined" else rec_rep if sname == "recommendation" else {}
                        sel = O.select(rk_, costs, b, (), rep)["selected"]
                        sc = _score(sel, rep, truth, positives, srcs, truth_mods, readers)
                    at_budget.setdefault(f"{int(frac * 100)}%", {})[sname] = {
                        k: sc[k] for k in ("selected", "detected_any", "recall", "cost_s")}
            gap = [r for r in rk["modules"] if "F6" in [f["id"] for f in r["factors"]]]
            row = {"seed": seed, "scenario": name, "files": files, "config": sorted(cfg),
                   "positives": sorted(positives),
                   "positive_fail_rate": {t: round(sum(r["outcome"] == "fail" for r in truth[t]) / len(truth[t]), 3)
                                          for t in positives},
                   "undetectable_change": bool(truth_mods) and not positives,
                   "risk": {"overall": rk["overall"], "modules": rk["affected_modules"],
                            "gap_flagged": [r["module"] for r in gap]},
                   "own_selection": own, "at_budget": at_budget,
                   "plan": {"campaign_id": plan["campaign_id"], "selected": natural["combined"][0],
                            "repeats": plan_rep, "estimated_sequential_s": plan["estimated_duration"]["sequential_s"],
                            "estimated_parallel_s": plan["estimated_duration"]["parallel_s"]}}
            if execute:
                cdir = S.create(tmp / "campaigns", plan)
                S.approve(cdir, "benchmark-harness (fixture execution)")
                st = S.run(cdir, B.make_runner(tmp / "exec", repo), workers=2)
                r = st["results"]
                row["execution"] = {"state": st["state"], "runs": r["runs"], "failing_tests": r["failing_tests"],
                                    "blocked": r["blocked"], "measured_wall_s": r["measured_wall_s"],
                                    "measured_run_sum_s": r["measured_run_sum_s"],
                                    "parallel_efficiency": r["parallel_efficiency"],
                                    "decisions": [{"rule": d["rule"], "key": d["key"],
                                                   "modification": d["modification"]} for d in r["decisions"]],
                                    "audit_chain_ok": st["audit_chain"]["ok"]}
            rows.append(row)
            if change["files"]:
                day += 1
                restore = {}
                for f in change["files"]:
                    if f == "rtl/core.sv":
                        restore[f] = B.core_text()
                    elif f.startswith("rtl/"):
                        restore[f] = HO.rtl_text(Path(f).stem, expr[Path(f).stem])
                    else:
                        restore[f] = "tinysoc-c\n"
                B.commit(repo, restore, day, "update")
        return rows
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def _mean(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = {}
    for k in rows[0]:
        vals = [r[k] for r in rows if isinstance(r[k], (int, float)) and r[k] is not None]
        if any(isinstance(r[k], bool) for r in rows):
            vals = [float(r[k]) for r in rows if r[k] is not None]
        out[k] = round(statistics.mean(vals), 4) if vals else None
    return out


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    names = list(O.STRATEGIES)
    detect = [r for r in rows if r["positives"]]
    summ: Dict[str, Any] = {}
    for s in names:
        own = [r["own_selection"][s] for r in rows]
        dv = [r["own_selection"][s] for r in detect]
        summ[s] = {
            "detection_rate": round(statistics.mean(float(x["detected_any"]) for x in dv), 3),
            "precision": round(statistics.mean(x["precision"] for x in dv if x["precision"] is not None), 3)
            if any(x["precision"] is not None for x in dv) else None,
            "recall": round(statistics.mean(x["recall"] for x in dv), 3),
            "selected": round(statistics.mean(x["selected"] for x in own), 2),
            "cost_s": round(statistics.mean(x["cost_s"] for x in own), 4),
            "time_to_first_failure_s": (round(statistics.mean(x["time_to_first_failure_s"] for x in dv
                                                              if x["time_to_first_failure_s"] is not None), 4)
                                        if any(x["time_to_first_failure_s"] is not None for x in dv) else None),
            "redundancy": round(statistics.mean(x["redundancy"] for x in own if x["redundancy"] is not None), 3),
            "coverage_retained": round(statistics.mean(x["coverage_retained"] for x in own
                                                       if x["coverage_retained"] is not None), 3),
        }
        for b in BUDGETS:
            key = f"{int(b * 100)}%"
            vals = [r["at_budget"][key][s] for r in detect]
            summ[s][f"recall_at_{key}_budget"] = round(statistics.mean(v["recall"] for v in vals), 3)
            summ[s][f"detection_at_{key}_budget"] = round(statistics.mean(float(v["detected_any"]) for v in vals), 3)
    by_scn = {}
    for scn in SCENARIOS:
        rs = [r for r in rows if r["scenario"] == scn]
        by_scn[scn] = {s: {"detected": [r["own_selection"][s]["detected_any"] for r in rs],
                           "selected": [r["own_selection"][s]["selected"] for r in rs]} for s in names}
    ex = [r["execution"] for r in rows if "execution" in r]
    sched = {"campaigns_executed": len(ex), "states": sorted({e["state"] for e in ex}),
             "mean_parallel_efficiency": round(statistics.mean(e["parallel_efficiency"] for e in ex if e["parallel_efficiency"]), 3) if ex else None,
             "audit_chains_ok": all(e["audit_chain_ok"] for e in ex),
             "adaptive_decisions": sum(len(e["decisions"]) for e in ex)}
    return {"strategies": summ, "by_scenario": by_scn, "scheduling": sched}


def effectiveness(seed: int, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Test effectiveness on the history graph of one seed, with that seed's mutation rows."""
    tmp = B.tmpdir("ava-day8-eff-")
    try:
        h = history(seed, tmp)
        g = B.ingest(h["runs"], h["repo"])
        return E.evaluate(g, [r for r in rows if r["seed"] == seed])
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def engine_imports(root: Optional[Path] = None) -> List[str]:
    """Engine files that import the fixture or the benchmark (must be empty: labels stay hidden)."""
    root = root or Path(__file__).parent
    bad = []
    for f in ENGINE:
        text = (root / f).read_text(encoding="utf-8")
        if "import bench" in text or "benchmark" in text.replace("benchmark-harness", "") or " bench as" in text:
            bad.append(f)
    return bad


LIMITS = ["synthetic design, simulator, faults and cost scale; nothing here is a measurement of a real design",
          "the scenarios were written together with the engines: a development benchmark with hidden labels",
          "dependency selection is exact by construction here, because each test reads exactly its own modules",
          "costs are wall-clock times of fixture processes (tens of milliseconds) and include start-up noise",
          "random is the mean of seeded shuffles; it is a baseline, not a claim about any real ordering",
          "the intermittent fault comes from a modelled jitter (operand range from the execution id hash)"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", type=int, nargs="*", default=list(SEEDS))
    ap.add_argument("--no-execute", action="store_true")
    a = ap.parse_args(argv)
    rows = [r for sd in a.seeds for r in evaluate_seed(sd, execute=not a.no_execute)]
    res = {"schema": "ava-campaign-benchmark/1.0", "seeds": a.seeds, "dev_seed": DEV_SEED,
           "scenarios": SCENARIOS, "budgets": [f"{int(b * 100)}% of run-all measured cost" for b in BUDGETS],
           "engine_imports_fixture": engine_imports(), "summary": summarize(rows), "per_scenario": rows,
           "effectiveness": effectiveness(a.seeds[0], rows), "limitations": LIMITS}
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for s, v in res["summary"]["strategies"].items():
        print(f"{s:15s} det={v['detection_rate']:.2f} rec={v['recall']:.2f} sel={v['selected']:5.2f} "
              f"cost={v['cost_s']:.3f}s rec@25%={v['recall_at_25%_budget']:.2f} rec@50%={v['recall_at_50%_budget']:.2f}")
    print("scheduling:", res["summary"]["scheduling"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
