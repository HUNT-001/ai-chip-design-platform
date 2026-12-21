"""Day 12: do the analysis ops give the same answers on main and on the branch?

    cd <checkout> && python <this file> > answers.json      # then diff the two files

Builds the same synthetic graphs (bench.generator, seed 4) at 300 and 2,000
executions, calls each op twice through the API (dropping request ids and
meta), and prints a digest of each answer plus whether the two calls agreed.
assess_risk is also run for each of the first 40 modules.  Identical output
from two checkouts means identical answers.
"""
import sys, os, json, hashlib
sys.path.insert(0, os.getcwd())
from ava_graph.bench import generator as G, perf9
from ava_graph.campaign import risk as RK, planner as P
from ava_graph.intel import recommend as R, history as H, impact as IM
from ava_graph import api
out = {}
for n in (300, 2000):
    g = G.make(n)
    a = perf9.graph_args(g)
    svc = api.GraphService(g, perf9.TOK, rate_per_minute=10**9)
    for op in ("recommend_tests", "change_impact", "assess_risk", "plan_campaign", "regression_events", "cluster_failures", "stats"):
        r1 = svc.handle("r", {"op": op, "args": a[op]}); r2 = svc.handle("r", {"op": op, "args": a[op]})
        for k in ("meta", "request_id"):
            r1.pop(k, None); r2.pop(k, None)
        s1 = json.dumps(r1, sort_keys=True, default=str); s2 = json.dumps(r2, sort_keys=True, default=str)
        out[f"{op}@{n}"] = [hashlib.sha256(s1.encode()).hexdigest()[:16], s1 == s2]
    # every module, risk directly
    mods = sorted(g.nodes[x]["props"]["path"] for x in g.of_kind("Module"))
    out[f"risk_all_modules@{n}"] = hashlib.sha256(json.dumps([RK.assess(g, files=[m]) for m in mods[:40]], sort_keys=True, default=str).encode()).hexdigest()[:16]
print(json.dumps(out, indent=0, sort_keys=True))
