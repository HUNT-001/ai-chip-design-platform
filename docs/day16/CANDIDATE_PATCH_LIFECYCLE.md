# Candidate patch life cycle

Code: `repair.py` (`SYSTEM_ACTIONS`, `ENGINEER_ACTIONS`, `transition`, `state`). Every transition is an entry in the candidate's hash-chained `audit.jsonl` (the Day 7 log); the state is replayed from the log, never stored separately.

```
PROPOSED -> GENERATED                                  system
GENERATED -> REJECTED_BY_STATIC_CHECK                  system
GENERATED -> COMPILE_FAILED                            system (does not apply, lint error, synthesis error)
GENERATED -> VALIDATION_FAILED                         system (screening or validation)
GENERATED -> VALIDATION_INCOMPLETE                     system (no verdict, plan blocked, formal missing)
GENERATED -> VALIDATION_PASSED                         system
VALIDATION_INCOMPLETE -> VALIDATION_* again            system (re-validation)
VALIDATION_PASSED -> REQUIRES_HUMAN_REVIEW             system, only with a VALIDATED VOE check and an assessment
REQUIRES_HUMAN_REVIEW -> APPROVED                      a named engineer only
any state before a terminal one -> REJECTED            a named engineer
any state before a terminal one -> SUPERSEDED          system or engineer
```

Terminal: APPROVED, REJECTED, SUPERSEDED, REJECTED_BY_STATIC_CHECK. `system` cannot approve, and an actor named `system` or starting with `ava` is refused for approve and reject (`test_lifecycle_system_cannot_approve_and_tampering_is_caught`). Approval re-runs VOE and is refused if any finding exists. Running a validation also needs a named engineer (`validation_approved` entry).

A changed `patch.diff` (digest differs from `candidate.json`) or a broken audit chain makes `load` raise, so a tampered candidate cannot move.
