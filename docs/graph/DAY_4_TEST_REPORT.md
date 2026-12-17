# Day 4 test report

Everything in the "Executed" tables ran in the cloud container described in
DAY_4_EXECUTION_REPORT.md, on 2026-12-16, on the local branch with all Day 4
files in place. Nothing here ran on your laptop or on CI yet.

## Executed: new graph tests

`python -m pytest -q -p no:cacheprovider --import-mode=importlib tests/test_graph_*.py`
(the import mode CI uses):

| File | Passed | Skipped | What it covers |
|---|---:|---:|---|
| `test_graph_schema_store.py` | 18 | 0 | schema rules, ids, direction, strength limits, provenance, idempotent upserts, snapshot and journal, tampered snapshots |
| `test_graph_ingest.py` | 16 | 0 | records to executions and failures, Forge signatures, quarantine of tampered records and changed artifacts, conflicts, citations, git, RTL, source links, pipeline idempotency on this repository |
| `test_graph_queries.py` | 21 | 0 | trace, regression with and without a baseline, correlation, impact, evidence trace, budget, authority, the root-cause report's 12 parts, verdict branches, determinism |
| `test_graph_forge_contract.py` | 37 | 1 | the adapter against Forge's golden output on 26 reports, run ids, labels, size limit, Forge context, Forge event. The skipped test runs Forge's JavaScript live |
| `test_graph_bench.py` | 8 | 0 | graph and SQL give identical answers for every parameter on a synthetic graph, determinism, synthetic labelling, a small benchmark run |
| `test_graph_api.py` | 23 | 0 | tokens, roles, validation, errors, pagination, limits, rate, audit log, WSGI, ingest confinement, conflict, quarantine, journal |
| `test_graph_audit.py` | 7 | 0 | clean graph, cycles, tampering, control characters, trust mismatch, stale records, hubs |
| `test_graph_cli.py` | 3 | 0 | `schema`, `query` (inline and `@file` arguments), `audit`, `serve` refusing 0.0.0.0 |
| **Total** | **133** | **1** | 11.7 s |

The skipped test, run with Node 22 and the Forge checkout at 26ff117:

```
AVA_FORGE_DIR=<forge checkout> python -m pytest --import-mode=importlib tests/test_graph_forge_contract.py -k live
1 passed
```

## Executed: the whole repository

To check that nothing else changed. `tests/` with the default import mode,
plus CI's four extra files with `--import-mode=importlib`:

| Run | Passed | Skipped | xfailed | Failed | Errors |
|---|---:|---:|---:|---:|---:|
| `tests/` | 3,349 | 5 | 8 | 1 | 1 |
| `AGENT_C`, `AGENT_D`, `AGENT_E` test files | 252 | 6 | 0 | 0 | 0 |
| **Total** | **3,601** | **11** | **8** | **1** | **1** |

The one failure and one error are the same two as on every run in this
container since Day 1, and are not caused by Day 4:

- `tests/test_agents.py::TestAVAOrchestrator::test_ava_generate_suite_smoke`
  needs `pytest-asyncio`, which is not installed here (CI installs it)
- `tests/test_llm_handler_narrow.py` cannot be collected without `httpx`

I did not install either, because that needs your go-ahead.

## Executed: checks that are not unit tests

| Check | Result |
|---|---|
| Build the real sample graph from the CLI | identical to the saved graph, byte for byte after sorting |
| Build again from the saved campaign archive, unpacked elsewhere | identical; 480 ingested, 0 quarantined |
| `update` on the same records | 480 unchanged, counts unchanged |
| Audit of the real sample | 0 errors, 3 warnings, 480 records checked, 0 stale |
| Sample query outputs regenerated | identical to the files in `docs/graph/sample/` |
| Root-cause report on real history | finds da660a4f (#196) for `muldiv:x0_nonzero_not_first`; does not call it established because the baseline is INCOMPLETE |
| Benchmark | graph and SQL answers identical for all 240 parameter sets |
| `serve` on 127.0.0.1 with curl | `stats` answered with a token, 401 without; two audit lines, no token in either |
| Forge checkout after use | unchanged (`git status` clean at 26ff117) |

## Generated but not executed

- The Windows commands in REPRODUCING.md were written for your laptop and
  have not been run on Windows. The code avoids platform-specific paths and
  writes LF line endings, and CI's Windows job will run the tests once the
  branch is pushed.
- `ava_graph.sample.ibex_campaign` was run here; its `--keep-worktrees` option
  was not.

## Not tested

- Laptop performance (see GRAPH_VS_SQL_BENCHMARK.md, "Limits").
- Records from a real RTL bug: none exist yet (`run_rtl_bugs.sh` has not run
  on a simulator).
- Two processes writing one snapshot (documented as unsupported).
