# Day 8 test report

Environment: Linux cloud container, Python 3.13, pytest 9.1. Not the laptop, and not Windows (CI covers Windows after a push).

## Executed tests
| Suite | Result | Time |
|---|---|---|
| `tests/test_day8.py` (new, 27 tests) | 27 passed | about 50 s |
| `tests/test_day7.py`, `test_intel.py`, `test_handoff_injection.py`, `test_cli_encoding_invariant.py` | 234 passed | 20 s |
| `tests/test_cli_encoding_invariant.py`, `test_text_io_encoding.py` | 171 passed | 11 s |
| Full suite (`tests/ AGENT_C AGENT_D AGENT_E`, minus the two files that need httpx/pytest-asyncio) | **3264 passed**, 11 skipped, 8 xfailed, 0 failed | 6 min 30 s |

The first full-suite run today had 1 failure: the Day 7 guard `test_engine_does_not_import_the_fixture_or_the_scorer` flagged the new Day 8 fixture, benchmark and demo files for importing the holdout generator. They are harness files, not engines, so `intel/validation.engine_imports` now skips exactly those three (`CAMPAIGN_HARNESS`) and still checks the campaign engines. Day 8's own guard (`campaign.benchmark.engine_imports`) separately checks that no engine imports the fixture or the benchmark.

## What the Day 8 tests check
| Area | Tests |
|---|---|
| Risk | every point has a factor, kind and evidence; missing coverage or tests never lower risk; dependents add no points; configuration-only changes are assessed |
| Planner | every manifest field present and `executed: false`; unmeasured tests get no duration; mandatory tests kept over budget; the suggested cut keeps prerequisites and the cost includes them (red before the fix); new regressions reproduce the failing test; intermittent tests get 5 runs |
| Optimization | every strategy returns a permutation; optional tests dropped with a reason, mandatory kept |
| Scheduler | runs only after a named approval; tampered plan or log refused; failed prerequisite blocks dependents; errors retried, fails not; unrecoverable error fails the campaign; cancel stops launching; resources limit parallelism; external runners need explicit approval |
| Adaptive | rules only add runs or tests (or block after a failed prerequisite) and every decision is explained and audited |
| API, Forge, CLI | reader cannot approve, approval returns `executed: false`, no run op; panel shows why, exclusions and unmet requirements; CLI risk, plan, refused run, approve, run, status |
| Effectiveness, benchmark | gaps named and no coverage invented; engines do not import the labels; dev-seed behaviour (intermittent caught by combined only, configuration-only, blocking) |

## Generated but not executed
None. Every test above ran. Nothing ran on Verilator, Spike, Vivado or hardware, because none is available here.

## Known environment notes
`tests/test_agents.py` and `tests/test_llm_handler_narrow.py` are excluded as before (they need httpx and pytest-asyncio, which I did not install).
