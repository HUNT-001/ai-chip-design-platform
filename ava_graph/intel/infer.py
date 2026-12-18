"""Run the analysis engines on a graph file and nothing else.

    python ava_graph/intel/infer.py --graph g.json --requests req.json --out pred.json [--engine-root DIR]

This is the inference side of the Day 7 validation split.  It is started as a
separate process and is given only:

* the graph (what the ingester recorded from the runs), and
* a requests file naming opaque campaign and execution ids to analyse.

It never receives the generator's ground truth, the class of a scenario, the
mutation that was applied or any label.  ``--engine-root`` picks which checkout's
``ava_graph`` package is imported, so the same requests can be answered by the
Day 6 engine (main) and the Day 7 engine (this branch).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", required=True)
    ap.add_argument("--requests", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--engine-root", default=str(Path(__file__).resolve().parents[2]))
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(a.engine_root).resolve()))
    from ava_graph.store import GraphStore
    from ava_graph.intel import history as H
    from ava_graph.intel import investigate as I

    g = GraphStore.load(a.graph)
    req = json.loads(Path(a.requests).read_text(encoding="utf-8"))
    out = {"engine_root": str(Path(a.engine_root).resolve()), "compare": [], "investigate": []}
    for base, new in req.get("compare", []):
        r = H.compare_campaigns(g, base, new)
        out["compare"].append({"base": base, "new": new, "tests": [
            {"test": x["test"], "status": x["status"],
             "cause": (x.get("cause") or {}).get("cause"),
             "regression": bool((x.get("cause") or {}).get("regression"))} for x in r["tests"]]})
    for eid in req.get("investigate", []):
        fid = g.find("Failure", execution=eid, index=0)
        if not fid:
            out["investigate"].append({"execution": eid, "error": "no failure node"})
            continue
        r = I.investigate(g, fid)
        con = r["conclusion"]
        hs = [{"kind": h["kind"], "tier": h["tier"], "why": h["tier_rationale"]} for h in r["hypotheses"]]
        out["investigate"].append({"execution": eid, "failure": fid, "tier": con.get("tier"),
                                   "kind": con.get("kind"), "commit": con.get("commit"),
                                   "gate": r.get("gate"), "hypotheses": hs})
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
