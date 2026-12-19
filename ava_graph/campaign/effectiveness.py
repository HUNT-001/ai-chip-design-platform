"""Test effectiveness from recorded evidence, with every gap named.

    evaluate(g, mutation_rows=None)

Per test: recorded runs and verdicts, failures that were source-change
regressions (``history.regression_events`` with cause ``source_change``), failures
with another cause, intermittency, the modules its latest run read, and the
functional coverage its latest run reported.  When benchmark rows are given,
each test's mutation kills (the scenarios in which it failed on the changed
tree) are added.

Code coverage, assertion counts and formal results are not in the graph; they
are listed as gaps, never filled with a number.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..store import GraphStore
from ..intel import history as H
from . import common as C

SCHEMA = "ava-test-effectiveness/1.0"


def evaluate(g: GraphStore, mutation_rows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    regs = H.regression_events(g)
    flaky = H.intermittency(g)
    rd = C.readers(g)
    tests = C.all_tests(g)
    per: Dict[str, Any] = {}
    kills: Dict[str, List[str]] = {t: [] for t in tests}
    scenarios = []
    for r in mutation_rows or []:
        key = f"{r['scenario']}@{r['seed']}"
        if r["files"] or r.get("config"):
            scenarios.append({"scenario": key, "changed": r["files"] + r.get("config", []),
                              "killed_by": r["positives"]})
        for t in r["positives"]:
            kills.setdefault(t, []).append(key)
    for t in tests:
        rs = C.runs(g, t)
        mine = [e for e in regs if e["test"] == t]
        per[t] = {
            "recorded_runs": len(rs), "passes": sum(f["outcome"] == "pass" for f in rs),
            "failures": sum(f["outcome"] == "fail" for f in rs),
            "source_change_regressions": [e["failing"] for e in mine if e["cause"] == "source_change"],
            "other_cause_failures": [{"execution": e["failing"], "cause": e["cause"]} for e in mine
                                     if e["cause"] != "source_change"],
            "intermittent": t in flaky,
            "modules_read": sorted(m for m, ts in rd.items() if t in ts),
            "functional_coverage": C.coverage(g, t),
            "cost": C.cost(g, t),
            "mutation_kills": sorted(kills.get(t, [])) if mutation_rows is not None else None,
        }
    gaps = []
    for m, ts in sorted(rd.items()):
        if not ts:
            gaps.append({"kind": "module_without_test", "module": m})
    for t, v in per.items():
        if v["functional_coverage"] is None:
            gaps.append({"kind": "no_coverage_report", "test": t})
        if mutation_rows is not None and not v["mutation_kills"]:
            gaps.append({"kind": "killed_no_mutant", "test": t,
                         "note": "may mean the scenarios never targeted it, not that it is weak"})
    for s in scenarios:
        if not s["killed_by"]:
            gaps.append({"kind": "change_no_test_detected", "scenario": s["scenario"], "changed": s["changed"]})
    gaps += [{"kind": "not_in_graph", "what": w} for w in
             ("code (line/branch/toggle) coverage", "assertion counts and assertion hits", "formal results")]
    return {"schema": SCHEMA, "tests": per, "mutation_scenarios": scenarios, "gaps": gaps,
            "note": "counts are recorded runs; coverage is what each run reported; nothing is estimated"}
