# Day 8 execution report

Branch `feat/day8-campaigns` from `main` `84788269`. Local commit only: not pushed, no PR, nothing merged or deployed.

## Implemented
- `ava_graph/campaign/`: risk engine, campaign planner, optimization (7 strategies), scheduler with approval and a hash-chained audit log, adaptive policy, test effectiveness, the `tinysoc-c` fixture, the benchmark and the demos.
- `forge.campaign_panel` and four API ops (`assess_risk`, `plan_campaign`, `campaign_status`, `campaign_decision`); no op runs anything.
- CLI `python -m ava_graph campaign {risk,plan,approve,cancel,status,run}`; `run` refuses anything but the fixture runner.

## Tested
27 Day 8 tests and the full suite; see `DAY_8_TEST_REPORT.md`.

## Executed (all on the synthetic fixture)
| Demo | What happened | Output |
|---|---|---|
| 1. RTL change to risk | `shifter` and `alu_and` changed. Overall **high**: `shifter` 6 (F1 changed, F3 annotated failures, F4 earlier regression), `alu_and` 3 (F1), `core` 3 with confidence **insufficient** (F2 instantiates, F6 no test reads it) | `demo/risk_assessment.json` |
| 2. Planner under a budget | `transitive_dependents` plan with a budget of half the full estimate. Three mandatory tests (`t-decode`, `t-sll`, `t-and`) need 0.111 s against 0.056 s: all kept, `over_budget: true`, and the cut the engineer could choose shown (keep `t-decode`, leave `t-sll` and `t-and` unrun), marked not applied | `demo/campaign_manifest.json` |
| 3. Execution | `run` refused while PLANNED; approved by "Pavan (demo approval)", a demo value and not a real sign-off; then COMPLETED: 5 runs, `t-and` and `t-sll` failed and were each reproduced once by rule A2; audit chain create, approve, queue, start, adapt, adapt, complete verified | `demo/campaign_results.json`, `demo/campaign_audit_jsonl.txt` (the audit.jsonl, renamed because the repo ignores `*.jsonl`), `demo/sealed_record_sample.json` |

Benchmark: 30 holdout campaigns executed, all COMPLETED, audit chains verified; see `CAMPAIGN_BENCHMARK_REPORT.md`. Measured durations change slightly on every run, and so do campaign ids, which digest the plan.

## Not executed
- No Verilator, Spike, Vivado, FPGA or hardware run. No runner for them exists yet.
- No Windows run here; CI runs the suite on Windows after a push.
- No Forge-side panel (X7).

## Incomplete
- Risk weights are hand-set, not calibrated on real outcomes.
- On real Ibex data the planner would have mostly unmeasured costs, because Ibex runs don't record durations and source reads consistently yet.
- The benchmark is a development benchmark: same author, same scenario set, dependency exact by construction.
- Only the CLI can store a campaign; the API can plan but not store.
- The campaign audit chain lives next to the campaign, so someone with write access could rewrite it wholesale (same as Day 7 S6).

## Files
Created: `ava_graph/campaign/{__init__,adaptive,bench,benchmark,common,demos8,effectiveness,optimize,planner,risk,scheduler}.py`, `tests/test_day8.py`, `docs/day8/*` (12 reports, `demo/`, `results/`).
Modified: `ava_graph/forge.py` (panel), `ava_graph/api.py` (4 ops, campaign root and catalog), `ava_graph/__main__.py` (`campaign` command, `serve` options), `ava_graph/intel/validation.py` (skip the Day 8 harness files in the Day 7 guard), `tests/test_cli_encoding_invariant.py` (two new scripts listed as not driven).
Nothing deleted.

## Reproduce
Linux or WSL, from the repo root:
```
python -m pytest tests/test_day8.py -q
python -m ava_graph.campaign.demos8 --out docs/day8/demo/demos.json
python -m ava_graph.campaign.benchmark --out docs/day8/results/benchmark_dev.json --seeds 7
python -m ava_graph.campaign.benchmark --out docs/day8/results/benchmark_holdout.json --seeds 201 202 203
```
Here these took about 50 s, 10 s, 35 s and 100 s. On the laptop expect similar or faster; each uses one core for fixture runs plus 2 worker threads for the executed campaigns.

Windows (PowerShell, in the repo folder; needs Python 3.10+ and git on PATH, because the fixture makes a small git repository in a temp folder):
```
python -m pytest tests\test_day8.py -q
python -m ava_graph.campaign.demos8 --out docs\day8\demo\demos.json
python -m ava_graph.campaign.benchmark --out docs\day8\results\benchmark_holdout.json --seeds 201 202 203
```
I have not run these on Windows myself.

Plan and approve with the CLI on any graph:
```
python -m ava_graph campaign risk --graph graph.json --files rtl/shifter.sv
python -m ava_graph campaign plan --graph graph.json --files rtl/shifter.sv --catalog docs/day8/demo/test_catalog.json --budget 60 --out campaigns
python -m ava_graph campaign approve --dir campaigns/CP-<id> --engineer "<your name>"
python -m ava_graph campaign status --dir campaigns/CP-<id>
```
`campaign run` works only with `--runner fixture --repo <tinysoc-c repo>`; for anything else it refuses with exit 2.
