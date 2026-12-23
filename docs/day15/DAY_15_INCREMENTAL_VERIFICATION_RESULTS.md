# Day 15 incremental verification results

| Experiment | Result |
|---|---|
| Cache seeded from the real baseline regression | 12 of 12 tests stored |
| Reuse during the first run of each fault plan | 13 of 70 test results reused (tests whose inputs did not change, for example t_fifo_sim after an ALU change in a later scenario) |
| Re-run of each fault plan | 70 of 70 reused; 0 tests run; outcomes identical in all 10; 16.7 s wall total against 202.9 s for the first runs |
| Benign change B01 | 0 reused (every selected test reads a changed file); OBJECTIVES_MET in 14.2 s |
| Changed RTL (S14) | t_alu_sim key at S01 differs from the baseline key only in `repo_files.phase15/rtl/mc_alu.sv`; the baseline entry is never consulted at S01 |
| Tampered cached artifact (S14) | REJECT: integrity BROKEN, `invalid:artifact_modified:sim.log` |
| Unit-level cases | see `CACHE_CORRECTNESS_TEST_REPORT.md`: 6 of 6 rejection cases rejected |

Stale cache acceptance: 0. Incorrect evidence reuse: 0 (every reused result was re-validated by `ava_evidence.trust` against the current repository files). Reused results are failing as well as passing ones: in the re-runs, the failing results stayed failures, so the re-run stop matched the first run.
