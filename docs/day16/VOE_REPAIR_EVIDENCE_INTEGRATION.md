# VOE repair evidence integration

Code: `assess.verify(case_dir, cand_dir, repo)` -> `ava-repair-voe/1.0`, `vstate` VALIDATED or INVALID with findings.

Checked from disk, never from a summary:

| Check | How |
|---|---|
| original execution provenance | every record of the failing campaign: record digest, run artifact hashes, every repo source hash against the git blob at the commit the record names, commit equals the failing revision, tree not dirty |
| diagnostic evidence integrity | `case.json` digests of triage, correlation, localization and root-cause files; each experiment's campaign records the same way; each restore diff against its digest |
| patch identity | `patch.diff` against `candidate.json`; the audit chain |
| candidate execution provenance | every record of the candidate campaigns names the candidate commit; control records name the failing revision |
| validation artifact integrity | `validation.json` against the digest the audit log recorded; the validated diff digest equals the candidate's |
| baseline-versus-patch traceability | the two sides above, per record |
| human approval records | every `validation_approved` and `approve` entry has a named actor |

A repair with any finding cannot reach REQUIRES_HUMAN_REVIEW or APPROVED. VOE does not prove who produced a file: SHA-256 shows bytes did not change since they were recorded.

Day 14's own VOE intake (`ava_evidence.trust`) still runs on every campaign the loop starts, so each candidate and control record also has its trust assessment in the campaign analysis.
