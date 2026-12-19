# Day 9 execution report

Branch `feat/day9-reliability` from `main` `b7568d7f`, 12 commits (the last one adds these reports), local only: not pushed, no PR, nothing merged or deployed. PR #229 (cancel marker) merged on Dec 19 after this branch was cut; Day 9 does not touch `cancel()` and merges cleanly on top of it (`main` `54ad7951`; Day 8 and Day 9 tests pass on the merge).

## Commits
| Commit | What |
|---|---|
| `d2cc8029` | 5 failing reliability tests (red on main) |
| `a526570e` | torn journal tail; half-finished ingest completed on retry; fsync |
| `e52d709a` | run lock, audit lock, failure classes, digest check, atomic records, `recover()`, resume, dead letters |
| `eedae484` | 3 failing security tests (red on main) |
| `058e9b31` | `run_and_record(isolation=...)`; fixture runner uses it |
| `fd204761` | JSON depth limit, failed-sign-in limit, request ids, error classes, `health` op |
| `27fcab36` | `ops`: reconcile, backup, verify, restore; CLI `ops`; degraded campaign status |
| `9c8ac678` | failure-injection tests (3 red: signal exit, campaign seeds) |
| `7cbdf71c` | signal exit is no verdict; integer seeds |
| `877fb79e` | profiled fix: facts memoised per query |
| `061061ed` | `bench/perf9.py`, `campaign/demos9.py` |

## Tests
| Suite | Result |
|---|---|
| `tests/test_day9.py` (new, 22 tests) | 22 passed |
| Red runs on main | 5 reliability + 3 security + 2 data-consistency tests failed for the expected reasons (`raw/red_*.txt`) |
| Full suite (`tests/ AGENT_C AGENT_D AGENT_E`, minus the two files needing httpx/pytest-asyncio) | **3286 passed**, 11 skipped, 8 xfailed, 0 failed (7 min 19 s); main had 3264 |

`bash run_tests.sh` refuses to run here (no pytest-asyncio, which I did not install); I ran the same pytest call directly. First full run today: 1 failure, the script-listing check, because the two new scripts were not yet tracked by git; fixed by adding them, plus four missing `encoding=` arguments the text-I/O guard then caught.

## Demonstrations (all on the synthetic fixture, real fixture processes)
1. **Component failure and recovery** (`demo/demos.json`): a worker killed after 2 of 3 runs left the campaign STARTED; `health` said `degraded` (stuck campaign, artifact store offline) while queries kept answering; `recover` kept both records and moved the campaign to BLOCKED; after re-approval the run reused the 2 verified records, ran the third and COMPLETED; audit chain `create, approve, queue, start, interrupt, approve, queue, start, complete` verified; reconcile found 3 records missing from the graph and ingested them.
2. **Performance benchmark** (`raw/perf9.json`, `raw/perf9_after_memo.json`): see `PERFORMANCE_BENCHMARK_REPORT.md`. Headline: at 8000 synthetic executions, planning 5.28 s → 1.81 s and risk 2.46 s → 1.08 s after the one profiled fix.
3. **Security rejections** (`demo/demos.json`): reader approving a campaign → `forbidden`; `../../etc` as a campaign id → `bad_request`; 25 token guesses → `unauthorized` then `rate_limited`; a 100k-deep JSON body → 400; a host secret in the environment → the isolated run saw `absent`; a record edited after sealing → `FAILED` with `evidence_validation_failure`.

## Findings that were real bugs (fixed, each with a test that failed first)
Torn journal stops the service; half-finished ingest reported unchanged; unexpected error leaves a campaign STARTED; edited record counted as a verdict; interrupted campaign stuck; host secrets passed to runs; nested JSON crashes the app; unlimited token guessing; signal-killed run counted as a fail; Day 8 campaign records could not be ingested.

## Not executed
No Verilator, Spike, Vivado, FPGA or hardware run. No container or VM isolation (none available here). No Windows run (CI runs Windows after a push). No Forge-side change (X7).

## Unresolved risks
R1 untrusted RTL still runs with host file and network access; R2 no project isolation inside a service; R3 no default timeout; R4 no hash-pinned dependencies; R5 digests and chains unsigned; R6 single-threaded local server; R7 memory exhaustion can read as a fail. Details: `SECURITY_AUDIT_REPORT.md`, `TECHNICAL_DEBT_REGISTER.md`.

## Needs your laptop
- WSL with Verilator and Spike: run the Ibex bug runner through `isolation` and settle the env allow-list (Day 10 item 1).
- A container runtime (Docker or Podman in WSL) for the worker boundary (Day 10 item 2).

## Reproduce
From the repo root (Linux or WSL; PowerShell works the same with `\` paths):
```
python -m pytest tests/test_day9.py -q                                   # about 20 s
python -m ava_graph.campaign.demos9 --out docs/day9/demo/demos.json      # about 25 s
python -m ava_graph.bench.perf9 --out perf9.json --sizes 500 2000 8000 --reps 21 --records 200 --tasks 100 500 --audit 100 1000 3000   # about 10 min
python -m ava_graph ops reconcile --graph graph.json --campaign-root campaigns [--ingest]
python -m ava_graph ops backup --graph graph.json --campaign-root campaigns --repo . --out backup-pkg
python -m ava_graph ops verify-backup --package backup-pkg
python -m ava_graph ops restore --package backup-pkg --out restored --engineer "<name>"
python -m ava_graph ops recover --dir campaigns/CP-<id> --engineer "<name>"
```

## Files
Created: `ava_graph/reliability.py`, `ava_graph/ops.py`, `ava_graph/bench/perf9.py`, `ava_graph/campaign/demos9.py`, `tests/test_day9.py`, `docs/day9/` (13 reports, `demo/`, `raw/`).
Modified: `ava_graph/store.py`, `ava_graph/ingest/records.py`, `ava_graph/campaign/scheduler.py`, `ava_graph/campaign/planner.py`, `ava_graph/campaign/risk.py`, `ava_graph/campaign/bench.py`, `ava_graph/intel/history.py`, `ava_graph/api.py`, `ava_graph/__main__.py`, `ava_evidence/manifest.py`, `tests/test_cli_encoding_invariant.py`. Nothing deleted.
