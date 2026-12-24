# Day 18 readiness security model

| Control | How | Tested |
|---|---|---|
| immutable references to raw evidence | record digests in the assessment and dossier; analysis sha256 against the campaign audit log | scenario S21; evidence.load |
| revision-scoped assessments | target identity and file hashes in `inputs` | S17, S18, S23 |
| artifact hash validation | every output of every execution used is re-hashed | S21, S25 |
| freshness enforcement | stale evidence never counts | S07, S17 |
| versioned policies | policy id, version, sha256 in every gate and dossier | S24 |
| auditable waivers | hash-chained log; approver ≠ requester; expiry | waiver tests, S14–S16 |
| verified and waived kept apart | WAIVED state; gaps stay | S14 |
| no fabricated coverage | coverage only from a hash-checked tool file; no op writes figures | S25, malformed tests |
| no stale assessment reuse | `verify` compares inputs and digests | dossier test |
| history kept | assessments stored by digest, never overwritten | API op readiness_assess |
| approval access control | admin token for assess and waivers | real-tool API test |
| safe ingestion | strict parser; paths from records only; JSON inputs schema-checked; API args by regex | malformed tests |
| measured vs inferred | strength on every graph edge; `basis: inferred` on explanations | schema tests |

Not claimed: identity of the people named in waivers (no identity provider); protection against someone who can rewrite both a record and its digest and the campaign audit log (the digests detect accidental change and one-sided edits, not a full rewrite by an insider).
