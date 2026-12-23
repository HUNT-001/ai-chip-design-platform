# Day 16 root-cause evaluation

Dataset: the 19 synthetic scenarios of `DAY_16_FAULT_INJECTION_RESULTS.md`, real tool executions. No historical or public-project failures (Ibex and #217 need the laptop). Ground truth: the scenario's own diff, read by the scorer only after the engine finishes (`fault_lines`). Numbers are counts over named scenarios; 19 cases are too few for rates with confidence intervals.

## Localization (`raw/metrics.json` -> `localisation`)

Scored where the fault is an RTL change with a known region: S01-S08, S12, S16, S19 (11 scenarios).

| Measure | Result |
|---|---|
| Top-1 region contains a fault line | 11 / 11 |
| Top-3 | 11 / 11 |
| Decoy region ranked first (S02-S04) | 0 / 3 |

In S02-S04 the decoy region was also restored as an experiment and the failing tests stayed failing ("still failing" in the experiment summaries), which is what kept it out of first place.

## Diagnosis quality

| Measure | Result | Where |
|---|---|---|
| Triage category matches expectation | 16 / 16 scenarios that state one | `metrics.json` `triage` |
| Unsupported strong diagnoses (CONFIRMED / STRONGLY_SUPPORTED on a wrong region) | 0 | `unsupported_strong_diagnoses` |
| Correct abstention where expected (S08, S11, S12 second group) | 3 / 3 | WEAK / MULTIPLE_PLAUSIBLE, no repair |
| Testbench defect not blamed on RTL (S09) | yes | top hypothesis TESTBENCH_OR_REFERENCE, NO_RTL_REPAIR |
| Tool failure not blamed on RTL (S10) | yes, after the fix in 9102b20 | NOT_APPLICABLE |
| Unreproduced failure not diagnosed as RTL (S17) | yes | INCONCLUSIVE, NO_RTL_REPAIR |

Root-cause precision on strong diagnoses: every CONFIRMED or STRONGLY_SUPPORTED region diagnosis matched the fault region (0 false attributions). Recall: S08 and S11 were faults the system did not diagnose strongly; it abstained instead of guessing.

## Comparison with the earlier methods

From `raw/baseline_comparison.json` (computed after the runs from the scenario repos and candidate diffs):

| Method | What it names | S02-S04 (fault + decoy in mc_alu) | S08 (two modules) |
|---|---|---|---|
| Day 15 change impact | changed module | `mc_alu`: right module, cannot tell fault from decoy | `mc_alu`, `mc_top` |
| Day 6 `investigate` | cause class (commit / config / environment / intermittent) | not runnable: needs Day 4 `Failure` nodes, gap G1 | same |
| Day 16 | region, confirmed by restoring it | fault region top-1, decoy rejected by experiment | WEAK, abstains |

Day 6 could not be run on Day 14 campaigns at all (G1 in the audit), so there is no like-for-like Day 6 accuracy number. Manual RCA time was not measured: there is no reviewer data.

## What the numbers do not show

- The engine always had git history with a clean baseline except in S11 and S19. Region restore is a very strong test when a baseline exists; most of the 11/11 comes from that.
- One design, one engineer's fault style, one catalogue of single edits. See `DAY_16_THREATS_TO_VALIDITY.md`.
