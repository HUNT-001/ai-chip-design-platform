# Verification resource budgeting

| Constraint | Where | Effect |
|---|---|---|
| Total time budget (planning) | `constraints.budget_s` | Day 8 select fits optional tests; mandatory over budget blocks the plan |
| Expansion budget (execution) | `approve(expansion_budget_s=...)` | after it is spent, expansion decisions are recorded with `applied: false` |
| Parallel workers, CPU pool | catalog `limits` -> Day 14 spec -> Day 8 scheduler | stages run at most `workers` at a time |
| Memory, CPU seconds, file size per stage | Day 14 `stages.ISOLATION` | allow-listed environment and rlimits |
| Priority | mandatory tests are ordered first in each round | |
| Tool requirements | `tests[].tools`, probed at planning | missing tool: X4, and BLOCKED if mandatory |

Costs: median measured duration per test from history; catalog hints are used only when nothing is measured and are labelled `catalog hint (estimated, never measured)`; unmeasured tests make the estimate a lower bound.
