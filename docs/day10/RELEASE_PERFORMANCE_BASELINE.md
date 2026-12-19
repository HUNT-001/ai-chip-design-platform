# Release performance baseline

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Every number below was measured in this repository's code on one machine: a 4-vCPU cloud container ("Intel(R) Xeon(R) Processor", 16 GB RAM, Linux 6.18, Python 3.13.18). Not the laptop. Raw files are in `raw/` here and in `docs/day9/raw/`.

| Kind | Meaning |
|---|---|
| **Measured** | timed here, raw data kept |
| **Synthetic** | measured, but on a synthetic dataset (tinysoc-c, or the generated graphs of `perf9`) |
| **Estimated** | derived from measured numbers, not timed |
| **Untested** | not measured at all |

## Datasets

| Size | Dataset | Executions | Graph | Source |
|---|---|---|---|---|
| Small | tinysoc-c demo project | 94 after one workflow | 398 nodes, 2,926 edges, 1.0 MB snapshot | synthetic, `perf10` |
| Medium | Ibex sample | 480 | 14,289 nodes, 43,372 edges, 15.6 MB snapshot | genuine records (injected trace faults), `perf10` |
| Medium / large | generated graphs | 500 / 2,000 / 8,000 | up to 38k nodes, 127k edges, 44.6 MB | synthetic, `perf9` (Day 9) |

## End-to-end workflow (small, measured, synthetic) — `raw/perf10.json`

| Stage | Seconds |
|---|---|
| project, objective, approval, provenance, evidence | ≤ 0.007 each |
| revision (git) | 0.081 |
| risk | 0.028 |
| plan | 0.013 |
| execute (3 fixture runs, 2 workers) | 0.263 |
| graph ingest (3 records) | 0.135 |
| regression | 0.010 |
| root cause | 0.021 |
| recommend | 0.014 |
| patch proposal | 0.120 |
| patch validation (22 fixture runs, two worktrees) | 3.09 |
| workspace view | 0.089 |
| **whole workflow** | **3.95** |
| demo setup (two projects, 91 runs each, Ibex graph registration) | 22.5 |

The fixture runs take milliseconds; a real simulator run takes seconds to hours, so with real tools the execute and patch-validation stages are dominated by the simulator (**estimated**, not measured).

## Workspace API (measured; in-process WSGI, no network; median of 21 warm calls) — `raw/perf10.json`

| Request | Small (tinysoc-c) | Medium (Ibex sample) |
|---|---|---|
| workspace `view` | 38.4 ms | 4.8 ms |
| workspace `health` (all three projects) | 9.7 ms | — |
| graph `stats` | 0.66 ms | 4.5 ms |
| graph `regression_events` | 3.6 ms | 12.7 ms |
| graph `recommend_tests` | 4.2 ms | — |
| graph `cluster_failures` | — | 7.8 ms |
| first call (loads the graph) | — | 544 ms (stats) |

The tinysoc-c view is slower than the Ibex view because it reads the campaign, patch and reports, which the Ibex project does not have.

**One change made after measuring.** The first measurement (`raw/perf10_before_cache.json`) had `health` at 567 ms and the Ibex `view` at 535 ms: both loaded every graph from disk on every call. The workspace now takes graph stats from its per-project cache, which reloads only when `graph.json` changes. After: 9.7 ms and 4.8 ms. Nothing else was changed for speed.

## Graph and engines at larger sizes (measured, synthetic) — Day 9, `docs/day9/raw/perf9_after_memo.json`

| Op | 500 exec | 2,000 exec | 8,000 exec |
|---|---|---|---|
| graph build | 0.41 s | 1.67 s | 7.35 s |
| snapshot load | 0.09 s | 0.43 s | 3.35 s |
| regression_events | 18 ms | 112 ms | 529 ms |
| recommend_tests | 24 ms | 146 ms | 785 ms |
| assess_risk | 33 ms | 176 ms | 1,080 ms |
| plan_campaign | 52 ms | 317 ms | 1,812 ms |
| RSS after load | 58 MB | 148 MB | 448 MB |

Evidence validation: 0.73 ms per record (p95 0.82 ms). Ingest: 1.5–1.8 ms per record. Scheduler overhead: 0.75–3.2 ms per task. Audit append: 0.23 ms at 100 entries, 6.8 ms at 3,000 (linear in log length).

## Storage (measured)

| Project | graph.json | Whole project directory |
|---|---|---|
| tinysoc-c after one workflow | 1.05 MB | 2.6 MB |
| tinysoc-c-faults after four failure workflows | 1.01 MB | 2.0 MB |
| ibex-sample | 15.6 MB | 15.6 MB |

## Scheduling behaviour (measured)

The adaptive rule added one run of the failing test (3 runs instead of 2). With 2 workers and two tiny tests, measured wall time was 0.23 s against an estimate of 0.07 s: process start-up dominates millisecond fixture runs.

## Untested

Concurrent workspace users; anything over the network; the laptop; graphs above 8,000 executions; real simulator runtimes; Windows performance.

## Reproduce

```bash
python3 -m ava_graph.bench.perf10 --workspace /tmp/ava-perf --out perf10.json --ibex-graph sample_graph.json.gz --reps 21   # about 1 minute
python3 -m ava_graph.bench.perf9 --out perf9.json --sizes 500 2000 8000 --reps 21 --records 200 --tasks 100 500 --audit 100 1000 3000   # about 10 minutes
```
