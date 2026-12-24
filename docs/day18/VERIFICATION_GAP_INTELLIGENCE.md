# Verification gap intelligence

Code: `ava_graph/readiness/gaps.py`. Every gap has: `gap_id` (hash of class and subject, so the same gap keeps its id across assessments), class, subject, requirements, objective, modules, tests, records (execution ids), severity (the highest criticality of the objective and its requirements), mandatory flag, why, confidence limits, recommended action and workflow, and waiver status.

| Class | Raised when |
|---|---|
| REQUIREMENT_UNMAPPED | a requirement has no objective, or names one the catalog lacks |
| OBJECTIVE_UNTESTED | no catalog test verifies the objective |
| TEST_NOT_EXECUTED | a verifying test has no result at all; or a mandatory verifying test is missing (PARTIALLY_VERIFIED) |
| STALE_EVIDENCE | a test has results only from changed inputs or another configuration |
| TEST_FAILED | a fresh, valid FAIL |
| CONTRADICTORY_RESULTS | fresh PASS and FAIL from different independence groups |
| EVIDENCE_INCOMPLETE / EVIDENCE_INVALID | VOE did not find a verdict's evidence complete / found it invalid; or a run reached no verdict |
| BLOCKED_BY_DEPENDENCY | a tool was unavailable or a prerequisite failed |
| PROPERTY_UNPROVEN | needs `exhaustive` but only bounded passes; or a property UNPROVEN, INCONCLUSIVE, ERROR |
| ASSERTION_NOT_EVALUATED | an assertion DISABLED or NOT_RUN |
| COVERAGE_UNMEASURED / COVERAGE_INSUFFICIENT | a policy minimum with no valid fresh measurement / below it |
| WAIVER_REQUIRED | a waiver names the gap but is not in force (expired, unapproved, other policy version) |
| UNKNOWN_GAP | objective state unknown |

A gap is a verification gap. TEST_FAILED says a check failed, not that the RTL is wrong; the action is Day 16 triage and review. A waiver marks a gap `waived`; the gap is never removed. Every class except UNKNOWN_GAP is raised by at least one scenario in DAY_18_FAILURE_INJECTION_RESULTS.md.
