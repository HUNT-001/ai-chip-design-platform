# Day 15 readiness audit: Day 14 and Day 8

Audited on 23 Dec 2026 at `main` a7800cf (PR #242 merged; Days 1 to 14 on main). Source, tests and Day 14 raw records were read; reports were used only to find them.

## Decision: PARTIALLY READY

Day 14 executes campaigns over real tools and Day 8 selects and budgets tests, and both are reusable as they are. What Day 15 needs on top of them does not exist yet: nothing reads two revisions of RTL, nothing says what a test verifies beyond a stage's `objectives` list, and nothing reuses a result. Those gaps are what Day 15 builds; no blocker had to be fixed in Day 8 or Day 14 first. No second selection engine was written: the Day 15 selector calls Day 8's `campaign.optimize.select` for the budget fit.

## Implementation status matrix (before Day 15)

| Capability | Designed | Implemented | Tested | Real data validated | Integrated |
|---|---|---|---|---|---|
| Verification campaigns | yes | `ava_graph/vcampaign/` (spec, planner, stages, orchestrate, assess) | `tests/test_day14_vcampaign.py` (23) | CP-799bdf994acb OBJECTIVES_MET, CP-9f190a617d12 VIOLATED (docs/day14/raw) | Day 8 scheduler, VOE intake, graph, API |
| Change impact analysis | yes | `intel/impact.py` (R1-R4, graph-based: needs ingested records) | `test_intel*.py`, `test_day8.py` | sample graphs only | API `change_impact` |
| Module dependency graph | yes | `MODULE_DEPENDS_ON_MODULE` from ingest | schema tests | Ibex sample graph | graph |
| Test selection | yes | `intel/recommend.py`, `campaign/planner.py`, `campaign/optimize.py` (7 strategies, budget, mandatory kept) | `test_day8.py` (28) | synthetic benchmark (`campaign/benchmark.py`) | API `plan_campaign`, Forge panel |
| Risk scoring | yes | `campaign/risk.py` (F1-F9, fixed weights) | `test_day8.py` risk tests | sample graph | API `assess_risk` |
| Coverage intelligence | partial | reads `EXECUTION_REPORTS_COVERAGE` if a run reported it | yes | no instrumented coverage in any real run | risk F9 |
| Incremental verification | no | none | - | - | - |
| Execution optimization | yes | parallel estimate, resource pool, scheduler workers | `test_day8.py` | Day 14 3-worker run 1.54x | scheduler |
| Result-based replanning | partial | `campaign/adaptive.py` A1-A4 (Day 8 tests only); Day 14 runs with `adaptive=False` | `test_adaptive_rules_only_add_and_are_explained` | no | scheduler, not vcampaign |
| VOE validation | yes | `vcampaign/assess.voe_intake` (ava_evidence.trust) | Day 14 tests | Day 14 records | analysis.json |
| Forge integration | partial | `forge.campaign_panel`, `vcampaign/forgeview`; API has no run op | Day 8/14 API tests | - | API |

## What each day actually delivers

- **Day 8** (commit 11a44d2): `risk.assess` (factors F1-F9, missing data never lowers a score), `planner.plan` (nine steps, mandatory tests kept, measured costs only, budget cut shown but not applied), `optimize.select`, `scheduler` (approval by a named engineer, DAG, resources, retries only for no-verdict runs, hash-chained audit log), `adaptive` (add-only rules). All of it reads a `GraphStore` of ingested executions; it has no notion of a revision diff or of what a test verifies. Reused in Day 15: `optimize.select` (budget fit), the scheduler and audit log through Day 14, the risk principles, and `campaign.risk.assess` as factor D8 when a graph is given. The Day 8 planner itself is the baseline in the evaluation.
- **Day 14** (commits a914ac2 .. b8760fa, plus Day 13 fixes e2b7cb5, 3c4b07b): campaign spec, plan, stage runner (sealed `ava-evidence/1.0` records, tool probes, allow-listed environment, resource limits), normalisation, cross-tool conflicts, VOE intake, campaign assessment, graph ingest, API status. Executable here with tools present; the stage kinds are verilator_build/run, icarus_build/run, cocotb_build/test and formal (yosys-smtbmc). Reused in Day 15 unchanged: a Day 15 plan becomes one Day 14 spec per round.
- **Day 6** root-cause and regression detection (`intel/history.regression_events`, `intel/investigate.py`) and **Day 7** patch validation were read; Day 15 does not call them (no patch workflow in a planning run). Regression events feed the Day 8 risk (F4), which Day 15 reuses as D8.

## Blocker found during Day 15 and fixed

Day 8 could not use Day 14's records: Day 14 cites repository sources with `base: repo`, and `ingest.git.link_sources` only linked `_src/` copies, so Day 8's rule R1 never saw which files a Day 14 run read and its planner selected nothing for a real fault (first evaluation run). Fixed in `ava_graph/ingest/git.py` with a red test first (`test_repo_based_source_artifacts_link_to_their_git_files`). This is the one change made to Day 8/Day 14 code paths.

## Unresolved limitations carried in

- Spike is not installed here; the Ibex RVFI round (Day 13 items 7-9) and the #217 RTL-bug round need the laptop and are not claimed.
- `test_ibex_rvfi_tracer` real-sim fails locally without Ibex (Day 13 note).
- Day 14 cross-simulator runs share a testbench, so they correlate but are not independent (Day 14 backlog item 4). Day 15's selector uses this: a critical objective takes one test per independence group.
- No real run in the repository reports instrumented coverage, so every Day 15 link is module-targeted unless a record reports coverage.
