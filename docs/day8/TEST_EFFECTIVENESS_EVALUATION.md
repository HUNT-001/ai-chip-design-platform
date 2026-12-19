# Test effectiveness evaluation

Code: `ava_graph/campaign/effectiveness.py`, `evaluate(g, mutation_rows=None)`. Output: `effectiveness` in `results/benchmark_holdout.json` (history graph of seed 201, with that seed's ten benchmark scenarios as mutation rows).

All data is from the synthetic `tinysoc-c` fixture. Nothing here describes a real design.

## What is measured, per test
Recorded runs, passes, failures; failures that were source-change regressions (Day 6 `regression_events`); failures with another cause; intermittency; modules its latest run read; the functional coverage its latest run reported; measured cost (median, min, max); and mutation kills (benchmark scenarios in which it failed on the changed tree).

## Seed 201 result
| Test | Runs | Fails | Regressions caught | Intermittent | Functional bins | Kills (of 10) | Median cost |
|---|---|---|---|---|---|---|---|
| t-add | 8 | 0 | 0 | no | 6/8 | 2 | 0.029 s |
| t-addi | 8 | 0 | 0 | no | 6/8 | 1 | 0.029 s |
| t-agu | 8 | 0 | 0 | no | 4/8 | 1 | 0.022 s |
| t-and | 8 | 0 | 0 | no | 6/8 | 2 | 0.035 s |
| t-csr | 8 | 0 | 0 | no | 6/8 | 1 | 0.025 s |
| t-decode | 8 | 0 | 0 | no | 4/8 | 1 | 0.023 s |
| t-lw | 8 | 1 | 1 | no | **none reported** | 2 | 0.041 s |
| t-mul | 11 | 1 | 0 | **yes** | 5/8 | 2 | 0.125 s |
| t-sll | 8 | 1 | 1 | no | 6/8 | 2 | 0.054 s |
| t-sub | 8 | 0 | 0 | no | 6/8 | 2 | 0.035 s |
| t-sw | 8 | 1 | 1 | no | **none reported** | 2 | 0.041 s |

Costs are wall-clock times of fixture processes and will differ slightly on every run.

## Gaps it names (never filled with a number)
- `core` has no test that reads it (`module_without_test`).
- `t-lw` and `t-sw` report no coverage (`no_coverage_report`). Their coverage is `null`, not 0% and not 100%.
- Two scenarios changed something no test detected: the README change (expected: not a design change) and the `core.sv` change (a real gap: nothing exercises `core`).
- Not in the graph at all: code (line, branch, toggle) coverage, assertion counts and hits, formal results.

## Holdout and equal budgets (brief Part 7)
- The engines never see the labels: labels come from running every test on the changed tree, and those runs are never ingested into the graph the engines read; `benchmark.engine_imports()` checks that no engine file imports the fixture or the benchmark (empty list in both result files). The Day 7 guard (`intel/validation.engine_imports`) also checks that campaign engines import neither the holdout generator nor the scenarios.
- Development seed 7 was used while writing the code. Seeds 201–203 were first run after the engines were written. I then fixed the planner's suggested budget cut (found in the demo, not the benchmark; it does not change which tests are selected) and re-ran all seeds; the reported numbers are from that second run.
- At 25% and 50% budgets every strategy gets the same budget in seconds of measured cost.
- Honest limit: the three holdout seeds change the mutant expressions and history order, but the scenario set and fixture are the same ones I wrote the engines against. This is a development holdout, not an independent one.
