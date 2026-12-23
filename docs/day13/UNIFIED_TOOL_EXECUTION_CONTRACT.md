# Unified tool execution contract

## Lifecycle

```
DISCOVERED → VALIDATED → CONFIGURED → QUEUED → RUNNING → COMPLETED | FAILED | TIMED_OUT | INCOMPLETE
     └──────────┴────────────┴─────────→ FAILED          (tool missing, configuration refused)
     └──────────┴────────────┴────────┴─→ CANCELLED      (campaign cancelled before the stage ran)
```

`contract.check_path` enforces the transitions. The existing campaign states (Day 14's `vstate`: CREATED … COMPLETED) stay as they are; this lifecycle is per execution.

| Terminal | Means | Result |
|---|---|---|
| COMPLETED | the tool exited with a status that gives a verdict | PASS, FAIL or INCONCLUSIVE (NONE for builds) |
| FAILED | the execution failed: TOOL_NOT_FOUND, INVALID_CONFIG, MISSING_SOURCE, COMPILE_ERROR, ELABORATION_ERROR, SIMULATION_FAILURE, UNKNOWN | NONE |
| TIMED_OUT | killed at its timeout | NONE |
| CANCELLED | never started | NONE |
| INCOMPLETE | INTERRUPTED, RESOURCE_LIMIT, OUTPUT_MISSING, RECORD_TAMPERED, or the output contradicts the exit status | NONE |

A failing test is COMPLETED with result FAIL: the execution worked and found a failure. A failed execution says nothing about the design.

## Rules a result must keep (`check_execution`)

1. `record_digest` equals the record's, and the record matches its digest; otherwise only INCOMPLETE/NONE.
2. `exit_status` equals the record's.
3. COMPLETED needs an integer exit status that the runner observed (`observed_by: process_exit`) and evidence integrity that is not broken.
4. PASS needs COMPLETED and a recorded outcome `pass`.
5. TIMED_OUT needs the runner's own timeout and has no result.
6. `design_correctness` is always `NOT_CLAIMED`.
7. With no record, only CANCELLED or INCOMPLETE with result NONE.

A result that breaks a rule goes to `refused` in `executions.json` and is not ingested.
