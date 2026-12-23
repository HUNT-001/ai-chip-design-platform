# Verification plan VP-41a65b1ae226

- Baseline: `fixture@base`
- Target: `fixture+fifo_protocol`
- Plan status: **READY**
- Tests: 8/12 selected (4 mandatory)

## 1. Detected changes

| File | Status | Category | Classes |
| --- | --- | --- | --- |
| phase15/rtl/mc_fifo.sv | modified | rtl | arithmetic_datapath, handshake_interface |

## 2. Affected modules

| Module | Band | Why | Confidence |
| --- | --- | --- | --- |
| mc_fifo | direct | its text changed (handshake_interface, arithmetic_datapath) | medium |
| mc_top | indirect | instantiates mc_fifo; affected if the child's outputs change | medium |
| mc_alu | potential | shares parent mc_top with mc_fifo, whose interface or handshake changed | low |
| mc_ctrl | potential | shares parent mc_top with mc_fifo, whose interface or handshake changed | low |
| mc_regfile | potential | shares parent mc_top with mc_fifo, whose interface or handshake changed | low |
| mc_rst_sync | potential | shares parent mc_top with mc_fifo, whose interface or handshake changed | low |

## 3. Affected verification objectives

| Objective | Category | Criticality | Exposure | Selected tests | Status |
| --- | --- | --- | --- | --- | --- |
| mc.alu.arith | arithmetic_correctness | high | potential | t_alu_formal (declared) | addressed |
| mc.alu.formal | formal_properties | normal | potential | t_alu_formal (declared) | addressed |
| mc.ctrl.fsm | state_machine | critical | potential | t_ctrl_sim (declared) | addressed |
| mc.ctrl.illegal | safety_error_handling | high | potential | t_ctrl_sim (declared), t_top_smoke (declared) | addressed |
| mc.fifo.order | concurrency_ordering | high | direct | t_fifo_sim (declared) | addressed |
| mc.fifo.protocol | interface_protocol | critical | direct | t_fifo_formal (declared), t_fifo_sim (declared) | addressed |
| mc.rf.reset | reset_initialization | normal | potential | t_regfile_sim (declared) | addressed |
| mc.rf.storage | memory_behavior | high | potential | t_regfile_sim (declared) | addressed |
| mc.rst.sync | reset_initialization | critical | potential | t_rst_sim (declared) | addressed |
| mc.top.dataflow | functional_correctness | high | potential | t_top_random_iv (declared) | addressed |
| mc.top.integration | integration_correctness | critical | related | t_top_random_iv (declared), t_top_smoke (declared) | addressed |

## 4. Risk assessment

Scores are fixed policy weights for ordering work, not probabilities.

| Module | Band | Score | Level | Factors | Missing information |
| --- | --- | --- | --- | --- | --- |
| mc_fifo | direct | 6 | high | C1 change_class +2 (deterministic); C3 classification_uncertainty +1 (heuristic); O1 objective_criticality +2 (deterministic); M3 no_history +1 (missing) | no recorded execution of any linked test |
| mc_top | indirect | 4 | medium | D1 dependency_position +1 (deterministic); O1 objective_criticality +2 (deterministic); M3 no_history +1 (missing) | no recorded execution of any linked test |
| mc_alu | potential | 2 | low | D2 sibling_of_protocol_change +1 (heuristic); M3 no_history +1 (missing) | no recorded execution of any linked test |
| mc_ctrl | potential | 2 | low | D2 sibling_of_protocol_change +1 (heuristic); M3 no_history +1 (missing) | no recorded execution of any linked test |
| mc_regfile | potential | 2 | low | D2 sibling_of_protocol_change +1 (heuristic); M3 no_history +1 (missing) | no recorded execution of any linked test |
| mc_rst_sync | potential | 2 | low | D2 sibling_of_protocol_change +1 (heuristic); M3 no_history +1 (missing) | no recorded execution of any linked test |

## 5. Mandatory tests

- **t_fifo_formal**: M4 required objective mc.fifo.protocol is exposed (direct); basis declared; M5 linked to changed module mc_fifo (declared)
- **t_fifo_sim**: M4 required objective mc.fifo.protocol is exposed (direct); basis declared; M5 linked to changed module mc_fifo (declared)
- **t_top_random_iv**: M4 required objective mc.top.integration is exposed (related); basis declared
- **t_top_smoke**: M1 the policy runs it on every change; M4 required objective mc.top.integration is exposed (related); basis declared

## 6. Risk-selected optional tests

- **t_alu_formal**: S1 adds objective mc.alu.arith, objective mc.alu.formal; risk low
- **t_ctrl_sim**: S1 adds objective mc.ctrl.fsm; risk low
- **t_regfile_sim**: S1 adds objective mc.rf.reset, objective mc.rf.storage; risk low
- **t_rst_sim**: S1 adds objective mc.rst.sync; risk low

## 7. Excluded tests

| Test | Rule | Reason | Alternatives considered |
| --- | --- | --- | --- |
| t_alu_cocotb | X2 | everything it reaches is already reached by t_alu_formal, t_top_random_iv, t_top_smoke | t_alu_formal, t_alu_sim, t_top_random_iv, t_top_random_vl, t_top_smoke |
| t_alu_sim | X2 | everything it reaches is already reached by t_alu_formal, t_top_random_iv, t_top_smoke | t_alu_cocotb, t_alu_formal, t_top_random_iv, t_top_random_vl, t_top_smoke |
| t_ctrl_formal | X2 | everything it reaches is already reached by t_ctrl_sim, t_top_random_iv, t_top_smoke | t_ctrl_sim, t_top_random_iv, t_top_random_vl, t_top_smoke |
| t_top_random_vl | X2 | everything it reaches is already reached by t_fifo_formal, t_fifo_sim, t_top_random_iv, t_top_smoke | t_alu_cocotb, t_alu_formal, t_alu_sim, t_ctrl_formal, t_ctrl_sim, t_fifo_formal |

## 8. Expected runtime (estimates, not measurements)

- Optimised: 66.0 s sequential; from catalog hints for t_fifo_formal, t_fifo_sim, t_top_random_iv, t_top_smoke, t_alu_formal, t_regfile_sim, t_rst_sim, t_ctrl_sim
- Full regression: 108.0 s sequential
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
