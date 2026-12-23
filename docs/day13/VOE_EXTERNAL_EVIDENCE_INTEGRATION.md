# VOE external evidence integration

VOE's checks run on every external execution, through `ava_evidence.validate` (the same validator VOE intake uses; `voe/` and the VOE scripts are unchanged and stay paused).

| Brief asks to validate | Where |
|---|---|
| tool identity and version | record `tools[]`; reproduction refuses a different version |
| execution id | unique, in the record and the work directory |
| source revision | `source.commit`, `dirty`, `dirty_paths`; a dirty tree blocks OBJECTIVES_MET (Day 14) |
| configuration | `test.config` and `config_sha256` |
| artifact hashes | every input, repo source, output and log; re-hashed by `validate` with the run and repo bases |
| exit status | observed by the runner (`observed_by`), never parsed from output |
| timestamps | `started_at`, `ended_at`, `duration_s` |
| completeness | required outputs present; `OUTPUT_MISSING` and `INVALID` otherwise |

No adapter can make a pass on its own: the outcome comes from the exit status `run_and_record` saw; `check_execution` refuses PASS without it; a record edited after sealing becomes RECORD_TAMPERED / INCOMPLETE; a log edited after sealing is not read by the classifier.

Limit: records are hashed, not signed. Someone who can rewrite a record and re-seal it can forge one (Day 12: `forged_outcome_resealed`). A trusted runner or signatures would close this.
