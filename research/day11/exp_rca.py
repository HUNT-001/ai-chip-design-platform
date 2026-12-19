"""E4/E5: regression detection and root cause: engine vs conventional baselines vs input ablations.

    python -m research.day11.exp_rca --out DIR [--fresh 301-315] [--ood 401-410]

Splits (fixed before the run):

* ``fresh``  holdout histories from ``ava_graph.intel.holdout`` at seeds never
  used before Day 11 (Day 7 used 1-3 and 101-105; Day 8 used 7 and 201-203).
  Same generator, same author as the engine: independent of the development
  seeds, not of the author's assumptions.
* ``ood``    the same generator with a different fault model, swapped in from
  this harness only: the engine was never run on these operators (truncation
  to 8 bits, a right shift of the result, operand replaced by the other
  operand, result forced to 0, one high bit flipped).  This tests whether the
  rules depend on the Day 7 mutation operators.

For every history the truth file goes to ``truth/`` and is read only by the
scorer here.  The engine (``ava_graph/intel/infer.py``) and each baseline
(``research.day11.baselines_rca``) run as separate processes given only the
graph and the opaque request ids.

Methods scored on identical inputs:

engine                 the Day 6/7 engines, unchanged
engine_trust_neutral   the same engines on a copy of the graph in which every
                       execution's trust is replaced by SUPPORTED (pass) or
                       FAILED (otherwise): an ablation of evidence-aware reasoning
engine_no_repro        the same engines on a copy with reproduction edges removed
naive, careful, careful_trust   conventional baselines (see baselines_rca)

Scoring is ``ava_graph.intel.validation.score`` (unchanged), plus per-history
F1 for paired comparisons.
"""
from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ava_graph.intel import holdout as HO
from ava_graph.intel import validation as V
from ava_graph.store import GraphStore

from . import common as C

BASELINES = ["naive", "careful", "careful_trust"]
ENGINES = ["engine", "engine_trust_neutral", "engine_no_repro"]
METHODS = ENGINES + BASELINES


def ood_mutants(expr: str) -> List[str]:
    return [f"({expr}) & 255", f"({expr}) >> 1", "b", "0", f"({expr}) ^ 4096"]


def _seeds(s: str) -> List[int]:
    if not s:
        return []
    if "-" in s:
        a, b = s.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in s.split(",")]


def ablate(src: Path, dst: Path, kind: str) -> Dict[str, int]:
    g = GraphStore.load(src)
    changed = 0
    if kind == "trust_neutral":
        for x in g.of_kind("Execution"):
            p = g.node(x)["props"]
            new = "SUPPORTED" if p.get("outcome") == "pass" else "FAILED"
            if p.get("trust") != new:
                changed += 1
            p["trust"], p["trust_rule"] = new, "ablation: trust neutralised"
    elif kind == "no_repro":
        eids = [k for k, e in g.edges.items() if e["kind"] == "EXECUTION_REPRODUCES_EXECUTION"]
        for eid in eids:
            g._drop_edge(eid)
            changed += 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    g.save(dst)
    return {"changed": changed}


def run_baseline(method: str, graph: Path, req: Path, out: Path) -> float:
    t0 = time.perf_counter()
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "research.day11.baselines_rca", "--graph", str(graph),
                    "--requests", str(req), "--out", str(out), "--method", method],
                   check=True, cwd=str(C.ROOT), capture_output=True, text=True, timeout=600)
    return round(time.perf_counter() - t0, 2)


def f1(cells: Dict[str, int]) -> Optional[float]:
    tp, fp, fn = cells.get("tp", 0), cells.get("fp", 0), cells.get("fn", 0)
    if tp == 0:
        return 0.0 if (fp or fn) else None
    p, r = tp / (tp + fp), tp / (tp + fn)
    return 2 * p * r / (p + r)


def one_seed(seed: int, out: Path, mutants: Optional[Callable]) -> Dict[str, Any]:
    orig = HO._mutants
    if mutants is not None:
        HO._mutants = mutants
    try:
        paths = V.prepare(seed, out)
    finally:
        HO._mutants = orig
    truth = json.loads(paths["truth"].read_text(encoding="utf-8"))
    leak = V.leakage(paths["graphs"], truth)
    res: Dict[str, Any] = {"seed": seed, "leakage": leak, "methods": {},
                           "dataset": {"rows": len(truth["rows"]), "failures": len(truth["failures"]),
                                       "positives": sum(r["regression"] for r in truth["rows"]),
                                       "events": [e["class"] for e in truth["events"]],
                                       "mutations": [e.get("mutated") for e in truth["events"]]}}
    for method in METHODS:
        pred = out / f"pred-{method}" / f"{seed}.json"
        info: Dict[str, Any] = {}
        if method == "engine":
            info = V.infer(paths, pred, V.ROOT)
        elif method.startswith("engine_"):
            kind = method[len("engine_"):]
            g2 = out / f"graphs-{kind}" / f"{seed}.json"
            info = ablate(paths["graphs"], g2, kind)
            info.update(V.infer({**paths, "graphs": g2}, pred, V.ROOT))
        else:
            info = {"seconds": run_baseline(method, paths["graphs"], paths["requests"], pred)}
        s = V.score(truth, json.loads(pred.read_text(encoding="utf-8")))
        res["methods"][method] = {
            "regression": s["regression_detection"], "root_cause": s["root_cause"],
            "confirmed": s["confirmed"], "tiers": s["tiers"],
            "regression_errors": s["regression_errors"], "root_cause_errors": s["root_cause_errors"],
            "seconds": info.get("seconds"), "ablation_changed": info.get("changed")}
    return res


def _pool(per: List[Dict[str, Any]], method: str, key: str) -> Dict[str, int]:
    tot = collections.Counter()
    for p in per:
        tot.update(p["methods"][method][key])
    return dict(tot)


def summarize(per: List[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"histories": len(per), "methods": {}}
    for m in METHODS:
        row = {}
        for key in ("regression", "root_cause"):
            c = _pool(per, m, key)
            tp, fp, tn, fn = (c.get(k, 0) for k in ("tp", "fp", "tn", "fn"))
            row[key] = {"cells": c, "precision": C.rate(tp, tp + fp), "recall": C.rate(tp, tp + fn),
                        "false_positive_rate": C.rate(fp, fp + tn), "f1_pooled": f1(c),
                        "f1_per_history": C.bootstrap_mean([x for x in (f1(p["methods"][m][key]) for p in per)
                                                            if x is not None])}
        conf = _pool(per, m, "confirmed")
        row["confirmed_wrong"] = C.rate(conf.get("wrong", 0), conf.get("wrong", 0) + conf.get("correct", 0))
        row["seconds_median"] = sorted(p["methods"][m]["seconds"] or 0 for p in per)[len(per) // 2] if per else None
        out["methods"][m] = row
    paired = {}
    for other in METHODS[1:]:
        for key in ("regression", "root_cause"):
            d = [(f1(p["methods"]["engine"][key]) or 0) - (f1(p["methods"][other][key]) or 0) for p in per]
            paired[f"engine_minus_{other}:{key}"] = {"mean_diff": C.bootstrap_mean(d), "sign_test": C.sign_test(d)}
    out["paired_f1"] = paired
    out["leakage_markers"] = {p["seed"]: p["leakage"] for p in per if p["leakage"]}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--fresh", default="301-315")
    ap.add_argument("--ood", default="401-410")
    a = ap.parse_args(argv)
    out = Path(a.out)
    t0 = time.perf_counter()
    result: Dict[str, Any] = {"experiment": "E4-regression-rootcause", "category": "synthetic controlled fixture",
                              "revision": C.git_rev(), "environment": C.environment(),
                              "engine_imports": V.engine_imports(), "splits": {}}
    for split, seeds, mut in (("fresh", _seeds(a.fresh), None), ("ood", _seeds(a.ood), ood_mutants)):
        per = []
        for sd in seeds:
            r = one_seed(sd, out / split, mut)
            per.append(r)
            e = r["methods"]["engine"]
            print(f"{split} {sd}: engine reg {e['regression']} rc {e['root_cause']}", flush=True)
        result["splits"][split] = {"seeds": seeds, "summary": summarize(per), "per_seed": per}
    result["seconds"] = round(time.perf_counter() - t0, 1)
    C.write_json(out / "e4_rca.json", result)
    for split, s in result["splits"].items():
        print(f"== {split}")
        for m, row in s["summary"]["methods"].items():
            print(f"{m:22s} reg F1 {row['regression']['f1_pooled']}  P {row['regression']['precision']['rate']}"
                  f" R {row['regression']['recall']['rate']} | rc F1 {row['root_cause']['f1_pooled']}"
                  f" P {row['root_cause']['precision']['rate']} R {row['root_cause']['recall']['rate']}"
                  f" conf-wrong {row['confirmed_wrong']['k']}/{row['confirmed_wrong']['n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
