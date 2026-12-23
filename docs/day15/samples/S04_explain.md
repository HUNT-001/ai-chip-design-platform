# Verification plan VP-c3576e986bca

- Baseline: `git:647b3af6cae9af7e39c7d27334f9effbe10d5194`
- Target: `git:530bf4197556efc3e4fb9212a60bd7f71f6d3839`
- Plan status: **READY**
- Tests: 4/12 selected (4 mandatory)

## 1. Detected changes

| File | Status | Category | Classes |
| --- | --- | --- | --- |
| phase15/rtl/mc_ctrl.sv | modified | rtl | state_machine |

## 2. Affected modules

| Module | Band | Why | Confidence |
| --- | --- | --- | --- |
| mc_ctrl | direct | its text changed (state_machine) | high |
| mc_top | indirect | instantiates mc_ctrl; affected if the child's outputs change | medium |

Unaffected (no instantiation path from a changed module): mc_alu, mc_fifo, mc_regfile, mc_rst_sync. This holds as far as the RTL reader saw every instantiation.

## 3. Affected verification objectives

| Objective | Category | Criticality | Exposure | Selected tests | Status |
| --- | --- | --- | --- | --- | --- |
| mc.ctrl.fsm | state_machine | critical | direct | t_ctrl_formal (declared), t_ctrl_sim (declared) | addressed |
| mc.ctrl.illegal | safety_error_handling | high | direct | t_ctrl_formal (declared), t_ctrl_sim (declared), t_top_smoke (declared) | addressed |
| mc.top.dataflow | functional_correctness | high | related | t_top_random_iv (declared) | addressed |
| mc.top.integration | integration_correctness | critical | related | t_top_random_iv (declared), t_top_smoke (declared) | addressed |

## 4. Risk assessment

Scores are fixed policy weights for ordering work, not probabilities.

| Module | Band | Score | Level | Factors | Missing information |
| --- | --- | --- | --- | --- | --- |
| mc_ctrl | direct | 5 | medium | C1 change_class +3 (deterministic); O1 objective_criticality +2 (deterministic) | - |
| mc_top | indirect | 3 | medium | D1 dependency_position +1 (deterministic); O1 objective_criticality +2 (deterministic) | - |

## 5. Mandatory tests

- **t_ctrl_formal**: M4 required objective mc.ctrl.fsm is exposed (direct); basis declared; M5 linked to changed module mc_ctrl (declared)
- **t_ctrl_sim**: M4 required objective mc.ctrl.fsm is exposed (direct); basis declared; M5 linked to changed module mc_ctrl (declared)
- **t_top_random_iv**: M4 required objective mc.top.integration is exposed (related); basis declared
- **t_top_smoke**: M1 the policy runs it on every change; M4 required objective mc.top.integration is exposed (related); basis declared

## 6. Risk-selected optional tests

- none

## 7. Excluded tests

| Test | Rule | Reason | Alternatives considered |
| --- | --- | --- | --- |
| t_alu_cocotb | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_alu_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_alu_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_fifo_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_fifo_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_regfile_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_rst_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_top_random_vl | X2 | everything it reaches is already reached by t_ctrl_formal, t_ctrl_sim, t_top_random_iv, t_top_smoke | t_ctrl_formal, t_ctrl_sim, t_top_random_iv, t_top_smoke |

## 8. Expected runtime (estimates, not measurements)

- Optimised: 14.268 s sequential
- Full regression: 67.543 s sequential
- Measured runtime is filled in only after execution (section 12).

## 9. Tool availability

- every selected test's tools were reported available (or not checked)

## 10. Known verification gaps

- none found

## 11. Uncertainty and assumptions

- none recorded
- module-targeted: tests are linked to modules by the listed bases; this is not measured coverage closure unless a link's basis is measured_coverage
- Expected risk reduction: 1.0 (share of module risk points that have at least one selected test linked by a declared or stronger basis; a heuristic, not a probability)

## 12. Conditions that expand the campaign

- a selected test fails: add tests linked to the same modules and objectives (A3+)
- a test ends without a verdict: retry once, never count it
- contradictory results on one check: add an independent engine
- a reused result fails revalidation: run it

## 13. Execution

- Stop condition: **MANDATORY_OBJECTIVE_FAILED** (a test verifying a required objective failed with valid evidence)
- Tests run: 5, reused: 0, measured wall time: 16.877 s, tool time: 21.294 s
- Added by expansion: t_top_random_vl
- Design correctness: NOT_CLAIMED: tests passing on a subset of objectives is not a proof the design is correct

| Round | Campaign | Ran | Reused | Decisions |
| --- | --- | --- | --- | --- |
| 1 | CP-562183c46bb5 | t_ctrl_formal, t_ctrl_sim, t_top_random_iv, t_top_smoke | - | E1 t_ctrl_formal failed -> t_top_random_vl; E1 t_ctrl_sim failed -> t_top_random_vl; E1 t_top_smoke failed -> t_top_random_vl |
| 2 | CP-239ec225ac67 | t_top_random_vl | - | - |

| Objective | Status | Failing | Passing |
| --- | --- | --- | --- |
| mc.ctrl.fsm | VIOLATED | t_ctrl_formal, t_ctrl_sim | - |
| mc.ctrl.illegal | VIOLATED | t_ctrl_formal, t_ctrl_sim, t_top_smoke | - |
| mc.top.dataflow | MET | - | t_top_random_iv, t_top_random_vl |
| mc.top.integration | VIOLATED | t_top_smoke | t_top_random_iv, t_top_random_vl |
