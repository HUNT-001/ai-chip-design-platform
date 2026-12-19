# Testing guide

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

## Suites

| Suite | Files | Needs | Command |
|---|---|---|---|
| Supported pure-Python suite | `tests/`, `AGENT_C`, `AGENT_D`, `AGENT_E` | pytest | `bash scripts/release_check.sh` |
| Platform (graph, intelligence, campaigns, reliability, workflow, workspace) | `tests/test_graph_*.py`, `test_intel.py`, `test_day7.py` … `test_day10.py` | pytest | `make test-platform` |
| Async agent tests | `tests/test_agents.py` | pytest-asyncio | `make test` |
| LLM handler | `tests/test_llm_handler_narrow.py` | httpx | `python3 -m pytest tests/test_llm_handler_narrow.py` |
| Orchestrator smoke | CI job | requirements.txt | `make smoke` |
| Hardware-dependent | `validation/ibex/run_rtl_bugs.sh`, tandem runs | Verilator, Spike, Ibex | on the laptop (WSL) only |

`run_tests.sh` refuses to run unless pytest-asyncio and httpx are installed; `scripts/release_check.sh` runs the rest and lists what it skipped in `not_run.txt`.

## What the Day 10 tests cover (`tests/test_day10.py`)

| Kind | Tests |
|---|---|
| End-to-end | every stage completes on a controlled regression; regression, root cause and validated patch are the expected ones |
| Approval checkpoints | the campaign waits for a named engineer; no records before approval; empty names refused |
| Evidence validation and trust | a tampered record is rejected and kept out of the graph |
| Reliability | missing runner, analysis error and unreadable graph each fail or block with the right class and never fake later stages; reset reruns |
| Campaign planning | separate campaigns per workflow; over-budget flagged, nothing mandatory dropped |
| Data separation | ground-truth labels are never read |
| API contract | workspace auth, authentication before anything else, request ids, refusal of write ops, project id validation |
| CLI | `workflow` (projects, change, start, run, approve, show, refusals), `workspace` (refuses a non-local host without `--allow-remote`), `demo` (setup, clean, refusal) |
| Security | CSP and framing headers, no HTML writes in the UI, token stored as a hash, `clean` refuses non-workspace directories |

Unit, integration, graph integrity, root-cause, patch validation and performance smoke tests for the earlier layers are in `test_graph_*`, `test_intel.py`, `test_day7.py`, `test_day8.py`, `test_day9.py` and `test_evidence_*`.

## Rules

- Do not weaken an assertion or skip a test to get a green run.
- Every new `__main__` script must be driven by `tests/test_cli_encoding_invariant.py` or listed in its `EXCLUDED` with a reason; every text read or write passes `encoding=` (`tests/test_text_io_encoding.py`). Both scan `git ls-files`, so stage new files before running them.
- Results on synthetic fixtures must say so.
