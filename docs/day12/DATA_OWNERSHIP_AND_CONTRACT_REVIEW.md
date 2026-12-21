# Data ownership and contract review

| Data | Owner (writes) | Readers | Contract | Day 12 change |
|---|---|---|---|---|
| Sealed execution records | `ava_evidence.manifest` | VOE intake, graph ingest, CLI, repro | Schema `ava-evidence/1.0`; digest over the record | None |
| Validation findings | `ava_evidence.validate` | trust, VOE, ingest | `ValidationResult(state, findings, integrity)` | New finding codes: `missing:source.commit_in_repository`, `unchecked:source.commit_in_repository`. Callers that pass no `repo` base see no change. |
| Trust assessment | `ava_evidence.trust` | VOE (passes only SUPPORTED/VERIFIED on as pass), graph ingest (`trust` prop), CLI | Six separate dimensions plus `overall` and the deciding rule | `independent_verification` keeps its value set; human and same-program checks now land in `NOT_INDEPENDENT`. New helper `program_fingerprint`. |
| Graph nodes and edges | `GraphStore` API only (`upsert_node`, `upsert_edge`, `remove_edges_from`) | everything in `ava_graph` | `revision` bumps on every write that changes something | Now load-bearing: the history cache trusts it. In-place edits need `history.invalidate()`. |
| Derived history | `ava_graph.intel.history` | intel, campaign, API | Facts dicts and lists | Cached per revision; callers get copies. |
| Raw experiment results | `research/day11`, `research/day12` | docs | JSON plus manifest | Day 11 raw files untouched. |

**Gap found:** VOE's intake (`voe/evidence_intake.py`) passes its `base_dir` straight through, so fix 3 works for a caller that gives `{"run": ..., "repo": ...}`. But `assessment()` without a `base_dir` re-checks against the store's own copies, where `repo` is a plain folder, so the commit stays unchecked there. Recording the checkout path at intake is a Day 13 item.
