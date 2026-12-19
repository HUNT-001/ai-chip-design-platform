# Day 9 readiness report

Checked 2026-12-19 against `main` `b7568d7f` (Day 8, PR #227). Everything below was checked in code or by running tests, not taken from earlier reports.

## Repository state
- `main` CI green on `b7568d7f` (3.10, 3.11, 3.12, Windows, orchestrator smoke).
- PR #229 (the campaign cancel-marker fix) was open when this audit started and merged later the same day. Day 9 does not touch `cancel()`; the branch merges cleanly on top of it.
- No uncommitted work in the worktree. Day 9 is on `feat/day9-reliability`, local only.
- Past chats: the "AI chip design platform development" chat came up in search with an earlier audit brief that asked about timeouts, partial writes, resource limits and an error taxonomy. I used only that search excerpt; I did not open the chat. No other chat was asked anything.

## Components: what exists and what is tested
| Component | Code | Tested by | State |
|---|---|---|---|
| AVA execution | `ava_patched.py`, `AGENT_*`, `validation/ibex` | full suite, orchestrator smoke in CI | Works on recorded data. **No simulator run here or in CI.** |
| VOE trust kernel | `ava_evidence/` (manifest, validate, trust, store); `voe*/` research on hold (#149) | evidence tests | Works. VOE research code is not part of the pipeline. |
| Provenance | `ava_evidence/manifest.py` | evidence provenance tests | Works. Day 9 found that a signal-killed run was recorded as a test fail (fixed). |
| Verification graph | `ava_graph/store.py`, `ingest/`, `queries.py` | graph tests | Works. Day 9 found two crash-safety gaps (fixed). |
| Root cause, regression, clustering, recommendations | `ava_graph/intel/` | `test_intel.py` | Works on fixtures. Real Ibex sample has no passing runs. |
| Debugging and patch validation | `intel/debug.py`, `patch.py`, `patch_validation.py` | `test_day7.py` | Works on the fixture. No Ibex patch validated. |
| Risk, campaigns, scheduling | `ava_graph/campaign/` | `test_day8.py` | Works on the fixture. Day 9 found campaign records could not be ingested (fixed). |
| Forge | `forge.py` payloads; app in `ava-triage-forge` | Forge contract test | AVA side works. Forge panels for Days 6–8 not built (X7). |
| Teamwork Graph | none | none | Not implemented (designed only, optional). |
| Orchestration | `ava_patched.py` pipeline; campaign scheduler | smoke test; `test_day8.py` | Two separate paths; the scheduler runs only the fixture. |

## Day 8 claims that did not hold
- Day 8 said each campaign record "can be ingested into the graph like any other run". It could not: the planner passed the graph's text seed (`"1"`) into records, and validation quarantined them (`invalid:seed`). Nothing had tested it. Fixed on this branch, with a test.

## Blockers
- No Verilator, Spike, Vivado or hardware here; everything executed runs on the synthetic `tinysoc-c` fixture.
- No container or VM isolation available here, so untrusted execution can only be designed, not demonstrated (see `SECURITY_THREAT_MODEL.md`).

## Result
Ready for Day 9 on `main`. Minimum prerequisite fixed first: the reliability and data-consistency bugs listed in `SYSTEM_RELIABILITY_ASSESSMENT.md`.
