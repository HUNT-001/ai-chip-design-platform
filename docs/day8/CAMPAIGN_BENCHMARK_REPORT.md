# Campaign benchmark report

**This is a synthetic development benchmark.** The design (`tinysoc-c`), the simulator (a Python stand-in), the faults and the cost scale (tens of milliseconds) are all mine. No number here says anything about a real design, a real simulator or real engineering time. No Verilator, Spike, Vivado or hardware was used.

Code: `ava_graph/campaign/benchmark.py`. Raw results: `results/benchmark_holdout.json` (seeds 201, 202, 203) and `results/benchmark_dev.json` (seed 7, used while writing the code).

## Setup
- Fixture: 11 tests on 10 RTL blocks plus a `core` that instantiates them. Two tests (`t-lw`, `t-sw`) report no coverage. `t-mul` has a modelled intermittent fault (operand range depends on a hash of the execution id, which no record declares as an input).
- History per seed: two full baselines and three episodes (a shifter regression, four `t-mul` runs, an LSU regression), each restored. All runs are real fixture processes with sealed `ava-evidence/1.0` records, ingested into the graph.
- Ten scenarios: small change, multi-module, previous regression, known root cause, new fault, intermittent, configuration only, low risk (README), high impact (`decode`), incomplete coverage (`core`).
- Hidden labels: every test is run on the changed tree; those runs are never ingested into the graph the engines read. `engine_imports_fixture` is `[]` in both result files.
- Seven strategies are compared on their own selections and again at equal budgets (25% and 50% of run-all's measured cost). Random is the mean of 200 seeded shuffles.
- The combined plan of every scenario is then approved (as "benchmark-harness (fixture execution)") and executed through the scheduler with 2 workers.

## Results, holdout seeds 201–203 (24 scenario runs with a detectable fault, 30 in all)
| Strategy | Detection | Recall | Precision | Tests selected | Cost (s) | Time to first failure (s) | Redundancy | Coverage retained | Recall @25% | Recall @50% |
|---|---|---|---|---|---|---|---|---|---|---|
| run_all | 0.88 | 0.88 | 0.19 | 11.0 | 0.473 | 0.189 | 0.18 | 0.89 | 0.29 | 0.48 |
| random | 0.40 | 0.26 | 0.20 | 2.4 | 0.108 | 0.068 | 0.04 | 0.39 | 0.27 | 0.46 |
| dependency | 0.75 | 0.75 | 0.86 | 1.7 | 0.085 | 0.036 | 0.13 | 0.78 | 0.78 | 0.86 |
| historical | 0.50 | 0.35 | 0.22 | 4.0 | 0.266 | 0.122 | 0.25 | 0.56 | 0.24 | 0.25 |
| risk_weighted | 0.88 | 0.88 | 0.77 | 2.4 | 0.119 | 0.042 | 0.13 | 0.89 | 0.78 | 0.86 |
| recommendation | 0.88 | 0.88 | 1.00 | 1.7 | 0.198 | 0.071 | 0.13 | 0.78 | 0.78 | 0.86 |
| combined | **1.00** | **1.00** | 0.68 | 2.4 | 0.215 | 0.080 | 0.09 | 0.89 | 0.77 | 0.86 |

Definitions: detection = share of scenarios with at least one failing positive selected; recall = failing positives found / positives; precision = failing positives found / tests selected; time to first failure is along the strategy's order using the label runs' measured times; redundancy = share of selected tests that read the same files as an earlier one; coverage retained = share of changed modules with at least one selected reader. Seed 7 gives the same picture within 0.03 (`results/benchmark_dev.json`).

## What the numbers say, and what they don't
- **Only combined detected everything.** It is the only strategy that both repeats the intermittent `t-mul` (5 runs; the fault fails 62.5% of runs, so a single run of run_all missed it in every seed) and treats a configuration-only change as mandatory (dependency and recommendation miss it).
- **Run-all is not the ceiling here** because it runs each test once. On cost it is 2.2 times combined.
- **Dependency selection is exact by construction** in this fixture (each test reads only its own modules), which is why it does so well. On a design with shared includes it would not be.
- **Historical** looks at past failures only, so it misses new faults.
- **Under tight budgets** combined is slightly behind dependency and risk-weighted (0.77 against 0.78 at 25%), because it spends budget on repeats and mandatory tests first.
- **Seeds barely differ.** The holdout seeds change the mutants and history, not the scenario set, so all three behave the same. This is a development holdout, not evidence of generalisation.

## Scheduling (executed, 30 campaigns)
All 30 ended `COMPLETED` and every audit chain verified. 87 runs, mean measured wall time 0.13 s per campaign. 51 adaptive decisions: 27 A2 (reproduce a first failure) and 24 A4 (block dependents of a failed prerequisite, e.g. `t-lw`/`t-sw` after `t-agu` failed, and six `decode` readers after `t-decode` failed). A1 and A3 did not fire in the benchmark; they are covered by unit tests. Mean parallel efficiency with 2 workers was 0.29, low because each fixture run lasts tens of milliseconds and thread and process start-up dominate. That figure says nothing about real simulator runs.

## Limits (also in the result files)
Synthetic design, simulator, faults and cost scale; scenarios written together with the engines; dependency exact by construction; costs include start-up noise; random is a baseline; the intermittent fault is modelled.
