# AVA independent evaluation (E2)

> Scope: the campaign layer driving a Python stand-in simulator on the synthetic tinysoc-c design. This is a demo, not validation. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

**What "AVA" means here.** It is the campaign execution layer that ships today: `ava_graph.campaign.scheduler` with the fixture runner. The original `ava_patched.py` loop needs Spike and Verilator, which this container doesn't have, so it was not run. Its Day 1 audit findings still stand unretested.

**Command.** `python -m research.day11.exp_ava --out docs/day11/raw --reps 5 --seed 701`, with raw output in `raw/e2_ava.json`. The plan is the Day 8 planner's selection for a change to alu_add, shifter and lsu: 7 mandatory tests.

## Results (5 repetitions per case; expected outcome fixed in code before the run)

| Case | Correct | Observed |
|---|---|---|
| Normal run, 1 worker | 5/5 | COMPLETED, 7 records for 7 planned runs, 0 duplicate ids, audit chain intact |
| Normal run, 2 workers | 5/5 | as above; wall 0.38 s against 0.60 s for 1 worker |
| Runner raises on one task | 5/5 | FAILED; the task retried once (2 attempts, both `error`); its 3 dependants BLOCKED; no pass counted |
| Runner returns a record with no exit status | 5/5 | FAILED after the retry; never a pass |
| Runner returns a record whose digest no longer matches | 5/5 | FAILED; the tampered outcome was not counted |
| Second `run` while the first is running | 5/5 | refused ("campaign is STARTED"); 0 extra executions |
| Process killed mid-campaign, then `recover`, re-approve, run | 5/5 | state after kill STARTED → recover → BLOCKED → COMPLETED; 3 verified records reused, 4 runs executed on resume, 0 duplicates |

All 35 cases matched the expectation. No case left a campaign falsely COMPLETED or counted an unverified verdict.

## Overhead, separated from the tool's own runtime

For a normal run with one worker, 7 runs, medians over 5 repetitions:

| Part | Time | Per run |
|---|---|---|
| Stand-in simulator process (from the records' `duration_s`) | 0.28 s | ~39 ms |
| Evidence capture around each run (record building, hashing, git identity, sealing) | ~0.31 s | ~45 ms |
| Scheduler outside the runner (state log, locking, result writing) | ~0.011 s | **1.5 ms** (95% CI 1.4–1.6 ms) |

Scheduler overhead is negligible. Evidence capture costs about 45 ms per run, which is as much as this toy simulator takes, so about half of the wall time here. Against a real Verilator or Spike run of seconds to minutes it would be under a few percent, but that is an extrapolation and was not measured.

## Not evaluated here

- Duplicate submission of the **same execution id** from two different campaigns. The store refuses a different record under an existing id (seen in E1), but there is no campaign-level test of it.
- Real simulator crashes, timeouts and signal exits on Verilator. Day 9 covered these with injected processes, not a real simulator.
- Concurrency beyond one host. There is no distributed queue to test.
