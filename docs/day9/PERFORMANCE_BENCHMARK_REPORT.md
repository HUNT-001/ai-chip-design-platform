# Performance benchmark report

**Measured** on the machine below with `python -m ava_graph.bench.perf9`. Datasets are synthetic (seeded, marked `synthetic`); the timings are real measurements of this code. Nothing here measures a simulator, Verilator, Spike or hardware.

- Machine (read from `/proc` at run time): 4 vCPU "Intel(R) Xeon(R) Processor", 16 GB RAM, Linux 6.18, Python 3.13.18. A cloud container, not the laptop.
- Raw output: `raw/perf9.json` (full run, 619 s wall, measured before the memo change), `raw/perf9_after_memo.json` (the five ops re-measured after it).
- Latency: median of 21 runs (7 at 8000 executions after the change); p95 is reported only with 20 or more samples.

## API read ops by graph size (median ms; before → after the memo change)
| Op | 500 exec (2.4k nodes) | 2000 exec (9.6k nodes) | 8000 exec (38k nodes, 127k edges) |
|---|---|---|---|
| stats | 0.9 | 2.9 | 28.7 |
| failures (one test) | 0.07 | 0.07 | 0.07 |
| health | 0.02 | 0.02 | 0.02 |
| cluster_failures | 3.2 | 20.1 | 136 |
| regression_events | 27 → 18 | 136 → 112 | 698 → 529 |
| change_impact | 29 → 19 | 145 → 115 | 722 → 556 |
| recommend_tests | 64 → 24 | 284 → 146 | 1601 → 785 |
| assess_risk | 80 → 33 | 427 → 176 | 2458 → 1080 |
| plan_campaign | 185 → 52 | 970 → 317 | 5278 → 1812 |

## The bottleneck, found by profiling before changing anything
cProfile of one `assess_risk` on the 2000-execution graph: 0.86 s, of which 0.72 s in `history.executions_of`, which called `history.facts` **12,244 times for 2,000 executions** (regression events twice, intermittency three times, each recomputing every execution). Fix: `history.memoized(g)` caches facts per graph revision for one request, assessment or plan (commit `877fb79e`). Result at 8000 executions: risk 2.3× faster, planning 2.9×, recommendations 2.0×. Nothing else was optimised.

## Graph storage
| Executions | Build (synthetic) | Snapshot | Save | Load | Python peak (build) | Process RSS after |
|---|---|---|---|---|---|---|
| 500 | 0.41 s | 2.8 MB | 0.04 s | 0.09 s | 13.6 MB | 58 MB |
| 2000 | 1.67 s | 11.1 MB | 0.20 s | 0.43 s | 54.4 MB | 148 MB |
| 8000 | 7.35 s | 44.6 MB | 1.25 s | 3.35 s | 228.5 MB | 448 MB |

## Ingest and validation (real sealed fixture records, artifacts re-hashed)
- `validate` one record: median 0.73 ms, p95 0.82 ms (30 runs).
- Ingest 200 records: 1.82 ms per record into an empty graph, 1.47 ms into a 2000-execution graph (about 550–680 records/s). Re-ingesting a duplicate: 0.73 ms (no write).

## Scheduler overhead (instant runner, so only the scheduler is timed)
| Tasks | Workers | Wall | Per task |
|---|---|---|---|
| 99 | 1 | 0.074 s | 0.75 ms |
| 99 | 4 | 0.123 s | 1.24 ms |
| 495 | 1 | 0.451 s | 0.91 ms |
| 495 | 4 | 1.605 s | 3.24 ms |
More workers are slower here because the tasks do nothing: thread hand-off and the loop's rescans dominate. With real simulator runs (seconds to minutes) this overhead is under 0.1%.

## Audit log
One append or one state read costs 0.23 ms at 100 entries, 2.1 ms at 1000 and 6.7–6.9 ms at 3000, because both read the whole log. Campaigns have tens of entries, so this is not a bottleneck today.

## Concurrency
Throughput did not rise with client threads (8000 executions: `recommend_tests` 0.6 req/s at 1, 4 and 8 threads; `stats` 31–35 req/s). The service holds one lock per request, so one slow `plan_campaign` delays every reader. See `SCALABILITY_ASSESSMENT.md`.

## Reproduce
```
python -m ava_graph.bench.perf9 --out perf9.json --sizes 500 2000 8000 --reps 21 --records 200 --tasks 100 500 --audit 100 1000 3000
```
About 10 minutes on the machine above (one core busy). On the laptop, run it from WSL or PowerShell the same way; expect similar or shorter times.
