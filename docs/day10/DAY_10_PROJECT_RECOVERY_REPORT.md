# Day 10 project recovery report

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Date: 19 December 2026. Starting point: `main` at `0f6d226b` (PR #230 merged). Day 10 branch: `feat/day10-release-candidate`, local only.

## How this was recovered

| Source | What I read | What I did not trust without checking |
|---|---|---|
| Git history and GitHub | merged PRs #216–#232, open issues, every local branch | PR titles: I checked the code behind each claim below |
| Day 1–9 reports | `docs/evidence/`, `docs/graph/`, `docs/intel/`, `docs/day7/`, `docs/day8/`, `docs/day9/`, the Day 1 audit and Day 5–9 coordination notes kept outside the repo | headline numbers: re-run or re-read from raw output where it mattered |
| Earlier design discussions | searched by topic; read through excerpts only | anything that was a plan, not code |
| The test suite | ran it (see `RELEASE_CANDIDATE_ASSESSMENT.md`) | the 3,209 figure from an earlier report (not used) |

Local branches: all 15 local branches are fully merged into `main` (`git cherry` shows no unmerged patch). The working tree on `main` had no uncommitted changes. Nothing from Days 1–9 is stranded.

## Status by area

Legend: **IV** implemented and verified (code + tests that ran here + a real run where the area needs one), **INV** implemented, not verified in its real environment, **D** designed only, **P** partially integrated, **B** blocked, **S** superseded.

| Area | Status | Evidence | Gap |
|---|---|---|---|
| AVA orchestrator (`ava_patched.py`, agents A–L) | INV | CI smoke test; pure-Python suites | no Verilator/Spike run in this environment; tandem runs happen on the laptop |
| Comparator (AGENT_D) | INV | unit and differential tests | #159/#160 still open: 13 of 15 single-field divergences pass |
| Offline Ibex replay (#216) | IV | replay exit 0, 76/76 detected per comparator, 24 inexpressible | uses recorded traces, not a live simulator |
| Ibex RTL bug harness (#217) | B | harness and judge merged and tested | `run_rtl_bugs.sh` never run: needs Verilator + Spike (laptop) |
| Confidence scoring (#218, #220) | IV | verdict caps, `INSUFFICIENT_EVIDENCE`, tests | — |
| Evidence provenance and trust (`ava_evidence/`, #219) | IV | records, seal, validate, trust states, reproduction of a recorded Ibex replay | digests are unsigned (integrity, not authenticity) |
| VOE kernel and policies (`voe/`) | INV | its own tests; research track on hold (#149) | not wired into the Day 10 workflow beyond `ava_evidence` |
| Verification graph (`ava_graph/`, #221) | IV | 133 graph tests; real Ibex sample graph 14,289 nodes | Ibex sample has no passing executions |
| Forge contract, AVA side (#222) | IV | 60 contract tests against Forge's own `triage.js` at 482501a | the Forge app itself is a separate repository (below) |
| Regression intelligence (#223, #225) | IV on synthetic data | `tests/test_intel.py`; weak/dirty pass caveats | no real regression: no passing Ibex baseline exists |
| Root cause and autonomous debugging (Day 7, #226) | IV on synthetic data | holdout 79/0/10/0; nine-step investigation | real Ibex patch never validated (needs WSL) |
| Patch generation and validation (Day 7) | IV on synthetic data | isolated worktrees, control comparison, refs unchanged | `PATCH_NOT_TESTED` for designs without a runner here |
| Campaign planning and scheduling (Day 8, #227, #229) | IV on synthetic data | 27 + 22 tests, benchmark on tinysoc-c | API has no run op by design |
| Reliability and security (Day 9, #230) | IV | 22 failure-injection tests; recovery demo | untrusted RTL still runs with host file and network access |
| Forge (Atlassian app `ava-triage-forge`) | P / B | contract tests pass against its pure logic | separate repository on the laptop; Codegeist submission due 22 Dec, 12:00 PT; decision X7: no new Forge features before then |
| Teamwork Graph | D | discussed as an optional Codegeist bonus | not implemented anywhere |
| Day 2 architecture deliverables | S | never existed (recorded in Day 3) | — |
| End-to-end workflow | **new in Day 10** | `ava_graph/workflow.py`, 16 stages | — |
| Engineering workspace | **new in Day 10** | `ava_graph/workspace.py` + `ava_graph/web/` | read-only; local only |

## What "Forge" means here, and what Day 10 did about it

Two different things carry the name. `ava_graph/forge.py` is the AVA side: the event format, the ingest body and the panel data (`debug_panel`, `campaign_panel`). The Atlassian Forge app (`ava-triage-forge`) is a separate repository on the laptop that I cannot reach from here, with a hackathon deadline on 22 December.

Day 10 builds the engineering workspace inside this repository, on the same panel functions, and leaves the Atlassian app untouched until after its submission (decision X7, recorded again as ADR-D10-02). The handoff for the Forge side is in the coordination folder.

## Unfinished work carried into Day 10

1. `run_rtl_bugs.sh` on real tools (laptop, WSL): the only path to a real RTL bug result.
2. A passing Ibex baseline: needed before any real regression claim.
3. Process isolation checked against Verilator and Spike (Day 9 backlog item 1).
4. Open issues #159, #160, #167, #171, #186, #190, #203, #207, #214; #224, #228 and #231 are fixed by merged PRs and left open for the maintainer to close.
