# Day 16 implementation backlog

Same rules: one issue per PR, red test first, "Refs #N", my go-ahead for each PR. Ordered by what the Day 15 evidence says matters most.

| # | Item | Evidence | Red test first |
|---|---|---|---|
| 1 | Escalate when a required objective is exposed and no test verifies it: run every test linked to the module by any basis, and if none, the full regression | S11: mappings removed, the selection missed the fault; the run ended UNRESOLVED_OBJECTIVES (not silent, but it ran the wrong tests) | the S11 catalog selects the ALU tests or the full regression |
| 2 | Header impact by changed macro, not by any macro use | S09/S10 false positives (precision 0.80) | a header edit that changes only `MC_RST_INST` leaves mc_alu out of the direct band |
| 3 | Do not count `module m #(` as an instance-parameter override | S02 misclassification | the S02 diff gives mc_alu no instance_parameter_override |
| 4 | Recognise removed reset assignments inside reset branches as reset_behavior | S05 was unclassified (low confidence) | S05 gives reset_behavior |
| 5 | Run a test's independence-group partner when the group's objective is critical and the partner is materially stronger (more vectors) | S01: only the Verilator top random test caught the fault; the selection had the Icarus one | a critical objective with a 2x-stronger partner selects both |
| 6 | Measured coverage: have the testbenches report functional bins, so links can be `measured_coverage` | no run reports coverage; every plan says module-targeted | a run that reports bins creates a measured link |
| 7 | Cut wall time on faulty commits: start expansion candidates in the same round when a mandatory test fails early (or keep builds across rounds) | adaptive runs saved 26% wall vs 54% tool time; round 2 rebuilds | a failing round-1 test's expansion starts before round 1 ends |
| 8 | Calibrate the risk model once there are enough held-out regressions (Ibex rounds, #217) | `RISK_MODEL_CALIBRATION_AND_LIMITATIONS.md` | - |
| 9 | Forge panel for `vplan_status` and the comparison table | API ready; Forge repo not changed | - |
| 10 | Cancel a running stage from the planner (Day 14 backlog item 3) | interruption is between rounds only | a cancel during a long stage ends it within 5 s |
| 11 | Ibex / Spike campaign through the planner | laptop (WSL) | - |
