# Closure action schema (`ava-closure-plan/1.0`)

Action fields: `action_id` (hash of type and target), `type`, `target`, `test` (catalog test or null), `closes` (gap ids), `gap_classes`, `requirements`, `severity_rank`, `protected`, `runnable`, `cost` (estimate_s and basis), `evidence_required`, `notes`, `value`; deferred actions add `deferred_because`.

| Type | From gap | Runnable here |
|---|---|---|
| execute_existing_test | TEST_NOT_EXECUTED, STALE_EVIDENCE, EVIDENCE_INCOMPLETE, EVIDENCE_INVALID | yes |
| collect_missing_coverage | COVERAGE_UNMEASURED (a coverage-instrumented test exists) | yes |
| run_formal_property | PROPERTY_UNPROVEN with a prove-mode harness | yes |
| execute_missing_assertion | ASSERTION_NOT_EVALUATED | yes (after an engineer enables it) |
| generate_additional_stimuli, expand_test_suite | COVERAGE_INSUFFICIENT | listed for an engineer |
| investigate_unreachable_coverage | COVERAGE_INSUFFICIENT | listed |
| run_reference_model_comparison | CONTRADICTORY_RESULTS | listed |
| correct_objective_mapping | REQUIREMENT_UNMAPPED | listed |
| repair_verification_infrastructure | BLOCKED, EVIDENCE_INVALID, no instrumented test | listed |
| request_human_review | TEST_FAILED, OBJECTIVE_UNTESTED, WAIVER_REQUIRED, unknown | listed |

No action type edits RTL (`test_a_failed_test_never_gets_an_rtl_change_action`).
