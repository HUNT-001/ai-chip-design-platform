# Revision readiness reassessment

An assessment is a function of its inputs: target identity (commit, dirty design files, design file hashes), catalog, requirements and policy (each by sha256), every record digest, the waiver states, `as_of`, and the mutation run's digest. `inputs_digest` hashes them and `assessment_digest` hashes the result. A change to the checkout or the evidence gives a new assessment; the old one stays a file (and a ReadinessAssessment node) and is never overwritten.

`dossier.verify(old_dossier, fresh_assessment)` says why an old dossier no longer holds: inputs changed, assessment differs, cited artifacts missing, state now different (`test_dossier_verifies_against_a_rebuild_and_detects_an_edit`). Its behaviour across a real RTL edit is reported in DAY_18_END_TO_END_VALIDATION.md.

Reassessment runs on request (CLI `assess`, API `readiness_assess`), not from a commit hook (Day 19 backlog).
