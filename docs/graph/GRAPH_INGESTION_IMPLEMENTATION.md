# Graph ingestion

Code: `ava_graph/ingest/` and `ava_graph/pipeline.py`. Tests:
`tests/test_graph_ingest.py` (15 cases on real sealed records, plus a build of
this repository's own RTL and history).

## Sources and what each one adds

| Ingester | Reads | Adds | Strength |
|---|---|---|---|
| `rtl.ingest_rtl` | every `.v/.sv/.vh/.svh` file in the repo | `SourceFile`, `Module`, `FILE_CONTAINS_MODULE`, `MODULE_DEPENDS_ON_MODULE` from instances | recorded; an instance whose module name exists in several files is inferred, one edge per candidate |
| `design.ingest_ibex_rtl` | an Ibex clone (`--ibex`), `rtl/` only | the same for Ibex, under `lowRISC/ibex@<commit>` | recorded |
| `git.ingest_commits` | `git log --name-status --diff-merges=first-parent` | `Commit`, `COMMIT_CHILD_OF`, `COMMIT_MODIFIES_FILE`, `committed_utc` | recorded |
| `design.ingest_known_defects` | `validation/ibex/rtl_bugs.py` (#217) | `KnownDefect` and the module it is planted in | recorded |
| `records.ingest_record` | one sealed AVA execution record and its files | `Execution`, `Test`, `Campaign`, `Configuration`, `Seed`, `ToolVersion`, `Revision`, `Commit`, `Evidence`, `Assessment`, `Exception`, `Failure`, `Bug`, `Coverage` and the edges between them | recorded; signature and assessment edges derived |
| `git.link_sources` | git blobs | `EVIDENCE_COPY_OF_FILE` from a source copy (`_src/<path>`) to the repo file | derived, and only if the copy's sha256 equals the blob's at the run's commit |
| `design.annotate_failures` | a fixed table of which Ibex module executes which instruction class | `FAILURE_AFFECTS_MODULE` for result mismatches (REG, MEM, CSR, X0) | inferred, with the basis in the edge |

## The record path, step by step

1. `ava_evidence.validate` runs first. An INVALID record (digest does not match,
   an artifact changed after sealing, malformed) is **quarantined**: nothing
   from it enters the graph, and the reason is returned.
2. If the execution id is already in the graph with the same digest, the
   result is **unchanged** and nothing is written. With a different digest it
   is a **conflict**: the stored execution is kept and the new one refused.
3. `ava_evidence.trust.assess` gives the Day 3 assessment. The execution's
   `trust` is that assessment's `overall`, and the `Assessment` node records the
   rule and the reasons. The graph never computes trust itself.
4. Artifacts become `Evidence` nodes keyed by sha256, so two runs that read the
   same input share one node. Inputs, sources and configs are read; outputs are
   produced.
5. A `bug_report.json` output is re-read only if its bytes still hash to the
   record's sha256. Each mismatch becomes a `Failure` with the Forge signature
   `sha256("type|field|mnemonic")[:12]`; the signature is its `Bug`.
6. `evidence_refs` become `EXECUTION_CITES_EXECUTION`. A cited execution not yet
   ingested is a stub (no digest, no trust); when its record arrives it fills in.

## Guarantees and how they are tested

| Guarantee | Test |
|---|---|
| Re-ingesting a record changes nothing (same revision, same counts) | `test_ingesting_the_same_record_twice_changes_nothing` |
| A tampered record adds nothing | `test_a_tampered_record_is_quarantined_and_adds_nothing` |
| A changed artifact is caught | `test_an_artifact_changed_after_sealing_is_quarantined` |
| Same id, other digest is refused | `test_the_same_execution_id_with_another_digest_is_a_conflict` |
| No edge without provenance or outside the schema | `test_every_edge_has_provenance_and_fits_the_schema` |
| A source copy that is not git's file is not linked | `test_a_source_copy_that_differs_from_git_is_not_linked` |
| Failure signatures equal Forge's | `test_a_bug_report_gives_failures_with_forge_signatures` |
| Ambiguous instances are inferred, not recorded | `test_an_instance_with_several_candidates_is_only_inferred` |
| Incremental update: only new executions are linked and annotated | `test_the_pipeline_on_this_repository_is_idempotent` and the real-data run below |

## Incremental updates and persistence

`pipeline.update` ingests only new records, links sources and annotates
failures for the new executions only. `GraphStore.save` writes a snapshot;
every later write is appended to `<snapshot>.journal`, and `GraphStore.load`
replays it. The service writes the journal after each ingest, so a restart
loses nothing. Loading re-checks every node id against its key and every edge
against the schema, so a hand-edited snapshot is refused.

## Real run (measured in the cloud container)

`pipeline.build` on this repository at 0f4fab9 with the Ibex clone and the
480-record sample campaign: 2.6 s.

| Step | Result |
|---|---|
| rtl | 199 files, 272 modules, 83 recorded and 188 inferred instance edges, 3 unresolved |
| ibex | 33 files, 30 modules, 46 recorded edges, 41 unresolved (`prim_*` modules live outside `rtl/`) |
| git | 862 commits, 19,321 file changes |
| known defects | 7 |
| records | 480 ingested, 0 quarantined, 0 conflicts, 646 failures; trust FAILED 402, INCOMPLETE 78 |
| source links | 480 executions linked |
| annotation | 292 failures linked to an Ibex module, 354 left unlinked because they are not result mismatches |
| total | 14,289 nodes, 43,372 edges |

Running `update` again on the same records: 480 unchanged, 0 linked, node and
edge counts unchanged.

## The sample dataset

`ava_graph/sample/ibex_campaign.py` runs the real AGENT_D comparator at six
revisions of this repository (c344dd40, 92a37751, a67861e0, da660a4f,
670b827b, 0f4fab9f) on the round-1 Ibex/Spike recordings with one injected
trace fault per test (4 programs × 20 rows). **Every failure in it is an
injected trace fault, not an RTL bug.** It is useful because its history is
known: #159 (a67861e0) and #196 (da660a4f) changed the comparator's verdict on
known tests, so the regression query can be checked against what really
happened. Query outputs from it are in `docs/graph/sample/`.
