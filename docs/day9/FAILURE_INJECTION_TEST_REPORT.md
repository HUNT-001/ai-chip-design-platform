# Failure injection test report

Suite: `tests/test_day9.py`, 22 tests, all controlled and local: the synthetic `tinysoc-c` fixture, temporary directories, simulated kills (an exception in the runner), a bounded busy loop under a 1 s CPU limit, and a 0.5 s timeout. No real data, no external system, nothing malicious executed.

Columns: **D** detected, **R** recorded with the right class, **C** existing records not corrupted, **E** evidence integrity kept, **V** recovered where supported, **T** trust state correct, **F** visible to Forge/API.

| Failure simulated | Test | D | R | C | E | V | T | F | Red on main? |
|---|---|---|---|---|---|---|---|---|---|
| API service: deeply nested body | `test_deeply_nested_request_is_rejected_not_crashing` | ✓ | 400 | ✓ | ✓ | n/a | ✓ | ✓ | yes |
| API: token guessing | `test_repeated_bad_tokens_from_one_client_are_rate_limited` | ✓ | 429 | ✓ | ✓ | n/a | ✓ | ✓ | yes |
| API: error tracing | `test_api_errors_carry_request_id_and_class` | ✓ | class + request id | ✓ | ✓ | n/a | n/a | ✓ | (new feature) |
| Graph store: torn journal tail | `test_torn_journal_tail_does_not_stop_the_graph_loading` | ✓ | load_warnings | ✓ | ✓ | ✓ | ✓ | health | yes |
| Graph ingest interrupted | `test_interrupted_ingest_is_completed_on_retry` | ✓ | ingest_complete | ✓ | ✓ | ✓ | ✓ | reconcile | yes |
| Artifact storage unavailable | `test_health_reports_stuck_campaign_and_missing_storage` | ✓ | degraded | ✓ | ✓ | n/a | ✓ | health | (new feature) |
| Interrupted worker / campaign | `test_interrupted_campaign_is_recovered_and_resumed` | ✓ | interrupt entry | ✓ | ✓ | ✓ (records reused) | ✓ | status | yes |
| Unexpected platform error mid-run | `test_unexpected_error_inside_a_run_fails_the_campaign` | ✓ | infrastructure_failure | ✓ | ✓ | partial results kept | ✓ | status | yes |
| Duplicate request (approval ×8 threads) | `test_duplicate_approval_is_refused_and_logged_once` | ✓ | logged once | ✓ | chain ok | n/a | ✓ | ✓ | not run on main |
| Concurrent campaign runs | `test_concurrent_runs_of_one_campaign_cannot_both_start` | ✓ | refused | ✓ | chain ok | n/a | ✓ | ✓ | (lock is new) |
| Corrupted / edited record | `test_tampered_record_is_not_counted_as_a_verdict` | ✓ | evidence_validation_failure | ✓ | ✓ | n/a | ✓ | status | yes |
| Execution timeout | `test_execution_timeout_is_an_execution_failure_not_a_test_failure` | ✓ | execution_failure, dead letter | ✓ | ✓ | n/a | ✓ | status | not run on main |
| Resource exhaustion (CPU) | `test_cpu_exhaustion_is_stopped_by_the_limit_and_recorded` | ✓ | error + signal | ✓ | ✓ | n/a | ✓ | record | yes (was "fail") |
| Component unavailable | `test_runner_component_missing_is_classified_unavailable` | ✓ | component_unavailable | ✓ | ✓ | n/a | ✓ | audit | (classes new) |
| Forge panel fails | `test_panel_failure_degrades_to_status_without_panel` | ✓ | presentation_failure | ✓ | ✓ | status kept | ✓ | ✓ | (new) |
| Torn campaign audit log | `test_torn_campaign_audit_is_untrusted_then_repaired_by_recover` | ✓ | UNTRUSTED | ✓ | bytes kept | ✓ | ✓ | ✓ | (new) |
| Recovery after restart | `test_restart_reloads_every_ingested_execution` | ✓ | n/a | ✓ | ✓ | ✓ | ✓ | n/a | not run on main |
| Records vs graph drift | `test_reconcile_finds_and_repairs_gaps_between_records_and_graph` | ✓ | gaps named | ✓ | edited record refused | ✓ | ✓ | report | yes (seed bug) |
| Campaign records reach the graph | `test_campaign_records_are_ingestible` | ✓ | n/a | ✓ | ✓ | n/a | ✓ | n/a | yes (seed bug) |
| Backup corruption | `test_backup_verify_and_restore_detect_damage_and_mark_restored` | ✓ | changed file named | ✓ | ✓ | partial restore | restored copy marked | report | (new) |
| Host secret offered to a run | `test_isolated_run_does_not_pass_host_secrets_and_records_the_limits` | ✓ | isolation recorded | ✓ | ✓ | n/a | ✓ | record | yes |
| Memo staleness | `test_execution_facts_memo_is_scoped_and_follows_writes` | ✓ | n/a | ✓ | ✓ | n/a | ✓ | n/a | (new) |

## Not simulated, and why
- Database or graph-server outage: there is no separate database or graph server; the store is in-process. Its file failures are covered above.
- Queue failure: there is no external queue.
- Memory exhaustion: under a memory limit Python raises `MemoryError` and exits 1, which posix semantics read as a test fail (R7). I did not add a test that would pass for the wrong reason.

Full-suite results are in `DAY_9_EXECUTION_REPORT.md`.
