# Architecture optimization report

> Scope: decisions rest on Day 11's synthetic measurements and Day 12's re-measurements on this machine. No real-scale deployment exists.

**Verdict: keep the modular monolith, change one data flow.** Day 11 found one architectural weakness with strong evidence (derived history recomputed on every request) and several open questions with weak evidence. Day 12 fixes the first and records decisions for the rest (`ARCHITECTURE_DECISION_RECORDS_DAY_12.md`).

## The change: derived history is computed once per graph revision

| | |
|---|---|
| Existing design | `ava_graph.intel.history` derived every execution's facts, the intermittency map and every regression event on each request. Day 9 added a memo that lived for one request. `recommend_tests`, `assess_risk`, `change_impact` and `plan_campaign` each rescanned the whole history. |
| Weakness | Cost per request grows with history, and faster than linearly because several ops call each other. |
| Evidence | Day 11 E9: `plan_campaign` 8.6 s and `recommend_tests` 3.3 s at 32k executions; `recommend_tests` throughput 48.6 → 0.3 requests/s from 500 to 32k. Re-measured on main here at 8k: 2.1 s and 1.0 s. |
| Design | A per-graph cache of derived history, keyed on the store's revision plus node and edge counts (`history.derived`). Entries: execution facts, per-test execution lists, the intermittency map and the regression events. Lists and maps are cloned on the way out. `assess_risk` indexes regression steps by file. |
| Benefits | Warm requests stop scaling with history. Answers are unchanged (identical results on a freshly loaded graph and identical Day 11 experiment outputs). |
| Trade-offs | Memory: the cache holds one copy of the derived history per graph. The first request after a write still pays the full cost. Edits made in place, bypassing `GraphStore`, are not seen until `history.invalidate(g)`; nothing in the platform does that. |
| Migration | None for callers. `history.memoized()` stays as a no-op. |
| Validation | Red tests first (`tests/test_day12_analysis_index.py`), the full suite, Day 11 E4/E6/E2/E7 re-runs, and perf9 before and after (`DAY_12_BEFORE_AFTER_BENCHMARKS.md`). |

## The seven questions

| Question | Decision | Why |
|---|---|---|
| Modular monolith vs services | Keep the monolith | No measurement shows a service boundary would help; the bottleneck was repeated computation inside one process. |
| Graph vs relational responsibilities | Keep both as they are; hybrid storage deferred | E3: SQL answers identically and is smaller and faster to load; the graph is faster per in-memory query. A hybrid is plausible but E3 couldn't be reproduced here, and moving storage now risks the release candidate. |
| Event-driven vs request-driven | Keep request-driven | Per-revision caching gives the benefit of incremental facts without an event bus. |
| Sync vs async execution | Keep the scheduler as is | E2: lifecycle correct; queue wait was never measured. |
| Artifact storage and indexing | Unchanged | No Day 11 finding about it. |
| Central vs per-component trust | Keep trust central in `ava_evidence` | All three trust fixes landed in one place, and VOE, the graph ingest and the CLI picked them up without changes. That is the evidence for keeping it central. |
| Shared vs per-component schemas | Unchanged | No Day 11 finding about it. |

## Diagram (data flow after Day 12)

```
records ──> ava_evidence.validate / trust.assess ──> GraphStore (revision bumps on every write)
                    ^  repo base: commit lookup              │
                    │                                        v
           VOE intake, CLI, ingest          history.derived(g)  [per revision]
                                              facts · executions_of · intermittency · regression_events
                                                     │
                     recommend_tests · change_impact · assess_risk · plan_campaign · investigate
```
