# Day 11 performance and scalability results (E9, E3, E2)

> Scope: timings are real measurements of this code on synthetic graphs in a 4-CPU cloud container. They are a demo, not validation, and no simulator time is included. There is no sandbox and no project isolation.

**Commands.** `python -m research.day11.exp_perf --out docs/day11/raw --sample sample_graph.json.gz` runs the Day 9 and Day 10 harnesses, unchanged, with one size larger than Day 9 (32,000 executions). Raw output is in `raw/e9_perf.json`. The run took 22 minutes, alone on the machine.

## Analysis operations through the API (median ms, 21 reps)

| Executions (nodes) | assess_risk | plan_campaign | recommend_tests | regression_events | change_impact | stats | Python peak |
|---|---|---|---|---|---|---|---|
| 500 (2.4k) | 26 | 44 | 19 | 13 | 14 | 0.8 | 14 MB |
| 2,000 (9.6k) | 138 | 219 | 89 | 76 | 73 | 2.8 | 54 MB |
| 8,000 (38k) | 790 | 1,605 | 639 | 394 | 397 | 13 | 229 MB |
| **32,000 (153k)** | **6,226** | **8,558** | **3,280** | **2,422** | **2,723** | **109** | **1,058 MB** |

At 500, 2,000 and 8,000 executions, Day 11 is 11% to 39% faster than Day 9's figures (`docs/day9/raw/perf9_after_memo.json`). The code is the same, so that difference is machine load between sessions. It is not a speed-up.

## The bottleneck the earlier days didn't reach

- **Analysis cost grows faster than the data.** From 8k to 32k executions (4×), `assess_risk` grows 7.9×, `plan_campaign` 5.3× and `recommend_tests` 5.1×. Each call rescans the whole history.
- **Throughput collapses at that size.** `recommend_tests` serves 48.6 requests/s at 500 executions and 0.3 requests/s at 32k. The service serialises requests, so 4 or 8 client threads add nothing (0.3 requests/s either way).
- **Memory is about 33 KB per execution in Python:** 1.06 GB at 32k. The 50k E3 graph used 369 MB for the store alone, before any analysis.
- **The assumption that broke.** "Recompute the facts from the in-memory graph on every request" is fine up to a few thousand executions. It is not fine for a project that keeps years of nightly regressions; 100k+ executions is ordinary. The fix is incremental or materialised facts, with SQL as the durable store (see E3 and the Day 12 backlog).

## Other paths

| Path | Day 11 | Day 9 / 10 |
|---|---|---|
| Ingest a sealed record | 1.46 ms (684 records/s); 1.49 ms into a 2,000-execution graph | similar |
| Validate one record | 0.76 ms | similar |
| Scheduler, instant runner | 0.70 ms per task, 1 worker; 3.4 ms per task, 4 workers, 495 tasks | Day 9: same shape |
| Scheduler outside the runner, real fixture runs (E2) | 1.5 ms per run | n/a |
| Evidence capture per run (E2) | about 45 ms | n/a |
| Audit log append / state read | 0.23 ms at 100 entries, 2.25 ms at 1,000; it grows linearly because state is read back from the whole log | Day 9: same |
| Demo setup | 24.0 s | Day 10: 22.5 s |
| End-to-end 16-stage workflow | 4.28 s | Day 10: 3.95 s |
| workspace.view, tinysoc-c / Ibex sample | 39.7 ms / 8.3 ms | Day 10: 38.4 / 4.8 ms |
| workspace.health | 9.8 ms | Day 10: 9.7 ms |

## Graph storage at scale (from E3)

At 50k executions (239k nodes, 788k edges), the graph store takes 16.4 s to load against 1.0 s for SQLite, 278 MB on disk against 102 MB, and 369 MB of memory against about 102 MB. Queries are faster on the graph (see `GRAPH_VS_SQL_INDEPENDENT_EVALUATION.md`).

## What was not measured

- Concurrent campaigns sharing one host's workers. The scheduler runs one campaign per call, and no multi-campaign test exists.
- Queue wait time. There is no queue; the scheduler is called directly.
- CPU time per op. perf9 records only total process CPU (in the raw file), not per op.
- Anything on Pavan's laptop.
