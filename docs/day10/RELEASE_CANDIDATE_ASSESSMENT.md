# Release candidate assessment

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Branch `feat/day10-release-candidate`, last code commit `5766333a` on top of `main` `0f6d226b`. Local only; nothing pushed, tagged or released.

The Atlassian Forge app (`ava-triage-forge`) was not changed by Day 10.

**Verdict.** The platform is ready to **demonstrate** on synthetic data and to inspect on the genuine Ibex sample. It is **not** ready for external users, for untrusted RTL, or for any claim about real RTL bugs, real regressions or hardware. A successful demonstration is not production readiness.

## Test suite (measured)

| | |
|---|---|
| Command | `bash scripts/release_check.sh` (= `python3 -m pytest tests/ AGENT_C AGENT_D AGENT_E --ignore=tests/test_agents.py --ignore=tests/test_llm_handler_narrow.py -q -p no:cacheprovider -rfEsx`) |
| Commit | `5766333a`, clean worktree (`git_dirty=no`) |
| Environment | 4-vCPU cloud container, Linux 6.18, Python 3.13.18, pytest 9.1.1 |
| Collected | 3,331 |
| Passed | 3,312 on my machine (a cloud container), with 2 files not run, 11 skipped and 8 xfailed; quote CI's count once CI has run |
| Failed | 0 |
| Skipped | 11 (listed in the raw output with reasons) |
| Expected failures | 8 (xfail, each naming its open issue: #159, #177) |
| Not run | `tests/test_agents.py` (pytest-asyncio not installed), `tests/test_llm_handler_narrow.py` (httpx not installed); CI runs the first |
| Duration | 8 min 12 s |
| Raw output | `raw/release_check/` (`pytest.txt`, `SUMMARY.txt`, `environment.txt`, `command.txt`, `not_run.txt`) |

Day 10 adds 25 tests (`tests/test_day10.py`). The older figure of 3,209 tests is not used.

**Hardware-dependent and never run here:** Verilator/Spike tandem runs, `run_rtl_bugs.sh`, Vivado, FPGA.

## What is what

| Category | Items |
|---|---|
| Functional | end-to-end workflow (synthetic); evidence provenance, validation and trust; verification graph and queries; reconcile/backup/restore; demo environment; workspace (read-only) |
| Experimental | patch generation (reverts only); AVA orchestrator path without a simulator; VOE kernel |
| Incomplete | Forge panels for Days 6–10; approvals tied to identity; project isolation; plans for changes no test reads |
| Simulated | every execution in the demo (Python reference simulator on a synthetic design); patch validation runs |
| Hardware-dependent | `run_rtl_bugs.sh`, live Ibex runs, real patch validation on Ibex, anything Vivado/FPGA |
| Needs manual intervention | campaign approval and patch approval (by design); accepting a verified revision; laptop runs |
| Not ready for external users | anything that executes RTL from outside the team (F1); multi-project services (F2); network exposure without TLS (F4) |

## Component statuses

See `FINAL_PLATFORM_STATUS_MATRIX.md`. READY_FOR_DEMONSTRATION means demo-ready only: it can be shown on the demo data, and it is not a claim of validation or production readiness. Summary of 22 components: 5 READY_FOR_DEMONSTRATION, 10 FUNCTIONAL_BUT_LIMITED, 3 EXPERIMENTAL, 2 BLOCKED, 2 NOT_IMPLEMENTED (the Atlassian app counts as blocked here).

## Blockers and their effect

| Blocker | Effect on readiness |
|---|---|
| No container isolation (F1) | no external release that accepts RTL |
| No real RTL bug result (#217 unrun) | no capability claim for bug detection on real designs |
| No passing Ibex baseline | regression and root-cause results exist only on synthetic data |
| Atlassian Forge app out of reach and frozen until 22 Dec | Forge shows Day 5 data only; the in-repo workspace covers the gap |
| pytest-asyncio and httpx not installed here | two test files not run in this environment |

## What needs your explicit approval

Pushing the branch and opening a PR; merging; any tag, GitHub release or package; installing pytest-asyncio or httpx here; changing CI; anything in the Forge repository; running anything on your laptop.
