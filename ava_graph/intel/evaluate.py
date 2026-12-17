"""Measure the Day 6 engines: agreement with the fixture labels, and latency.

    python -m ava_graph.intel.evaluate --out results.json [--sizes 1000 5000 20000]
                                       [--sample day4_sample_graph.json]

What each number is:

* ``labels``: agreement with ``scenarios.LABELS`` on the synthetic fixture
  history.  The labels state what the fixture was built to contain, so these
  are consistency checks of the engines against a known construction.  They
  are not accuracy on real regressions, and there is no real labelled
  regression dataset in this repository to measure that.
* ``latency``: wall-clock time of each engine on (a) the fixture graph, (b) an
  optional real graph (the Day 4 Ibex sample), (c) synthetic graphs from
  ``ava_graph.bench.generator.make`` at the sizes given.  Single process, no
  warm-up beyond one discarded call, median of ``--repeat`` runs.  Machine
  and Python version are recorded with the numbers.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from ..store import GraphStore
from . import clusters as CL
from . import history as H
from . import impact as IM
from . import investigate as I
from . import recommend as R
from . import scenarios as SC


def _time(fn: Callable[[], Any], repeat: int) -> Dict[str, float]:
    fn()
    ts = []
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t) * 1000)
    return {"median_ms": round(statistics.median(ts), 2), "max_ms": round(max(ts), 2), "runs": repeat}


def label_agreement(w: Dict[str, Any]) -> Dict[str, Any]:
    g, L = w["graph"], SC.LABELS
    sha = {k: v[:12] for k, v in w["commits"].items()}
    out: Dict[str, Any] = {}

    rows = ok = 0
    for pair, want in L["compare"].items():
        r = H.compare_campaigns(g, *pair)
        got = {x["test"]: (x["status"], (x.get("cause") or {}).get("cause")) for x in r["tests"]}
        for t, v in want.items():
            rows += 1
            ok += got.get(t) == v
    out["regression_detection"] = {"correct": ok, "of": rows}

    gold = {SC.failure_of(w, k): v for k, v in L["clusters"].items()}
    out["clustering"] = {lvl: {k: v for k, v in CL.pairwise_scores(CL.cluster(g, list(gold), lvl), gold).items()
                               if not k.endswith("_pairs")} for lvl in CL.LEVELS}

    ok, miss = 0, []
    for key, (tier, kind, c) in L["rootcause"].items():
        con = I.investigate(g, SC.failure_of(w, key))["conclusion"]
        got = (con["tier"], con["kind"], con["commit"])
        if got == (tier, kind, sha.get(c) if c else None):
            ok += 1
        else:
            miss.append({"failure": list(key), "got": got})
    out["root_cause_tier"] = {"correct": ok, "of": len(L["rootcause"]), "misses": miss}

    ok = 0
    for path, (d, i) in L["impact"].items():
        r = IM.change_impact(g, files=[path])
        ok += ({t["test"] for t in r["tests"]["direct"]}, {t["test"] for t in r["tests"]["inferred"]}) == (d, i)
    out["impact"] = {"correct": ok, "of": len(L["impact"])}

    ok = 0
    for path, (mand, excl) in L["recommend"].items():
        r = R.recommend_tests(g, files=[path])
        ok += ({x["test"] for x in r["recommendations"] if x["priority"] == "mandatory"} == mand
               and {x["test"] for x in r["excluded"]} == excl)
    out["recommendation"] = {"correct": ok, "of": len(L["recommend"])}
    out["note"] = ("agreement with labels written for a synthetic fixture; a consistency check of the "
                   "engines, not real-world accuracy")
    return out


def latency(g: GraphStore, repeat: int, files: List[str], fid: str, campaigns: List[str]) -> Dict[str, Any]:
    st = g.stats()
    out: Dict[str, Any] = {"nodes": st["nodes"], "edges": st["edges"]}
    if len(campaigns) >= 2:
        out["compare_campaigns"] = _time(lambda: H.compare_campaigns(g, campaigns[0], campaigns[1]), repeat)
    out["regression_events"] = _time(lambda: H.regression_events(g), repeat)
    out["cluster_normalized"] = _time(lambda: CL.cluster(g, None, "normalized"), repeat)
    out["cluster_module_family"] = _time(lambda: CL.cluster(g, None, "module_family"), repeat)
    if fid:
        out["investigate_failure"] = _time(lambda: I.investigate(g, fid), repeat)
    if files:
        out["change_impact"] = _time(lambda: IM.change_impact(g, files=files), repeat)
        out["recommend_tests"] = _time(lambda: R.recommend_tests(g, files=files), repeat)
    return out


def _pick(g: GraphStore) -> Dict[str, Any]:
    camps = sorted(g.nodes[c]["props"]["id"] for c in g.of_kind("Campaign"))
    fails = sorted(g.of_kind("Failure"))
    hdl = sorted(g.nodes[f]["props"]["path"] for f in g.of_kind("SourceFile")
                 if g.nodes[f]["props"].get("hdl") and g.out(f, "FILE_CONTAINS_MODULE"))
    return {"campaigns": camps[:2], "fid": fails[len(fails) // 2] if fails else None,
            "files": hdl[:1]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", nargs="*", type=int, default=[1000, 5000])
    ap.add_argument("--sample", type=Path, default=None, help="a saved real graph, e.g. the Day 4 Ibex sample")
    ap.add_argument("--repeat", type=int, default=5)
    a = ap.parse_args(argv)
    res: Dict[str, Any] = {"machine": {"python": sys.version.split()[0], "platform": platform.platform(),
                                       "processor": platform.processor() or platform.machine()}}
    w = SC.build()
    try:
        res["labels"] = label_agreement(w)
        p = _pick(w["graph"])
        res["latency"] = {"fixture (synthetic)": latency(w["graph"], a.repeat, ["rtl/alu.sv"],
                                                         SC.failure_of(w, ("n3", "t-add", 1)), ["n1", "n2"])}
    finally:
        SC.cleanup(w)
    if a.sample:
        g = GraphStore.load(a.sample)
        p = _pick(g)
        res["latency"][f"real sample ({a.sample.name})"] = latency(g, a.repeat, p["files"], p["fid"],
                                                                   p["campaigns"])
    from ..bench import generator
    for n in a.sizes:
        t = time.perf_counter()
        g = generator.make(n)
        built = round(time.perf_counter() - t, 2)
        p = _pick(g)
        row = latency(g, max(1, a.repeat // 2) if n > 5000 else a.repeat, p["files"], p["fid"], p["campaigns"])
        row["build_seconds"] = built
        res["latency"][f"generator {n} executions (synthetic)"] = row
    Path(a.out).write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    sys.stdout.write(json.dumps(res["labels"], indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
