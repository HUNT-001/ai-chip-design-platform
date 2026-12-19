# Observability and operations

## Event model
`ava_graph.reliability.event(component, operation, status, correlation_id, duration_s, error_class, **ids)` writes one JSON line on the `ava.events` logger. Fields: `ts`, `component`, `operation`, `status`, `correlation_id`, `duration_s`, `error_class`, plus identifiers such as `campaign_id`, `execution_id`, `role`, counts. Only scalars and short id lists are accepted, so a record body, RTL text, token or artifact content cannot end up in an event by accident.

| Workflow | Correlation id | Ids carried | Where |
|---|---|---|---|
| API request | `request_id` (from `X-Request-Id` if well-formed, else generated), returned in every response | op, role, campaign_id | event + audit log line |
| Campaign run | campaign_id | execution_id per run row, error_class | `results.json`, `audit.jsonl`, events on failure and recovery |
| Recovery | campaign_id | records_kept | event + audit entry |
| Reconcile | (run-level) | gap counts | event + returned report |

The project id is the service instance today (one graph per service); there is no project field to carry (R2).

## Health
API op `health` (reader): graph revision and size, load warnings (torn journal), snapshot and journal sizes, unsaved writes, whether each configured root is usable, campaign counts by state, and **stuck campaigns** (QUEUED/STARTED whose run lock is missing or stale). `status` is `ok` or `degraded` with `failing_parts`. CLI: `python -m ava_graph ops stuck --campaign-root <dir>`.

## Monitoring conditions and where each shows
| Condition | Signal |
|---|---|
| Failed campaigns | `health.parts.campaigns.by_state.FAILED`; audit `fail` entry with `error_classes` |
| Stuck executions | `health.parts.campaigns.stuck`; `ops stuck` |
| Repeated retries | audit `retry` entries with `error_class`; `results.retried`, `results.dead_letter` |
| Graph ingestion failures | ingest `quarantined` / `conflict`; `ops reconcile` gaps |
| Evidence validation failures | `evidence_validation_failure` rows; campaign status `UNTRUSTED` |
| Storage growth | `health.parts.snapshot` byte counts; perf report storage rows |
| Long executions | run row `duration_s` vs plan `estimated_s` |
| Resource exhaustion | `execution.signal` and `execution.isolation` in the record |

## Forge
The campaign panel (Day 8) already shows results, unmet requirements and decisions; Day 9 adds `panel_error` when the panel itself fails. A Forge view of `health` is Day 10 work and waits for M7 (X7).

## Not done
No metrics backend or dashboard; no alerting. Events go to Python logging, where the deployment decides the sink.
