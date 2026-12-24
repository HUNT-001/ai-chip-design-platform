# Repair audit trail schema

Each candidate directory holds `audit.jsonl`, the Day 7 hash chain (`intel.patch.append_log`): every entry has `seq`, `at`, `actor`, `action`, `data`, `prev` (the previous entry's hash) and `hash` (sha256 of the entry without `hash`). `intel.patch.verify_log` recomputes the chain.

| Action | Actor | Data |
|---|---|---|
| propose | system | request id, strategy |
| generate | system | diff digest, from, to |
| static_reject | system | problems |
| validation_approved | engineer | engineer |
| compile_fail / validation_failed / validation_incomplete / validation_passed | system | stage, reasons, outcome, from, to |
| validation_recorded | system | sha256 of validation.json, outcome |
| assessment_recorded | system | sha256 of assessment.json |
| ready_for_review | system | VOE state, validation outcome |
| approve / reject | engineer | note, from, to |
| supersede | system or engineer | reason or the candidate that replaced it |

The state is replayed from the `to` fields. The chain shows recorded entries were not edited one by one; it is not a signature, and someone who can rewrite the whole file can rewrite the chain. The case directory adds `case.json` with the sha256 of `triage.json`, `correlation.json`, `localization.json` and `rootcause.json`, which VOE re-checks.
