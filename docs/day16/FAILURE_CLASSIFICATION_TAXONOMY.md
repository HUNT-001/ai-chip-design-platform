# Failure classification taxonomy

Code: `ava_graph/repair/triage.py` (`CATEGORIES`, `INFRA`, `ASPECT`).

| Category | Subcategories | Decided by |
|---|---|---|
| DESIGN | FUNCTIONAL_MISMATCH, ASSERTION_VIOLATION, STATE_TRANSITION, DATAPATH_MISMATCH, INTERFACE_PROTOCOL, RESET_INITIALIZATION, MEMORY_BEHAVIOR, TIMING_VIOLATION, FORMAL_COUNTEREXAMPLE | T8: a check ran and failed; subcategory from the catalog objective category of the failing check (`ASPECT` map), FORMAL_COUNTEREXAMPLE for a prover, RESET_INITIALIZATION when X/Z is observed |
| VERIFICATION | TESTBENCH_DEFECT, INCORRECT_EXPECTATION, INVALID_REFERENCE_MODEL, INCONSISTENT_CONFIGURATION, INADEQUATE_ASSUMPTIONS, INCORRECT_STIMULUS | T5/T6: the RTL bytes match a passing baseline and verification files or the configuration changed |
| INFRASTRUCTURE | COMPILATION_FAILURE, TOOL_CRASH, TIMEOUT, MISSING_DEPENDENCY, ENVIRONMENT_CONFIGURATION, RESOURCE_EXHAUSTION, MALFORMED_OUTPUT, ARTIFACT_COLLECTION | T3: the Day 13 error class |
| INCONCLUSIVE | - | T1, T4, T7, and proofs that end without proof or counterexample |
| UNKNOWN | - | T9 |

Objective category to design subcategory: arithmetic_correctness -> DATAPATH_MISMATCH, memory_behavior -> MEMORY_BEHAVIOR, state_machine -> STATE_TRANSITION, interface_protocol -> INTERFACE_PROTOCOL, reset_initialization -> RESET_INITIALIZATION, timing_properties -> TIMING_VIOLATION, others -> FUNCTIONAL_MISMATCH. When a check verifies objectives of several categories the subcategory is FUNCTIONAL_MISMATCH and the uncertainty says so.

What is not classified: the subcategory is never read from a test's name or description, and INCORRECT_EXPECTATION/INADEQUATE_ASSUMPTIONS have no rule yet that can decide them from records alone (a changed golden function is reported as INVALID_REFERENCE_MODEL). A DESIGN category means the evidence points at the RTL, not that the RTL is wrong; root cause can still blame the testbench.

Uncertainty: `high` for UNKNOWN and INCONCLUSIVE; `medium` when any reason is recorded (no baseline, several objective categories, a Day 14 conflict on the check); `low` otherwise.
