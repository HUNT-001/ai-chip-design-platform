"""Post-hoc: score the careful_trust_rtl baseline on the E4 histories already generated.

    python -m research.day11.exp_rca_posthoc --raw docs/day11/raw

Added after the first E4 results showed that careful_trust blamed README-only
commits.  It is a stronger baseline written after seeing results, so it is
reported separately and labelled post hoc.  It reads the same graph and request
files E4 wrote and runs as its own process; truth is read only by the scorer.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ava_graph.intel import validation as V

from . import common as C
from .exp_rca import f1, run_baseline

METHOD = "careful_trust_rtl"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    a = ap.parse_args(argv)
    raw = Path(a.raw)
    e4 = json.loads((raw / "e4_rca.json").read_text(encoding="utf-8"))
    out = {"experiment": "E4-posthoc-baseline", "method": METHOD, "post_hoc": True,
           "revision": C.git_rev(), "splits": {}}
    for split, s in e4["splits"].items():
        per = []
        for sd in s["seeds"]:
            g = raw / split / "graphs" / f"{sd}.json"
            req = raw / split / "requests" / f"{sd}.json"
            pred = raw / split / f"pred-{METHOD}" / f"{sd}.json"
            run_baseline(METHOD, g, req, pred)
            truth = json.loads((raw / split / "truth" / f"{sd}.json").read_text(encoding="utf-8"))
            sc = V.score(truth, json.loads(pred.read_text(encoding="utf-8")))
            eng = next(p for p in s["per_seed"] if p["seed"] == sd)["methods"]["engine"]
            per.append({"seed": sd, "regression": sc["regression_detection"], "root_cause": sc["root_cause"],
                        "regression_errors": sc["regression_errors"], "root_cause_errors": sc["root_cause_errors"],
                        "engine_f1": {k: f1(eng[k]) for k in ("regression", "root_cause")}})
        summ = {}
        for key in ("regression", "root_cause"):
            tot = {}
            for p in per:
                for k, v in p[key].items():
                    tot[k] = tot.get(k, 0) + v
            tp, fp, fn = tot.get("tp", 0), tot.get("fp", 0), tot.get("fn", 0)
            d = [(p["engine_f1"][key] or 0) - (f1(p[key]) or 0) for p in per]
            summ[key] = {"cells": tot, "precision": C.rate(tp, tp + fp), "recall": C.rate(tp, tp + fn),
                         "f1_pooled": f1(tot), "engine_minus_baseline_f1": C.bootstrap_mean(d),
                         "sign_test": C.sign_test(d)}
        errs = {}
        for p in per:
            for x in p["regression_errors"] + p["root_cause_errors"]:
                k = f"{x['class']}:{x['cell']}"
                errs[k] = errs.get(k, 0) + 1
        out["splits"][split] = {"summary": summ, "errors": errs, "per_seed": per}
        print(split, {k: (v["f1_pooled"], v["precision"]["rate"], v["recall"]["rate"]) for k, v in summ.items()}, errs)
    C.write_json(raw / "e4_posthoc_baseline.json", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
