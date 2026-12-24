# Human repair approval workflow

1. The platform proposes, explains, validates and assesses a candidate; it ends in REQUIRES_HUMAN_REVIEW at best.
2. The engineer reads the assessment, the diff and the comparison (Forge panel, `repair_candidate` API op, or `python -m ava_graph.repair panel`).
3. The engineer decides:
   - API: `repair_decision` (admin role) with `case_id`, `candidate_id`, `decision` (approve/reject), `engineer`, `note`;
   - CLI: `python -m ava_graph.repair decide --case DIR --candidate RP-... --repo R --engineer NAME --decision approve`.
4. `assess.decide` refuses an actor named `system` or starting with `ava`, refuses approve outside REQUIRES_HUMAN_REVIEW, and re-runs VOE before an approve. The decision is appended to the hash-chained audit log with the engineer's name and note.
5. Nothing else happens. The answer always says `applied: false, committed: false, pushed: false, merged: false`. The engineer applies an approved `patch.diff` with their own tools, on their own branch, through the repository's normal review.

The platform never merges a patch, commits to a protected branch, pushes, edits the release candidate, publishes a design, or marks an unapproved repair accepted. No code path in `ava_graph/repair/` calls `git push`, `git merge` or a hosting API.

Running a validation is also gated: `validate(..., approved_by=NAME)` refuses `system` and `ava*` actors and records `validation_approved` in the log.
