# Day 11 evaluation readiness report

> Scope: the evaluation is synthetic, plus an Ibex sample with no passing runs. It is a demo, not validation. There is no sandbox and no project isolation.

## Recovered before any experiment

| Source | What was checked |
|---|---|
| Repository | `main` at `0849ff11`, 918 commits. All 15 local branches are merged. The release-candidate worktree is clean. |
| Days 1–10 outputs | `docs/day7` to `docs/day10`, plus the Day 1–9 coordination folders in the project files. Earlier claims were treated as claims, and each one Day 11 relies on was re-measured. |
| Day 9B research | 17 documents in the project files, `day9b-research/`. Used: the dataset protocol (DS1–DS6), licence checks, the positioning verdicts and Paper 1. |
| Existing benchmark code reused | `ava_graph/bench/run.py` (E3), `campaign/benchmark.py` (E6), `intel/holdout.py` and `validation.py` (E4, E7), `bench/perf9.py` and `perf10.py` (E9), `tests/test_trust_model.py` patterns (E1). Nothing was rewritten. |
| Earlier project conversations | Searched. The "AI chip design platform development" conversation (last updated 2026-12-19) covers the comparator-honesty work: Ibex rounds 1 and 2 passed under pre-registration, round 3 (RVFI) is in setup, and VOE is on hold. It also records that you want the platform built up by addition and rigour, not cut down. The Day 9B research session and the Day 3–10 sessions are this task's own history. A Codegeist judging conversation exists. Forge is out of scope until after Codegeist (X7), and its repo isn't reachable from here. No earlier session holds evaluation scripts that Day 11 doesn't already reuse. |

## What can and cannot be evaluated here

| Capability | Status | Evaluable today? |
|---|---|---|
| Evidence records and trust model | Functional | Yes (E1) |
| Campaign lifecycle (current AVA execution layer) | Functional | Yes, on the fixture runner (E2) |
| Legacy AVA loop (`ava_patched.py`) | Functional, needs Spike and Verilator | **No**: no EDA tools here |
| Verification graph and queries | Functional | Yes (E3) |
| Regression and root cause | Functional on fixtures | Yes, synthetic only (E4) |
| Test selection and planning | Functional on fixtures | Yes, synthetic only (E6) |
| Debugging and patch validation | Functional on fixtures; revert-only proposals | Yes, synthetic only (E7) |
| Forge app | Separate repo on Pavan's laptop | **No** |
| Ibex real-data regression and patches | No passing baseline yet | **No**: waits on round 3 |
| Hardware results | none | **No** |

## Readiness verdict

Ready to evaluate the platform's logic on fixtures. Not ready to evaluate it on real designs: that needs round 3, the #217 round and HWE-Bench, all outside this container.
