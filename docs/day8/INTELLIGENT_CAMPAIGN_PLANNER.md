# Intelligent campaign planner

Code: `ava_graph/campaign/planner.py`. Schema: `ava-campaign-plan/1.0`. Entry point: `plan(g, objective, catalog, constraints, source_revision=None, strategy="combined")`.

A plan is a manifest in state `PLANNED`. It is not a run. Only `scheduler.run` executes, after a named engineer approves.

## Objectives
| Kind | Input | What it targets |
|---|---|---|
| `changed_module` | `files` | modules defined in the files, and their readers |
| `transitive_dependents` | `files` | the above plus every module that instantiates them, transitively |
| `new_regression` | `test` | reproduce the failing test (3 repeats), then its modules' readers |
| `patch_validation` | `files` | patched modules plus sign-off tests (all mandatory) |
| `broad_regression` | none | every catalogued test |
| `historical_failure_pattern` | `module` or `signature` | tests that failed on that module or signature before |

Any objective may carry `config_changes`; tests whose configuration changed become mandatory.

## The nine recorded steps (in `steps`)
1. Modules: files to modules, through the risk engine.
2. Candidate tests: from the Day 6 recommender plus readers of the target modules.
3. History: runs, failures and intermittency per candidate.
4. Dependencies: catalogue prerequisites (added to the plan if missing).
5. Coverage and risk: the risk assessment id and per-test coverage, `null` where none was reported.
6. Cost: median measured duration per test, or `unmeasured`.
7. Prioritise: the chosen strategy's ranking.
8. Order: stages from a topological sort of prerequisites.
9. Manifest and budget: selection, exclusions with reasons, budget trade-offs.

## Manifest fields (brief Part 3)
`campaign_id`, `objective`, `source_revision`, `target_modules`, `selected_tests` (priority, stage, reasons, repeats, prerequisites, resources, runner, config, seed, cost, `estimated_s`, diagnostic value, risk, coverage, history), `excluded_tests` with a reason each, `priority`, `dependencies`, `estimated_duration`, `expected_diagnostic_value`, `resource_requirements`, `execution_constraints` (approval required, retry policy, timeout), `evidence_requirements`, `budget`, `steps`, `executed: false`.

## Durations: estimate versus measurement
- `estimated_s` is the median of the test's recorded run durations times its repeats. A test never measured has `estimated_s: null` and is listed in `estimated_duration.unmeasured_tests`; the campaign estimate is then marked `lower_bound: true`. No runtime is invented.
- `estimated_duration.parallel_s` is a list-scheduling estimate on the catalogue's resource pool.
- `measured_duration_s` is `null` in a plan. It is filled only from the scheduler's results after a real run.

## Mandatory tests
Configuration changes, sign-off tests for patch validation and broad regression, and the recommender's mandatory tier are mandatory. Cost never removes them. When mandatory tests alone exceed the budget, the plan says `over_budget: true`, keeps the full plan, and shows what a cut to budget would leave unrun (`if_cut_to_budget`, marked "not applied").
