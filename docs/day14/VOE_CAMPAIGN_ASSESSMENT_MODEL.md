# VOE campaign assessment

`ava_graph/vcampaign/assess.py`. VOE's trust model was not changed. Every stage record is taken in by `voe/evidence_intake.EvidenceIntake` (loaded as a library; no `voe*` script was run): validated, stored, assessed by `ava_evidence.trust`, given witnesses and a `to_voe_evidence` status. The campaign assessment reads those assessments, the normalized results and the conflicts.

## Dimensions (no single score)

| Dimension | Values |
|---|---|
| provenance_integrity | INTACT (commit known, clean tree, every tool version known) / PARTIAL / BROKEN |
| evidence_integrity | INTACT / PARTIAL / BROKEN / UNCHECKED (files re-hashed by VOE) |
| evidence_completeness | COMPLETE / PARTIAL / MISSING (record validation) |
| execution_validity | VALID, or how many results have no valid verdict |
| objective_coverage | required / addressed / met |
| cross_tool_consistency | CONSISTENT / SINGLE_TOOL / CONFLICTED |
| reproducibility | the records' reproduction states |
| verification_strength | best strength per objective |

## Separate claims

`executions_observed`, `evidence_intact`, `test_results`, `objectives` (per objective) and `design_correctness`, which is always `NOT_CLAIMED`.

## Overall (first rule that applies)

A1 INVALID, A2 VIOLATED, A3 CONFLICTED, A4 INCOMPLETE (an objective not MET, or provenance not INTACT: unknown commit, dirty tree or unknown tool version), A5 OBJECTIVES_MET. There is no VERIFIED state at campaign level, so a campaign can never be read as "the design is verified". Every fixture test asserts the overall is never VERIFIED and design correctness is NOT_CLAIMED.
