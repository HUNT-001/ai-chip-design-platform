# Campaign optimization improvements, Day 12

> Scope: E6's synthetic histories (10 seeds, 501–510). No real campaign data.

**Decision: no change to selection or scheduling logic.** E6 found that the combined planner ties dependency-only selection at the 25% and 50% budgets on 10/10 seeds (recall 0.77 and 0.86), and that risk weighting adds nothing measurable at a fixed budget. A more complicated selector has not earned its place; a new one would be worse.

**What did change.** `plan_campaign` and `assess_risk` no longer rescan the whole history on each request (ADR-012-1), and `assess_risk` looks regression steps up by file. Mandatory and sign-off tests are still enforced the same way, and explanations of inclusion and exclusion are unchanged.

**Re-evaluation.** E6 can't show this on its own: its budgets come from measured run durations, so recall moves between runs even on main (combined 0.772 on Day 11, 0.771 on a main re-run, 0.767 on the branch, at 25%). A direct comparison does: every analysis op, `assess_risk` for 40 modules and `plan_campaign` give byte-identical answers on main and the branch for the same graphs (`DAY_12_REGRESSION_TEST_REPORT.md`). Warm `plan_campaign` time at 8k and 32k executions is in `DAY_12_BEFORE_AFTER_BENCHMARKS.md`.

**Recommendation.** Make dependency-only the documented default and keep the combined planner as an option, until a real history shows the extra signals help. Day 13 needs a holdout with dependency edges and multi-module commits before that comparison means anything.
