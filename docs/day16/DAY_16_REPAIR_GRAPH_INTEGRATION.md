# Day 16 repair graph integration

Code: `ava_graph/repair/graph.py`, kinds in `ava_graph/schema.py`.

New node kinds: TriagedFailure, RootCauseHypothesis, EvidenceItem, SourceRegion, DiagnosticExperiment, CandidatePatch, RepairAssessment, HumanApproval. Existing Execution, Campaign, Test, Module, SourceFile and Commit nodes are reused by natural key, so a case joins the Day 14/15 graph.

Edges: FAILURE_OBSERVED_IN_EXECUTION, FAILURE_GROUPED_WITH_FAILURE, FAILURE_HAS_HYPOTHESIS, HYPOTHESIS_SUPPORTED_BY_EVIDENCE, HYPOTHESIS_CONTRADICTED_BY_EVIDENCE, HYPOTHESIS_REFERENCES_MODULE, HYPOTHESIS_REFERENCES_SOURCE_REGION, REGION_IN_FILE, DIAGNOSTIC_EXPERIMENT_TESTS_HYPOTHESIS, EXPERIMENT_RAN_CAMPAIGN, REPAIR_ADDRESSES_HYPOTHESIS, PATCH_MODIFIES_FILE, PATCH_MODIFIES_MODULE, PATCH_VALIDATED_BY_EXECUTION, PATCH_INTRODUCES_RESULT, PATCH_REJECTED_DUE_TO_FAILURE, REPAIR_ASSESSMENT_OF_PATCH, REPAIR_ASSESSMENT_REFERENCES_EVIDENCE, HUMAN_APPROVAL_AUTHORIZES_PATCH. Provenance on every edge names the case file and its digest, or the record.

`queries(g)` answers:

| # | Question | Key |
|---|---|---|
| 1 | evidence for a suspected cause | `q1_evidence_for_suspected_cause` |
| 2 | unresolved hypotheses | `q2_unresolved_hypotheses` |
| 3 | experiments per hypothesis, with verdicts | `q3_experiments_by_hypothesis` |
| 4 | patches per failure | `q4_patches_by_failure` |
| 5 | files and modules a patch changed | `q5_patch_changes` |
| 6 | executions that validated a patch (candidate and control side) | `q6_validating_executions` |
| 7 | new failures a patch introduced | `q7_new_failures` |
| 8 | failures whose top hypothesis is not confirmed or strongly supported | `q8_unverified_failures` |
| 9 | evidence count behind each assessment | `q9_assessment_evidence` |
| 10 | human approvals per patch | `q10_human_approval` |

Example results for evaluation scenarios are in `raw/graph_queries_S03.json`. `test_real_tools_closed_loop` checks q5 and q10.
