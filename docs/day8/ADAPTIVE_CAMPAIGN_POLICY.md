# Adaptive campaign policy

Code: `ava_graph/campaign/adaptive.py`. Deterministic rules applied between scheduler rounds, after results arrive.

| Rule | Name | Trigger | Modification |
|---|---|---|---|
| A1 | repeat_on_mixed_outcomes | a test has both passed and failed in this campaign | add runs, up to 5 in total |
| A2 | reproduce_first_failure | a mandatory or high-priority test failed in its only run | add runs to reproduce it |
| A3 | expand_on_module_failure | a test failed and reads a module whose other readers were left out for budget | add those tests |
| A4 | block_dependents | a prerequisite failed | block the tests that need it |

Each decision is a record with `decision_id` (AD-…), `rule`, `rule_name`, `trigger`, `previous_state`, `new_information`, `modification`, `explanation` and, once applied, the `audit_ref` of its entry in `audit.jsonl`. A decision with the same rule and key is never made twice.

## Required verification cannot be suppressed
`apply()` accepts only three kinds of modification: `add_runs`, `add_tests` and `block`. Anything else raises `PolicyError`. Blocking a mandatory test is refused unless the rule is A4, where the test genuinely cannot run because its prerequisite failed, and the block is recorded with that reason (`test_adaptive_rules_only_add_and_are_explained`). No rule removes a test, lowers a repeat count, or changes a verdict.
