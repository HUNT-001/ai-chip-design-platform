# Day 16 change control report

Branch `feat/day16-guarded-repair`, from `main` 7ff0f9c (Days 1-15). Local only: not pushed, no issue, no PR, no tag. All commits authored by HUNT-001.

## Commits

| Commit | Change |
|---|---|
| ba026af | Day 16 tests (red first) |
| 3fc52fa | graph node and edge kinds |
| 3885519 | triage and correlation |
| 3597476 | localization, root cause, experiments, sandbox |
| d997e83 | candidate generation and validation |
| 41211c3 | service, graph export, CLI, read-only API ops |
| 5d76ab7 | fault-injection evaluation harness |
| 8cc2a8e | red tests for the S10 triage bug |
| 9102b20 | triage and root-cause fix for S10 |
| 204da31 | eval metrics summary, utf-8 text I/O, stale cache fix |
| (last) | docs/day16 and raw results |

## Files

New: `ava_graph/repair/*` (14 modules), `scripts/day16_eval.py`, `tests/test_day16_repair.py`, `docs/day16/*`.
Changed: `ava_graph/schema.py` (8 node kinds, edge kinds; additive), `ava_graph/api.py` (two reader ops, one admin op; no run op), `tests/test_cli_encoding_invariant.py` (two new CLI entry points added to its exclusion list, matching how Days 13-15 entry points are listed).

No existing behaviour changed: Day 6/7/13/14/15 modules are called, not edited.

## Protected paths

Not staged and not changed: `python`, `Atlassian.md`, `docs/audit/`, `voe_stoch3/power_h.py`, `corpus/*`. VOE scripts not run or changed. Checked with `git diff --name-only 7ff0f9c..HEAD`.

## Release candidate and repository integrity

- Every experiment and validation ran in a git worktree under the case directory on an `ava-patch/*` branch of the scratch evaluation repository, never in this repository's checkout. Refs are snapshotted before and after (`refs_unchanged: true` in every `validation.json`).
- No candidate was merged, committed to a protected branch or pushed; `validation.json` records `merged: false`, `pushed: false`.
- Approval (`assess.decide`) records a decision and applies nothing.

## Tests

See `DAY_16_EXECUTION_REPORT.md` for the branch and `main` suite counts on this machine.

## Uncommitted work

None after the docs commit, apart from scratch directories under `/tmp` (evaluation repos and campaigns, not part of the repository).
