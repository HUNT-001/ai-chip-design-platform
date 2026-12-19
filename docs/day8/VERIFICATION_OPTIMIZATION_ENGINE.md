# Verification optimization engine

Code: `ava_graph/campaign/optimize.py`. It ranks tests and selects a subset under a budget. It runs nothing.

## Strategies (`STRATEGIES`)
| Name | Ranking |
|---|---|
| `run_all` | every catalogued test, in name order |
| `random` | seeded shuffle (a baseline) |
| `dependency` | tests whose latest recorded run read a changed file, then the rest |
| `historical` | most recorded failures first |
| `risk_weighted` | readers of the highest-risk modules first |
| `recommendation` | the Day 6 recommender's tiers (mandatory, high, optional), then diagnostic value |
| `combined` | mandatory first, then tier, risk, diagnostic value, failures, then cost |

Every strategy returns a permutation of the catalogue (`test_every_strategy_returns_a_permutation`).

## Selection under constraints
`select(ranking, costs, budget_s, mandatory, repeats, cutoff, allow_unmeasured)`:
- Mandatory tests are always kept, whatever they cost.
- Non-mandatory tests are added in rank order while they fit the budget.
- A non-mandatory test with no measured cost is not selected unless `allow_unmeasured` is set, because it cannot be shown to fit the budget.
- Every test left out gets a reason: the budget arithmetic, no measured cost, or not selected by this strategy.
- If mandatory tests alone exceed the budget, the result says `over_budget: true` and adds `if_cut_to_budget`: what would run and what would stay unrun if the engineer chose to cut. It is marked "not applied"; the selection itself keeps every mandatory test.
- `trade_offs()` states, in words, how many tests were left out for the budget and the measured time saved, which of them the recommender linked to the change, whether mandatory tests alone exceed the budget, and which costs are unknown.

## What the brief asked and where it is
- "Never silently exclude a mandatory test because it is expensive": the keep-mandatory rule above, tested by `test_mandatory_tests_are_never_dropped_for_budget` and `test_select_drops_optional_with_reason_and_keeps_mandatory`.
- Full plan plus a prioritised subset with trade-offs when over budget: `budget.full_plan`, `budget.if_cut_to_budget`, `budget.trade_offs` in the manifest.
- Comparison of all seven strategies at equal budgets: `CAMPAIGN_BENCHMARK_REPORT.md`.
