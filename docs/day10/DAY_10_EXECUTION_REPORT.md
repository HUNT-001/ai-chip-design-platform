# Day 10 execution report

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Branch `feat/day10-release-candidate` from `main` `0f6d226b`, four commits as HUNT-001 (table at the end).

The Atlassian Forge app (`ava-triage-forge`) was not changed by Day 10.

## What was implemented

| Item | Files | Size |
|---|---|---|
| End-to-end workflow: 16 stages, persisted state, dependencies, failure classes, approvals, reset, accept, per-workflow reports and campaign ids, failure injection | `ava_graph/workflow.py` | ~850 lines |
| Engineering workspace: read-only HTTP server, token auth before anything else, CSP, reader-op forwarding, graph stats cache | `ava_graph/workspace.py` | ~220 lines |
| Workspace page: seven panels (project, verification, evidence and trust, failure intelligence, investigation, campaign planning, audit and operations), workflow picker, loading/empty/error/not-recorded states, synthetic banner, textContent-only rendering | `ava_graph/web/index.html`, `app.js`, `app.css` | ~360 lines |
| Demo environment: setup (two synthetic projects, optional Ibex graph, hashed token), tour (scenarios A–D, four failure injections, Ibex), clean | `ava_graph/demo10.py`, `scripts/demo10.sh` | ~200 lines |
| Release check script with raw output and a not-run list | `scripts/release_check.sh` | |
| Workspace render check (runs the page script against the live API) | `scripts/workspace_render_check.js` | |
| Workflow and workspace measurements | `ava_graph/bench/perf10.py` | |
| CLI: `workflow`, `workspace`, `demo` | `ava_graph/__main__.py` | +106 |
| Makefile: `demo`, `workspace`, `demo-clean`, `release-check`, `test-platform` | `Makefile` | |
| Tests | `tests/test_day10.py` | 25 tests (3 drive the `workflow`, `workspace` and `demo` subcommands through the CLI) |

Changed existing code: the engine import guard lists the workflow as orchestration (`intel/validation.py`); the CLI guard lists `perf10.py` (`tests/test_cli_encoding_invariant.py`). No working module was rewritten.

## What was integrated

Risk (`campaign/risk`), planner, scheduler (with approval and adaptive rules), `ava_evidence` validation and trust, graph ingest, `intel.history` regression events, `intel.debug` investigation, `intel.recommend`, `intel.patch`, `intel.patch_validation`, and `forge.campaign_panel` — all called unchanged from the workflow, and all shown in the workspace.

## Results

| | |
|---|---|
| Full supported suite at `5766333a` | on my machine (a cloud container): 3,312 passed, 0 failed, 11 skipped, 8 xfailed of 3,331 collected, 2 files not run (pytest-asyncio, httpx), 8 min 12 s (`raw/release_check/`); CI's count is the one to quote once it runs |
| Day 10 tests | 25 passed |
| Acceptance demos | 1 fresh setup ✓; 2 workspace ✓ (render check, no browser screenshot); 3 investigation and isolated patch ✓; 4 planning from an RTL change ✓; 5 test summary and readiness ✓ |
| Determinism | three fresh setups identical in statuses and counts |
| Performance | whole workflow 3.95 s on the small project; workspace view 38 ms (small) / 4.8 ms (Ibex); one fix after measuring (health 567 → 9.7 ms) |

## Bugs found and fixed during Day 10

| Bug | Fix |
|---|---|
| Two workflows on the same change collided on one campaign id | the workflow id and objective are part of the plan objective |
| Reports from one workflow were overwritten by the next | reports under `reports/<workflow id>/` |
| A re-run of patch proposal failed because the patch id already existed | the existing proposal is reused and marked `reused` |
| The workspace loaded every graph from disk on each `health` and `view` call | stats come from the per-project cache |
| Unauthenticated `/api/graph` calls learned whether an op or project existed | authenticate first; all refusals carry a request id |

## What did not get done, and why

| Item | Why | Effect |
|---|---|---|
| Atlassian Forge app changes | separate repository I cannot reach; decision X7 until the 22 Dec submission | Forge-side panels wait; handoff H5 written |
| Real simulator, RTL bug or hardware results | no Verilator, Spike, Vivado or board here | everything shown is synthetic or the existing Ibex sample |
| CI changes (pip-audit, type checks) | no change without your approval; pip-audit needs network installs in CI | recommended in the roadmap |
| A browser screenshot of the workspace | no browser in this container | the render check runs the real page script instead |
| High and optional planning tiers | no scenario on this fixture produced them | stated as not demonstrated |

## Branch and commits

| Commit | Content |
|---|---|
| `2956429b` | workflow, workspace, demo, scripts, perf10, tests, Makefile, guard entries |
| `a8734395` | docs: `docs/day10/` (20 reports, demo outputs, raw data) and root guides (README Part III, DEVELOPMENT_SETUP, ARCHITECTURE, API_DOCUMENTATION, TESTING_GUIDE, SECURITY, TROUBLESHOOTING, KNOWN_LIMITATIONS, CHANGELOG) |
| `5766333a` | CLI tests for the `workflow`, `workspace` and `demo` subcommands |
| last commit | docs: CONTRIBUTING.md back to `main` (its new section lived in the setup guide already), test counts and the release check at `5766333a` |

## Needs your laptop

Round 3 (Ibex RVFI) for a passing baseline; the pre-registered `run_rtl_bugs.sh` round; the isolation check with Verilator and Spike; installing pytest-asyncio and httpx if you want the two remaining test files run.

## Needs your explicit approval

Push and draft PR; merge; any tag, release or package; CI changes; anything in the Forge repository.
