# Day 15 change control report

- Branch: `feat/day15-risk-aware-planning`, local only, from `main` a7800cf. Not pushed, no issue, no PR, no tag, no release.
- Commits are authored by HUNT-001, with no AI attribution. Red tests first: 59344c6 (tests only), then the fixture (2eb808d), then the implementation (49cebe3); later commits listed by `git log a7800cf..`.
- Paths never staged: `python`, `Atlassian.md`, `docs/audit/`, `voe_stoch3/power_h.py`, `corpus/*` (checked with `git diff --name-only a7800cf..`).
- Files changed outside new directories: `ava_graph/schema.py` (5 node kinds, 15 edge kinds added; none changed or removed), `ava_graph/api.py` (4 operations added; existing ones untouched).
- Not touched: `voe*/` packages and scripts, `ava_evidence/`, `ava_graph/vcampaign/`, `ava_graph/campaign/`, CI workflow.
- Execution: RTL was run only from this repository's `phase15/` fixture, in a scratch directory, through the Day 14 runner (allow-listed environment, CPU, memory and file limits).
- Release candidate: not modified.
