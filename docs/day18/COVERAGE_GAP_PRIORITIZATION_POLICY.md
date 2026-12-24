# Gap prioritization policy

Order, highest first:
1. **Protected**: the action closes a gap on a mandatory requirement or runs a policy-mandatory test. Protected actions are kept whatever the budget (`test_closure_plan_keeps_mandatory_work_whatever_the_budget`, budget 0 s).
2. **Severity** of the worst gap it closes (critical 4, high 3, normal 2, low 1).
3. **Gap class weight**: TEST_FAILED 9, CONTRADICTORY 8, EVIDENCE_INVALID 8, BLOCKED 7, TEST_NOT_EXECUTED 6, STALE 6, EVIDENCE_INCOMPLETE 5, PROPERTY_UNPROVEN 5, ASSERTION_NOT_EVALUATED 5, mapping gaps 4, coverage gaps 3, WAIVER_REQUIRED 2, UNKNOWN 1.
4. **Value per second**: gaps closed × severity ÷ estimated cost (recorded duration, else the catalog cost hint, else 60 s).

An action is chosen for the gaps it closes. No coverage percentage is maximised on its own: a COVERAGE_INSUFFICIENT gap first gets `investigate_unreachable_coverage`, so an unreachable point is not "closed" by piling on tests.
