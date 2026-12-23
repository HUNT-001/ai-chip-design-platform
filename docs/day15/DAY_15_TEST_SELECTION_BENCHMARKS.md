# Day 15 test-selection benchmarks

All on the same 10 fault commits, the same tools, catalog and machine (4 CPUs, 3 workers). Measured times only; estimates are not compared with measurements.

| Approach | Tests (sum over S01-S10, of 120) | Faults caught | Time (sum over S01-S10) | Kind of time |
|---|---|---|---|---|
| Full regression | 120 | 10 | 275.0 s wall, 660.0 s tool | measured runs |
| Day 8 planner | 58 | 10 | 315.6 s tool | measured_subset (durations of the same tests in the full run) |
| Day 15 selection | 60 | 10 | 306.3 s tool | measured_subset |
| Day 15 adaptive run (cache on, expansion on) | 70 run or reused (57 run, 13 reused) | 10 | 202.9 s wall, 309.6 s tool | measured runs |
| Day 15 re-run of the same plans (cache) | 0 run, 70 reused | same outcomes | 16.7 s wall | measured runs |

Per fault (tests selected; measured_subset seconds):

| Fault | Day 15 | Day 8 |
|---|---|---|
| S01 | 5; 27.4 | 6; 35.4 |
| S02 | 10; 62.3 | 6; 39.0 |
| S03 | 8; 32.9 | 5; 23.9 |
| S04 | 4; 13.8 | 5; 22.2 |
| S05 | 4; 14.5 | 5; 22.1 |
| S06 | 5; 26.0 | 6; 33.0 |
| S07 | 4; 24.4 | 4; 25.0 |
| S08 | 3; 14.4 | 4; 22.7 |
| S09 | 10; 56.4 | 9; 49.6 |
| S10 | 7; 34.2 | 8; 42.7 |

Reading this honestly:

- Both selectors caught every fault. Day 15 is smaller in 6 of 10 (it counts the two top random tests as one testbench), larger in 3 (S02 and S03 add sibling or child tests for interface and parameter changes; S09 runs nearly everything because the header changed). Totals are close: 60 vs 58 tests, 306 vs 316 s tool time.
- What Day 15 adds over Day 8 is not size: objective coverage per plan, mandatory rules that cannot be budgeted away, unknown-impact escalation, explained exclusions, reuse, and expansion.
- Test reduction vs full regression: Day 15 50% (60/120); tool time 54% lower (306 vs 660 s).
- Wall-time savings are smaller than test savings: on faulty commits the adaptive runs used 202.9 s against 275.0 s for full regression (26% lower), because expansion adds a second round and Verilator builds dominate each round. On the benign change B01 the saving was 49% (14.2 vs 27.9 s), with no expansion.
- Planning overhead: Day 15 median 3.1 s per plan (mostly tool-version probes and git reads; the analysis itself takes 0.02 s); Day 8 0.002 s on an in-memory graph.
- Variability: baseline full regression wall time 27.2 to 31.0 s over three runs; fault runs were single runs.
