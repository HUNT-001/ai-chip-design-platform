# Graph security and consistency audit

Code: `ava_graph/audit.py` (`python -m ava_graph audit --graph <snapshot>
[--records <dirs>]`), plus checks built into the store, the ingesters and the
API. Tests: `tests/test_graph_audit.py`, `tests/test_graph_schema_store.py`,
`tests/test_graph_ingest.py`, `tests/test_graph_api.py`.

The audit only reads. It exits 0 when there are no errors and 2 when there
are, so it can gate a pipeline.

## The rule this protects

A graph result must not gain more evidentiary authority than its source
records. Three things enforce it:

1. **Only sealed records enter.** An execution comes in only through
   `ava_evidence.validate` and `trust.assess` (Day 3). An invalid record is
   quarantined and adds nothing; an artifact changed after sealing is caught by
   its hash.
2. **Trust is copied, not computed.** An execution's `trust` is its own Day 3
   assessment's `overall`, for its current digest. The audit checks this
   (`trust`).
3. **Answers carry the weakest trust.** Every query returns `authority`, the
   weakest trust among the executions it rests on, and the root-cause verdict
   refuses to call a cause established on INCOMPLETE or weaker records.

A path is also only as strong as its weakest edge: one inferred edge makes the
whole answer inferred, and inferred answers are reported apart from confirmed
ones.

## Threats, controls and tests

| Threat | Control | Where | Test |
|---|---|---|---|
| Cycles | commit cycles are errors; module, reproduction and citation cycles are warnings (Verilog can't instantiate cyclically, so one means a parsing problem); traversals keep a visited set, so a cycle cannot loop | `audit.check_cycles`, `queries` | `test_a_module_cycle_is_a_warning_and_a_commit_cycle_an_error` |
| Duplicate nodes or edges | ids are a hash of the natural key, so the same fact always has the same id; upserts merge provenance | `schema.node_id`, `store.upsert_*` | `test_ids_are_stable...`, `test_upserts_are_idempotent` |
| Stale records | records on disk whose digest differs from the graph's copy; assessments of an older digest | `audit.check_stale`, `check_trust` | `test_records_on_disk_that_changed_or_are_missing_are_reported` |
| Invalid references | an edge needs both ends to exist when written and when loaded; the audit re-checks | `store.upsert_edge`, `audit.check_edges` | `test_an_edge_needs_both_ends_to_exist`, `test_a_tampered_id_a_dangling_edge...` |
| Wrong direction | each edge kind names its source and target kinds | `schema.check_edge` | `test_edges_must_go_the_schema_direction` |
| Forged strength | each edge kind has a maximum strength; `FAILURE_AFFECTS_MODULE` can only be inferred | `schema.check_edge`, audit `edge_rules` | `test_an_edge_cannot_claim_more_strength...`, `test_a_tampered_id_a_dangling_edge_and_a_forged_strength_are_errors` |
| Tampered snapshot | loading re-derives every id from its key and re-checks every edge | `store.from_dict` | `test_a_tampered_snapshot_is_refused`, `test_a_snapshot_edge_that_breaks_the_schema_is_refused` |
| Untrusted metadata | properties must be plain JSON data; strings with control characters are flagged; nothing from a record is ever run or used as a query | `store.clean_props`, `audit.check_props` | `test_properties_must_be_plain_data`, `test_control_characters_in_untrusted_metadata_are_reported` |
| Injection | there is no query language: the API has 12 named operations with fixed argument forms (ids and hashes checked by pattern). No SQL is built from input; the benchmark binds every value as a parameter | `api.OPS`, `api._s` | `test_graph_api.py` (an SQL-injection-shaped commit is refused as `bad_request`) |
| Path traversal | API ingest only reads under its ingest root; `../` is refused | `api.op_ingest` | `test_graph_api.py` |
| Expensive traversals | every query has a budget (20,000 nodes, depth 8, 500 results); the audit flags nodes with more than 5,000 edges of one kind | `queries.Budget`, `audit.check_hubs` | `test_a_budget_stops_a_traversal_that_is_too_large`, `test_a_hub_node_is_flagged_as_an_expensive_traversal` |
| Inconsistent updates | a record is fully validated and assessed before anything is written; the API serialises requests with a lock; snapshots are written to a temp file and renamed; the adjacency index is re-checked against the edges | `records.ingest_record`, `api.GraphService`, `store.save`, `audit.check_index` | `test_snapshot_round_trip_and_journal_replay`, index checks in audit tests |
| Same id, different content | a record with a known execution id and a different digest is a conflict, not an overwrite | `records.ingest_record` | `test_the_same_execution_id_with_another_digest_is_a_conflict`, API `conflict` test |
| Missing provenance | every edge needs at least one provenance entry of a known form (`record:`, `git:`, `file:`, `annotation:`, `report:`, `derived:`, `import:`) | `schema.check_edge` | `test_an_edge_needs_well_formed_provenance`, `test_every_edge_has_provenance_and_fits_the_schema` |
| Non-idempotent ingest | the same record, git range or RTL twice changes nothing; the whole pipeline twice on this repository gives the same graph | ingesters | `test_ingesting_the_same_record_twice_changes_nothing`, `test_git_ingest_is_idempotent`, `test_the_pipeline_on_this_repository_is_idempotent` |
| Source copy differs from git | a copied source file is linked to the git file only if the bytes match by hash | `ingest.git.link_sources` | `test_a_source_copy_that_differs_from_git_is_not_linked` |
| Leaking secrets | tokens stored only as hashes; the audit log names a token by a hash prefix and never logs a record body; errors give no traceback | `api` | audit-log and internal-error tests |
| Exposing the server | `serve` binds to 127.0.0.1 and refuses a public address without `--allow-remote` | `__main__` | `test_serve_refuses_a_public_address_without_the_flag` |

## Result on the real sample

`python -m ava_graph audit --graph sample_graph.json --records <campaign dir>`
on the 14,289-node graph built from the Ibex campaign
(`docs/graph/sample/audit.json`), run here in 1.2 s:

- 0 errors
- 3 warnings, all `expensive_traversal`: the repository node has 10,698 files,
  and two commits each change over 6,600 files (both import the Ibex tree).
  Queries never fan out through these nodes by default, but a future query
  that does would hit the budget
- 480 records on disk checked, 0 missing from the graph, 0 stale

## Known gaps

- **Crash during a journal append.** A half-written last line would stop the
  snapshot from loading until it is removed. A recovery step that drops an
  unparseable final line is a small follow-up I have not written.
- **Not transactional across many writes.** A record's writes happen after
  validation, but an unexpected exception halfway through would leave a
  partial execution. The audit would show it (missing assessment); there is no
  rollback.
- **Single process.** The lock protects one service. Two processes writing
  the same snapshot are not coordinated.
- **No signatures.** A record's digest proves the bytes match what was
  sealed, not who sealed them, as in Day 3. Nothing here claims cryptographic
  authenticity.
- **The design annotation is trusted input.** The instruction-to-module map is
  a file in this repository, reviewed like code. Its links are always marked
  inferred.
