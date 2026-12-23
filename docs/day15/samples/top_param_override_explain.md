# Verification plan VP-260cd5ce605c

- Baseline: `fixture@base`
- Target: `fixture+top_param_override`
- Plan status: **READY**
- Tests: 4/12 selected (3 mandatory)

## 1. Detected changes

| File | Status | Category | Classes |
| --- | --- | --- | --- |
| phase15/rtl/mc_top.sv | modified | rtl | instance_parameter_override |

## 2. Affected modules

| Module | Band | Why | Confidence |
| --- | --- | --- | --- |
| mc_top | direct | its text changed (instance_parameter_override) | high |
| mc_fifo | potential | mc_top changed how it parameterises its instances; mc_fifo's instance may now run with values its own tests do not use | medium |

Unaffected (no instantiation path from a changed module): mc_alu, mc_ctrl, mc_regfile, mc_rst_sync. This holds as far as the RTL reader saw every instantiation.

## 3. Affected verification objectives

| Objective | Category | Criticality | Exposure | Selected tests | Status |
| --- | --- | --- | --- | --- | --- |
| mc.fifo.order | concurrency_ordering | high | potential | t_fifo_sim (declared) | addressed |
| mc.fifo.protocol | interface_protocol | critical | potential | t_fifo_sim (declared) | addressed |
| mc.top.dataflow | functional_correctness | high | direct | t_top_random_iv (declared), t_top_random_vl (declared) | addressed |
| mc.top.integration | integration_correctness | critical | direct | t_top_random_iv (declared), t_top_random_vl (declared), t_top_smoke (declared) | addressed |

## 4. Risk assessment

Scores are fixed policy weights for ordering work, not probabilities.

| Module | Band | Score | Level | Factors | Missing information |
| --- | --- | --- | --- | --- | --- |
| mc_top | direct | 6 | high | C1 change_class +3 (deterministic); O1 objective_criticality +2 (deterministic); M3 no_history +1 (missing) | no recorded execution of any linked test |
| mc_fifo | potential | 2 | low | D2 sibling_of_protocol_change +1 (heuristic); M3 no_history +1 (missing) | no recorded execution of any linked test |

## 5. Mandatory tests

- **t_top_random_iv**: M4 required objective mc.top.integration is exposed (direct); basis declared; M5 linked to changed module mc_top (declared)
- **t_top_random_vl**: M5 linked to changed module mc_top (declared)
- **t_top_smoke**: M1 the policy runs it on every change; M4 required objective mc.top.integration is exposed (direct); basis declared; M5 linked to changed module mc_top (declared)

## 6. Risk-selected optional tests

- **t_fifo_sim**: S1 adds objective mc.fifo.order, objective mc.fifo.protocol; risk low

## 7. Excluded tests

| Test | Rule | Reason | Alternatives considered |
| --- | --- | --- | --- |
| t_alu_cocotb | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_alu_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_alu_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_ctrl_formal | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_ctrl_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_fifo_formal | X2 | everything it reaches is already reached by t_fifo_sim, t_top_random_iv, t_top_random_vl, t_top_smoke | t_fifo_sim, t_top_random_iv, t_top_random_vl, t_top_smoke |
| t_regfile_sim | X1 | it reaches no affected module and verifies no exposed objective | - |
| t_rst_sim | X1 | it reaches no affected module and verifies no exposed objective | - |

## 8. Expected runtime (estimates, not measurements)

- Optimised: 40.0 s sequential; from catalog hints for t_top_random_iv, t_top_random_vl, t_top_smoke, t_fifo_sim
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
