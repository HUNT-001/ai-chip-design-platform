# Readiness report reproducibility

- Same inputs, same digest: the assessment contains no wall-clock time (`as_of` is an input); scenario R01 runs S01 twice in different directories and compares `assessment_digest`.
- Re-derivation: `python -m ava_graph.readiness verify --dossier <dossier.json>` with the same inputs rebuilds the assessment and reports any difference (inputs, assessment, readiness, missing or changed artifacts). The API op is `readiness_verify`.
- Every execution the dossier cites has a record digest; `evidence.load` refuses records that do not match it and analyses that do not match their audit log.
- Each execution's own reproduction stays the Day 14 `vcampaign reproduce` path (ava_evidence.repro); the readiness policy's reproducibility gate can require it (off in 1.0.0).

Limit: a reviewer needs the campaign directories (records and work directories) to re-verify; the dossier alone holds hashes, not the artifacts.
