# Day 12 before-and-after benchmarks

> Scope: synthetic graphs from `ava_graph.bench.generator` (seed 4) and synthetic E1 records. Real timings on one machine (4 CPUs, Python 3.13), which is slower than the Day 11 machine, so compare columns here, not with Day 11's numbers. No simulator, Verilator, Spike or hardware.

## 1. Analysis ops: perf9 unchanged, main vs Day 12, same machine, back to back

Command, run in each checkout: `python -m ava_graph.bench.perf9 --out FILE --sizes 500 2000 8000 32000 --reps 21` (Day 11's E9 arguments). Median warm request, ms (21 reps after one untimed call). Raw: `raw/perf9_main.json`, `raw/perf9_day12.json`.

| Op | 8k main | 8k Day 12 | 8k speed-up | 32k main | 32k Day 12 | 32k speed-up |
|---|---|---|---|---|---|---|
| `recommend_tests` | 1,019 | 20.8 | 49× | 5,405 | 96.4 | 56× |
| `plan_campaign` | 2,052 | 154 | 13× | 12,322 | 754 | 16× |
| `assess_risk` | 1,380 | 87.6 | 16× | 8,030 | 486 | 17× |
| `change_impact` | 662 | 12.0 | 55× | 3,791 | 71.7 | 53× |
| `regression_events` | 716 | 5.2 | 139× | 3,447 | 38.7 | 89× |
| `cluster_failures` | 171 | 152 | 1.1× | 810 | 703 | 1.2× (not changed; within noise) |
| `stats`, `failures`, `health` | unchanged | | | | | |

`recommend_tests` throughput with one client: 1.1 → 18.3 requests/s at 8k, 0.2 → 4.3 at 32k. With 8 clients at 8k: 0.9 → 29.6.

**Growth with history.** From 500 to 32k executions (64× more data), warm `recommend_tests` grows 137× on main (39.5 → 5,405 ms) and 91× on Day 12 (1.06 → 96.4 ms). It is still superlinear, because ops still walk the graph for the changed files; it is no longer dominated by recomputing history.

**Memory.** Resident memory after each size: 453 → 471 MB at 8k (+4%), 1,810 → 1,813 MB at 32k.

**Run-to-run variability.** Within one run, Day 12's 8k `recommend_tests` ranges 19.2–26.4 ms and main's 740–1,337 ms (min–max of 21). At 32k some Day 12 maxima are high (`assess_risk` up to 1,975 ms, `plan_campaign` 1,883 ms): those are single slow requests, likely garbage collection at 1.8 GB, and they show in p95. One back-to-back run per side; no repeated runs.

## 2. What the cache does not help: first request and the request after a write

Command, run in each checkout: `python research/day12/exp_first_request.py --out FILE --label NAME` (sizes 500, 2,000, 8,000; 21 warm reps). Raw: `raw/first_request_main.json`, `raw/first_request_day12.json`. At 8k executions, ms:

| Op | First, main | First, Day 12 | After a write, main | After a write, Day 12 |
|---|---|---|---|---|
| `recommend_tests` | 1,141 | 828 | 1,079 | 962 |
| `plan_campaign` | 2,336 | 139 | 1,860 | 904 |
| `assess_risk` | 1,080 | 85 | 1,311 | 630 |
| `regression_events` | 773 | 12 | 561 | 1,044 |

The first request after a change pays for deriving the whole history once, so it is roughly as slow as before for the first op that runs. It is never paid twice: an op that needs history several times (`plan_campaign`) is about 2× faster even right after a write. (In the first-request columns, ops after `recommend_tests` reuse what it derived.) `regression_events` after a write is slower here because it is the op that pays for the whole derivation in that sequence. Incremental updates per write would fix this; it's on the Day 13 list as "later".

## 3. Trust model: E1, before and after

Command: `python -m research.day12.exp_trust12 --out docs/day12/raw --chains 10 --seed0 1101`. Raw: `raw/e1_trust_day12.json` (clean tree). The "main" column is the Day 11 command re-run on main (`raw/day11_rerun_main/e1_trust.json`, identical to Day 11's raw file).

| Metric | Main (Day 11 harness) | Day 12 (Day 11 harness) | Day 12 (Day 12 harness) |
|---|---|---|---|
| False VERIFIED | 20/180 | 0/180 | 0/200 |
| False acceptance | 40/180 | 20/180 | 10/200 |
| Detection | 140/180 | 160/180 | 190/200 |
| False rejection, VERIFIED controls | 0/10 | 10/10 (invalid control) | 0/10 |

The rules are deterministic: every attack gave the same state on all 10 chains, in every run.
