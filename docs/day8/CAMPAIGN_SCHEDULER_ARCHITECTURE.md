# Campaign scheduler architecture

Code: `ava_graph/campaign/scheduler.py`. A campaign lives in one directory:

```
<root>/<campaign_id>/
  campaign.json        the plan, written once as bytes; its sha256 is the first audit entry
  audit.jsonl          hash-chained log (intel.patch.append_log), one entry per transition or decision
  records/<eid>.json   one sealed ava-evidence record per run
  results.json         counts, failing tests, measured durations, decisions, unmet items
  CANCEL               present after a cancel request
```

## States
`PLANNED → APPROVED → QUEUED → STARTED → COMPLETED | FAILED | CANCELLED | BLOCKED`. The table `TRANSITIONS` is the only way a state changes, and the state is always read back from the audit log, not from a field that could be edited. A `BLOCKED` or `FAILED` campaign can be re-approved.

## Approval
- `approve(cdir, engineer, allow_external=False)` needs a named engineer. An empty name or `ava` is refused.
- `run()` refuses any campaign that is not `APPROVED` (`test_campaign_runs_only_after_a_named_engineer_approves`).
- A runner that declares `external=True` (anything outside this process's fixture) blocks the campaign unless the approval said `allow_external` (`test_external_runner_needs_explicit_approval`).
- `load()` re-checks the audit chain and the plan digest. A changed `campaign.json` or an edited log is refused (`test_tampered_campaign_is_refused`).
- The API has no run op. `campaign_decision` (admin role) can only approve or cancel; it returns `executed: false`.

## Execution
- A thread pool with `workers` slots. A test starts only when its prerequisites have finished and its resources (catalogue `resources`, e.g. `tinysim: 2`, `bigmem: 1`) are free. If a test needs more of a resource than the pool has, the campaign is `BLOCKED` before anything starts (`test_resources_limit_parallelism`).
- If a prerequisite fails or errors, its dependents are not run; they are recorded as `blocked` with the reason (`test_failed_prerequisite_blocks_dependents`).
- Retries apply only to runs with no verdict (a runner error or timeout), up to the plan's retry count, each logged as `retry`. A test that failed is never retried to get a pass (`test_errors_are_retried_and_fails_are_not`).
- Cancellation writes `CANCEL`; no new run starts after it, and the campaign ends `CANCELLED` (`test_cancellation_stops_launching`).
- An error that survives its retries ends the campaign `FAILED` (`test_unrecoverable_error_fails_the_campaign`).

## Results and provenance
`results.json` holds measured wall time, the sum of measured run times, the plan's estimates next to them, and `parallel_efficiency` = run sum / (wall time × workers). Every run's record is a sealed `ava-evidence/1.0` record with the commit, configuration, seed, tool and input digests, so it can be ingested into the graph like any other run.

## What exists and what does not
Only the fixture runner (`campaign/bench.make_runner`) exists. There is no Verilator, Spike, Vivado or hardware runner, and nothing here launches one. An Ibex runner is Day 9 backlog work and would declare `external=True`.
