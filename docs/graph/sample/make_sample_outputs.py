"""Regenerate the query outputs in this folder from a saved graph.

    python docs/graph/sample/make_sample_outputs.py sample_graph.json docs/graph/sample

Run from the repository root. Reads the graph only; writes JSON files.
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from ava_graph.store import GraphStore
from ava_graph import queries as Q, rootcause as R
g = GraphStore.load(Path(sys.argv[1])); out = Path(sys.argv[2])
def dump(name, obj): (out / name).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
def fail_at(test, sha):
    tid = g.find("Test", id=test)
    for x in sorted(g.inn(tid, "EXECUTION_RUNS_TEST")):
        c, _, _ = Q.revision_of(g, x)
        if c and g.nodes[c]["props"]["sha"].startswith(sha):
            fs = Q.failures_of_execution(g, x)
            if fs: return sorted(fs)[0]
    raise SystemExit(f"no failure for {test} at {sha}")
f1 = fail_at("ibex-mut:muldiv:x0_nonzero_not_first", "da660a4f")
dump("trace_muldiv_x0.json", Q.trace_failure_to_rtl(g, f1))
dump("regression_muldiv_x0.json", Q.investigate_regression(g, f1, ("pass", "incomplete")))
dump("rootcause_muldiv_x0.json", R.report(g, f1, ("pass", "incomplete")))
f2 = fail_at("ibex-mut:arith_branch:extra_write", "a67861e0")
dump("regression_arith_extra_write_pass_only.json", Q.investigate_regression(g, f2, ("pass",)))
dump("regression_arith_extra_write.json", Q.investigate_regression(g, f2, ("pass", "incomplete")))
st = {"nodes": len(g.nodes), "edges": len(g.edges), "by_kind": {k: len(v) for k, v in sorted(g._by_kind.items())}}
dump("stats.json", st)
print(f1, f2, st["nodes"], st["edges"])
