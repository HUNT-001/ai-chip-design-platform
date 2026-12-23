# Day 15 evaluation protocol

Written before the evaluation ran. Script: `scripts/day15_eval.py`.

## Data

| Kind | What | Labels from |
|---|---|---|
| Controlled RTL modifications, real tools | 10 fault commits S01-S10 on the minicore fixture, in a scratch git repository (`--work`) | ground truth = the real full regression at each fault commit |
| Planner-level cases | S11-S18 on S01's measured outcomes (catalog or history altered, budget, missing tool, cache tampering, interruption) | the same measured outcomes |
| Unit fixtures, no tools | `tests/test_day15_planning.py` | synthetic, labelled as such |

No historical bugs, coverage or real-world defect labels are invented. The fixture design is original Day 15 RTL, so results speak for this design only.

Leakage control: the fault identities live only in the evaluation script. The planners see the git diff, the catalog and the history of the baseline runs. Weights and rules were fixed before the evaluation and are not tuned on it.

## Expected behaviour (stated before running)

| Id | Fault | Expected |
|---|---|---|
| S01 | ALU SLTU made signed | alu unit tests and proof fail; Day 15 selects them (M5) |
| S02 | top overrides a new ALU parameter | alu unit tests pass; only top-level tests fail; Day 15 selects them |
| S03 | FIFO hides its last entry | fifo simulation and formal, and top tests fail |
| S04 | error state no longer sticky | ctrl simulation, ctrl formal and top smoke fail |
| S05 | FIFO count not reset | Verilator passes (2-state), Icarus top test fails (X), fifo formal fails; a cross-simulator conflict |
| S06 | SLL uses 4 shift bits | alu unit tests and proof fail |
| S07 | reset released after one edge | only t_rst_sim fails; Day 15 selects it |
| S08 | register 0 writable | regfile simulation and top tests fail |
| S09 | rst_sync instance hidden in a macro + release fault | impact marks mc_top unknown; full regression runs; t_rst_sim fails |
| S10 | shared header moves the SUB encoding | alu and ctrl direct; alu and top tests fail |
| S11 | ALU tests lose their mappings | ALU risk rises (M1); gap reported; detection only through linked top tests |
| S12 | no history | missing-history factors present; estimates from hints, labelled |
| S13 | fabricated history (fifo test "failed" on an ALU change) | may add tests, never removes mandatory ones |
| S14 | outdated / tampered cache | changed RTL misses; tampered artifact is rejected |
| S15 | conflicting outcomes (S05) | Day 14 conflict recorded; never OBJECTIVES_MET |
| S16 | budget below mandatory cost | BLOCKED, nothing mandatory dropped |
| S17 | interruption after round 1 (S04) | resume runs only unsettled tests; settled results unchanged |
| S18 | yosys missing at planning | mandatory formal tests make the plan BLOCKED |

## Comparisons

1. Full regression (real run per fault commit).
2. Day 8 planner (`campaign.planner.plan`, objective `changed_module`) on a graph built from the baseline full-regression campaign.
3. Day 15 selection (planned set; detection judged on the full-regression outcomes; runtime = measured durations of the same tests in that run, labelled measured_subset).
4. Day 15 with incremental verification: the same plan run a second time with the cache.
5. Day 15 adaptive execution: the plan executed for real through the engine (cache on, expansion on), with measured wall time.

Estimated runtimes are never compared with measured ones.

## Metrics

Detection: fault detection recall (faults detected / faults the full regression detects), missed regressions, mandatory compliance. Efficiency: test reduction, measured runtime reduction, planning overhead, cache reuse rate. Quality: objective coverage of the selection, wrongly excluded tests (failing tests not selected), evidence completeness. Reliability: false successes (OBJECTIVES_MET on a commit where the full regression fails), stale-cache acceptance, mandatory omissions, campaign state consistency. Impact: direct-impact precision and recall against the modules each fault commit edits.

## Threats

Small, original fixture; deterministic seeds (one sample per test); faults written by the same author as the planner; see `DAY_15_THREATS_TO_VALIDITY.md`.
