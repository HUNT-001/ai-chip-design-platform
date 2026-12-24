# Verification objective graph schema (Day 18 additions)

All in `ava_graph/schema.py`; `python -m ava_graph schema --markdown` prints the full table. Strengths: recorded (read from a file), derived (computed from records), inferred (a rule; never established).

| Node | Key | Meaning |
|---|---|---|
| Requirement | id | a requirement from `ava-requirements/1.0` |
| SpecSection | id | the section the requirement cites |
| CoverageObservation | id | one coverage type of one module, merged across runs with the same identity |
| VerificationGap | id | a classified gap |
| Waiver | id | a waiver from the hash-chained log |
| ReadinessAssessment | digest | one revision-specific assessment |
| GateResult | assessment, gate | one gate's outcome |

| Edge | From → to | Strength |
|---|---|---|
| REQUIREMENT_DEFINES_OBJECTIVE / OBJECTIVE_ADDRESSES_REQUIREMENT | Requirement ↔ VerificationObjective | recorded |
| REQUIREMENT_CITES_SECTION | Requirement → SpecSection | recorded |
| PROPERTY_VERIFIES_OBJECTIVE | Property → VerificationObjective | derived (stage objectives); covers assertions too |
| EXECUTION_EVALUATES_PROPERTY | Execution → Property | derived (result on the edge) |
| EXECUTION_PRODUCES_COVERAGE | Execution → CoverageObservation | derived (hash-checked coverage.dat) |
| COVERAGE_SUPPORTS_OBJECTIVE | CoverageObservation → VerificationObjective | **inferred**: module-level only |
| EVIDENCE_SUPPORTS_VERIFICATION_CLAIM | Execution → ReadinessAssessment | derived |
| FAILURE_AFFECTS_OBJECTIVE | Result → VerificationObjective | derived (fresh, valid FAIL) |
| GAP_CONCERNS_OBJECTIVE / GAP_CONCERNS_REQUIREMENT | VerificationGap → … | derived |
| WAIVER_EXEMPTS_OBJECTIVE / WAIVER_COVERS_GAP | Waiver → … | recorded (in_force on the edge) |
| ASSESSMENT_EVALUATES_REQUIREMENT / ASSESSMENT_HAS_GATE / ASSESSMENT_FINDS_GAP / ASSESSMENT_OF_COMMIT | ReadinessAssessment → … | derived |

Reused, not duplicated: OBJECTIVE_APPLIES_TO_MODULE is the Day 15 OBJECTIVE_CONCERNS_MODULE; MODULE_IMPLEMENTED_IN_FILE is FILE_CONTAINS_MODULE read backwards; TEST_VERIFIES_OBJECTIVE and EXECUTION_RUNS_TEST already existed.

Not implemented: DEFECT_BLOCKS_OBJECTIVE. The platform has no defect records (only KnownDefect for injected bugs); a failed test is a TEST_FAILED gap, not a defect.

Migration: none needed. The schema version stays `ava-graph/1.0`; Day 18 only adds kinds, and old snapshots load unchanged (`tests/test_graph_schema_store.py`).
