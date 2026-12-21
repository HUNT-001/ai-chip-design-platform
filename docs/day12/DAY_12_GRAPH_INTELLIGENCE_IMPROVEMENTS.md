# Graph intelligence improvements, Day 12

> Scope: synthetic graphs from `ava_graph.bench.generator` (seed 4). No real-scale history exists yet.

**What changed.** Derived history (execution facts, per-test execution lists, intermittency, regression events) is computed once per graph revision instead of once per request (ADR-012-1). The graph schema, ingest, entity ids and query semantics are unchanged.

**Why only this.** Day 11 gave strong evidence for one problem (rescanning) and weak evidence for the rest:

| Candidate | Evidence | Day 12 |
|---|---|---|
| Stop rescanning history per request | E9, re-measured here | Done |
| Hybrid SQL/graph storage | E3 (not reproducible here) | Deferred (ADR-012-4) |
| Provenance-aware or inferred-vs-confirmed edges | Edges already carry `strength` (recorded, derived, inferred) and provenance since Day 4 | No change needed |
| Dependency extraction | Holdout fixture has 0 dependency edges, so nothing measures it | Day 13: add dependency edges to the generator first |
| Traversal limits, query planning | No Day 11 finding | None |

**Graph consistency.** The cache is keyed on `GraphStore.revision`, which every write through the store bumps. `tests/test_day12_analysis_index.py` checks that answers equal those from a freshly loaded copy of the graph and that a write is seen by the next request.

**Results.** See `DAY_12_BEFORE_AFTER_BENCHMARKS.md` for perf9 at 500, 2k, 8k and 32k executions on main and on the branch.
