# Formal evidence semantics

yosys-smtbmc checks every assert of a harness together, so one stage result settles all of them at once, except a counterexample, which names the failing assertion.

| Stage result (Day 14 normalize) | Per assert |
|---|---|
| PASS, strength exhaustive (prove: base case + induction) | PROVEN, under the harness's assumptions |
| PASS, strength bounded (bmc) | BOUNDED_PROVEN with its bound; nothing beyond the bound |
| FAIL, this assert in `failed_assertions` | DISPROVEN (prove mode) or BOUNDED_COUNTEREXAMPLE (bmc) |
| FAIL, another assert named | INCONCLUSIVE (the solver stopped at the first failure) |
| FAIL, no assert named | INCONCLUSIVE |
| UNPROVEN | UNPROVEN (base case held, induction did not close) |
| INVALID | INVALID_CONFIGURATION |
| NOT_RUN, CANCELLED, SKIPPED / no fresh valid result | NOT_RUN |
| assert in an inactive ifdef | DISABLED |
| ERROR, TIMEOUT, INCOMPLETE | ERROR |

assume and cover statements are inventoried but not checked (result NOT_RUN with the reason). Tested: `test_property_results_keep_formal_semantics` (six cases), scenarios S10, S11, S12.
