# Verification plan VP-f40836674c38

- Baseline: `fixture@base`
- Target: `fixture+doc_only`
- Plan status: **READY**
- Tests: 1/12 selected (1 mandatory)

## 1. Detected changes

| File | Status | Category | Classes |
| --- | --- | --- | --- |
| phase15/rtl/mc_regfile.sv | modified | rtl | documentation_only |

## 2. Affected modules

| Module | Band | Why | Confidence |
| --- | --- | --- | --- |

Unaffected (no instantiation path from a changed module): mc_alu, mc_ctrl, mc_fifo, mc_regfile, mc_rst_sync, mc_top. This holds as far as the RTL reader saw every instantiation.

## 3. Affected verification objectives

| Objective | Category | Criticality | Exposure | Selected tests | Status |
| --- | --- | --- | --- | --- | --- |

## 4. Risk assessment

Scores are fixed policy weights for ordering work, not probabilities.

| Module | Band | Score | Level | Factors | Missing information |
| --- | --- | --- | --- | --- | --- |

## 5. Mandatory tests

- **t_top_smoke**: M1 the policy runs it on every change

## 6. Risk-selected optional tests

- none

## 7. Excluded tests

| Test | Rule | Reason | Alternatives considered |
| --- | --- | --- | --- |
| t_alu_cocotb | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_alu_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_alu_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_ctrl_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_ctrl_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_fifo_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_fifo_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_regfile_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_rst_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_top_random_iv | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_top_random_vl | X1 | it reaches no affected module and verifies no exposed objective | - |

## 8. Expected runtime (estimates, not measurements)

- Optimised: 10.0 s sequential; from catalog hints for t_top_smoke
- Full regression: 108.0 s sequential
- Measured runtime is filled in only after execution (section 12).

## 9. Tool availability

- every selected test's tools were reported available (or not checked)

## 10. Known verification gaps

- none found

## 11. Uncertainty and assumptions

- none recorded
- module-targeted: tests are linked to modules by the listed bases; this is not measured coverage closure unless a link's basis is measured_coverage
- Expected risk reduction: None (share of module risk points that have at least one selected test linked by a declared or stronger basis; a heuristic, not a probability)

## 12. Conditions that expand the campaign

- a selected test fails: add tests linked to the same modules and objectives (A3+)
- a test ends without a verdict: retry once, never count it
- contradictory results on one check: add an independent engine
- a reused result fails revalidation: run it
