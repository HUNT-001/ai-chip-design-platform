# Data consistency and integrity

## Source of truth and derived data
| Data | Kind | Where | Rebuildable from |
|---|---|---|---|
| Sealed execution records (`ava-evidence/1.0`) | source of truth | campaign `records/`, run directories | (none, they are the evidence) |
| Artifacts (logs, reports, coverage) | source of truth | run directories | (none) |
| Campaign plan and audit log | source of truth | `campaign.json`, `audit.jsonl` | (none) |
| Graph snapshot + journal | derived | `graph.json`, `graph.json.journal` | records + git + RTL scan |
| `results.json`, Forge panels, reports | derived | campaign dir, API | records + audit log |

## Identifiers
- `execution_id` is stable: the scheduler builds it as `<campaign>-<test>-r<n>-a<attempt>`, so a retry or a resume never reuses an id, and a record file is never overwritten.
- Graph node ids are hashes of each kind's key properties, so re-ingest gives the same ids.
- `record_digest` is the canonical-JSON SHA-256 of a record; it is checked when a record is ingested, reused, reconciled or backed up.
- Commit references are full SHAs from git; RTL revisions are graph `Revision` nodes keyed by repo, commit and dirty flag.

## Transactions and synchronisation
Graph ingest and campaign record writes cannot be atomic together: they are different files written by different steps. The strategy is **records first, graph second, reconcile to repair**:
1. The scheduler writes each record atomically before anything else uses it.
2. Ingest is idempotent: same id and digest is `unchanged` (only when the earlier ingest finished, `ingest_complete`), same id with another digest is `conflict`, never an overwrite.
3. `ops.reconcile` compares records with the graph and names: records missing from the graph, digest mismatches, half-finished ingests, records that no longer verify, and graph executions whose campaign has no record. `--ingest` fills the gaps.

## Integrity checks in place
Digest on every record use; artifact re-hash at ingest; hash-chained campaign and patch audit logs; plan digest at creation; checksummed backup packages. All are tamper-evident, not signed.

## Tested (`tests/test_day9.py`)
Half-finished ingest completed on retry; duplicate approvals under 8 threads logged once; concurrent runs refused; reconcile finds missing and edited records, then fills the gaps; campaign records ingest cleanly; a restart reloads every execution.

## Known gaps
A writer with file access can replace a record and its audit chain together (R5). Reconcile re-hashes artifacts only while the run directory still exists; otherwise the record is ingested with lower trust, which the assessment shows.
