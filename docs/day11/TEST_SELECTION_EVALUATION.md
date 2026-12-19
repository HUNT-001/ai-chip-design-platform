# Test selection evaluation (E6)

> Scope: synthetic tinysoc-c design and Python stand-in simulator. This is a demo, not validation. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

**Command.** `python -m research.day11.exp_selection --out docs/day11/raw --seeds 501-510`. Raw output is in `raw/e6_selection.json`. The Day 8 benchmark runs unchanged on 10 fresh seeds × 10 change scenarios. 80 scenarios have a fault some test can catch. The other 20 (low_risk, incomplete_coverage) have none.

**How detection is counted.** Every test is run on every changed tree, and those runs are the labels. A strategy detects a fault only if a test it selected actually failed on that tree. Selecting a test that would have failed doesn't count unless the test ran.

## Equal budgets (fraction of the run-all measured cost)

| Strategy | Recall at 25% | Recall at 50% | Scenarios detected at 25% (of 80) |
|---|---|---|---|
| combined (the planner) | 0.77 | 0.86 | 70 |
| dependency only | 0.77 | 0.86 | 70 |
| risk-weighted | 0.77 | 0.86 | 70 |
| recommendation | 0.77 | 0.86 | 70 |
| random (20 shuffles) | 0.25 | 0.45 | 70 (mean over shuffles; often partial) |
| historical failures | 0.24 | 0.25 | 40 |
| run-all, cut at the budget | 0.30 | 0.48 | 38 |

Paired by seed, combined − dependency = **0.00** at both budgets, a tie on all 10 seeds. Against random, historical and run-all, combined is ahead on all 10 seeds (sign test p = 0.002; differences 0.38 to 0.60 in recall).

At 25% and 50% budgets the planner adds **nothing** over plain dependency selection. All four structure-aware strategies pick the same tests. All four also miss the same 10 scenarios (intermittent): the budget cuts the repeats an intermittent fault needs.

## Without a budget (each strategy's own selection)

| Strategy | Detection (of 80) | Tests selected | Cost (s) | Time to first failure (s) | Coverage retained |
|---|---|---|---|---|---|
| combined | **1.00** | 2.4 | 0.234 | 0.090 | 0.89 |
| risk-weighted | 0.88 | 2.4 | 0.134 | 0.049 | 0.89 |
| recommendation | 0.88 | 1.7 | 0.214 | 0.078 | 0.78 |
| run-all | 0.88 | 11 | 0.531 | 0.215 | 0.89 |
| dependency | 0.75 | 1.7 | 0.095 | 0.043 | 0.78 |
| historical | 0.50 | 4 | 0.288 | 0.132 | 0.56 |
| random | 0.40 | 2.4 | 0.120 | 0.077 | 0.39 |

The planner's advantage comes from two scenarios only:

- **intermittent**: it repeats the flaky multiplier test, which run-all, dependency and risk-weighted don't.
- **config_only**: dependency selection picks nothing when no file changed.

It pays for that with 2.5× the cost of dependency selection.

Run-all itself misses the intermittent fault (10/10) because it runs each test once.

## What the result supports

- **Supported.** Structure-aware selection, of any of the four kinds, finds the fault at a quarter of run-all's cost, and is far better than random, history-only or truncated run-all at equal cost.
- **Not supported.** The claim that the combined planner beats simple dependency selection at a fixed budget. At an equal budget the two tie.
- **Supported, narrowly.** Repeat scheduling for known-intermittent tests, and configuration awareness, each catch one scenario class that simpler methods miss.

The numbers repeat almost exactly across seeds, because the scenarios are scripted and only the mutation operator changes. The tight intervals reflect a deterministic fixture, not a precise estimate of real-world behaviour.

## Not evaluated

Mandatory-test preservation under dependency constraints is covered by Day 8 unit tests, not by this benchmark. Larger budgets (75%, 100%) are not in the Day 8 harness; the unbudgeted table above stands in for them. Coverage here means "a selected test reads the changed module", not RTL coverage.
