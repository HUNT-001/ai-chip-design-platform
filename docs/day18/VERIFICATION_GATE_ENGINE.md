# Verification gate engine

Code: `policy.evaluate`. Each gate result carries: gate_id, kind, policy id and version, the conditions it checked, what it measured, evidence (execution ids), violations, waivers used and its rationale. Outcomes: PASS, FAIL, BLOCKED, INCOMPLETE, WAIVED, NOT_APPLICABLE, UNKNOWN.

| Kind | PASS when | Otherwise |
|---|---|---|
| traceability | requirements in scope MAPPED | FAIL (WAIVED if every such gap is waived) |
| requirement_verification | requirements in scope VERIFIED_WITH_EVIDENCE | FAIL, BLOCKED, INCOMPLETE, UNKNOWN or WAIVED |
| mandatory_tests | every mandatory test has a fresh, valid PASS | FAIL, BLOCKED, INCOMPLETE; WAIVED when each failure's gaps are waived |
| regression | no fresh FAIL | FAIL |
| evidence_completeness | no EVIDENCE_INCOMPLETE gap | INCOMPLETE |
| evidence_integrity | no invalid evidence, record digest or artifact problem | FAIL |
| evidence_freshness | no mandatory test rests only on stale evidence | INCOMPLETE |
| code_coverage, functional_coverage | each configured (module, type) measured, fresh, at or above its minimum | FAIL below; INCOMPLETE unmeasured; NOT_APPLICABLE with no minimum; NO_POINTS is not a shortfall |
| assertions | every active assert evaluated | INCOMPLETE |
| formal | every assert reaches the result its test requires | FAIL on a counterexample; INCOMPLETE short; UNKNOWN with no properties |
| critical_defects | no open TEST_FAILED or CONTRADICTORY gap at critical or high | FAIL |
| gap_closure | no open mandatory gap at critical or high | INCOMPLETE |
| mutation | score over valid mutants at or above the minimum | FAIL below; INCOMPLETE without a run |
| reproducibility | (when required) every mandatory execution's VOE reproducibility is SUCCEEDED | INCOMPLETE; NOT_APPLICABLE when not required |
| human_review | (when required) an approval recorded for these exact inputs | INCOMPLETE; NOT_APPLICABLE otherwise |

A completed campaign passes nothing by itself (scenario S22: a COMPLETED campaign with a mandatory formal test missing is INCOMPLETE).
