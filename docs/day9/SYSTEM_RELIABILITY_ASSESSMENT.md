# System reliability assessment

What I checked, what failed, what I changed. Red tests for every fix ran on `main` `b7568d7f` first (`raw/red_tests_on_main_b7568d7f.txt`, `raw/red_security_tests_on_main.txt`, `raw/red_signal_exit_counted_as_fail.txt`, `raw/red_campaign_records_not_ingestible.txt`).

## Failures that could lose evidence or turn an incomplete workflow into a result
| # | Area | Failure on main | Consequence | Fix (Day 9) |
|---|---|---|---|---|
| F1 | Graph journal | a crash during an append leaves a torn last line; `GraphStore.load` raised | the service cannot start after a crash | load skips a torn **last** entry and reports it in `load_warnings`; damage elsewhere still raises; save and flush fsync |
| F2 | Ingest | `ingest_record` writes the Execution node first; an error later left a partial graph that a retry reported as `unchanged` | an execution silently missing its revision, evidence or failures | `ingest_complete` flag set after the last write; a retry runs again |
| F3 | Scheduler | an unexpected error inside `run` left the campaign `STARTED` forever | a campaign that looks running and never ends | the campaign fails with a failure class and partial `results.json` |
| F4 | Scheduler | a record whose digest did not match was counted as a verdict | edited evidence becoming a pass or fail | digest checked first; `evidence_validation_failure` |
| F5 | Scheduler | an interrupted campaign (worker killed) had no way out of `STARTED` | lost work; manual file surgery | `recover()`: keeps records, sets a torn audit tail aside, moves to `BLOCKED`; re-approval resumes and reuses verified verdicts |
| F6 | Scheduler | two `run` calls could both pass the state check; audit appends could interleave | forked audit chain (detected later as UNTRUSTED) | `run.lock` (one run per campaign, heartbeat); state check and append under one lock |
| F7 | Evidence | a signal-killed process was a test **fail** | a simulator crash reported as a design bug | negative exit status is `error` |
| F8 | Campaign records | text seed made every scheduler record invalid for ingest | Day 8 campaign results could never reach the graph | integer seed |

## Lifecycle state machines
- **Campaign:** PLANNED → APPROVED → QUEUED → STARTED → COMPLETED | FAILED | CANCELLED | BLOCKED, plus STARTED → BLOCKED (`interrupt`) on recovery. Transitions only through the table, state read back from the hash-chained log.
- **Run (one task):** attempt → verdict (pass/fail) | non-verdict with a class → bounded retries (`retries_on_error`, default 1) → dead letter (`results.dead_letter`). A verdict is never retried.
- **Patch:** unchanged from Day 7 (approval state machine).

## Failure classes
`component_unavailable`, `execution_failure`, `infrastructure_failure`, `evidence_collection_failure`, `evidence_validation_failure`, `analysis_failure`, `presentation_failure` (`ava_graph/reliability.py`). They appear on every non-verdict run row, every retry audit entry, the campaign's `fail` entry, and API errors (`error.error_class`). The API still shows the exception type and a request id instead of a generic message.

## Inspected and found adequate
Duplicate ingest (idempotent, `conflict` on a different digest), duplicate approval (refused, logged once under concurrency), timeouts in the runner (`execution_failure`), retries (bounded, only non-verdicts), restarts (snapshot + journal reload gives the same executions).

## Graceful degradation
- A missing artifact store or campaign root makes `health` report `degraded` and names the part; queries keep answering.
- If the Forge panel cannot be built, `campaign_status` still returns the state with `panel_error: presentation_failure`.
- An unreadable campaign audit log is reported as `UNTRUSTED`, never as a state.

## Not covered
No database or graph server exists to fail: the store is an in-memory graph with a file snapshot. "Queue" means the scheduler's in-process pool; there is no external queue. Worker processes on other machines don't exist yet.
