# Verification campaign state machine

```
CREATED -> VALIDATED -> PLANNED -> QUEUED -> RUNNING -> ANALYZING -> COMPLETED
                                                                    PARTIALLY_COMPLETED
                                                                    TIMED_OUT
                                                                    INCOMPLETE
                                                                    FAILED
                                                                    CANCELLED
                                                                    INVALID
CREATED -> INVALID (a spec that fails validation; nothing is stored or run)
```

PLANNED to RUNNING mirror the Day 8 scheduler's PLANNED/APPROVED, QUEUED and STARTED; the scheduler's own transitions are unchanged. The campaign's states are `vstate` entries in the same hash-chained `audit.jsonl`, so one tamper-evident log holds both.

## How the final state is decided (`assess.final_state`)

1. CANCELLED if the scheduler was cancelled.
2. INVALID if any record or its evidence is broken (assessment rule A1).
3. COMPLETED if every required objective was addressed: every stage that addresses it reached a PASS or FAIL backed by evidence.
4. TIMED_OUT if an unaddressed required objective has a stage that timed out.
5. FAILED (scheduler failed) or INCOMPLETE if no stage reached a verdict at all.
6. PARTIALLY_COMPLETED if some required objective was addressed and some was not.

COMPLETED never means the design passed. A campaign with a counterexample is COMPLETED and its assessment is VIOLATED (`tests/test_day14_vcampaign.py::test_s08_*`).
