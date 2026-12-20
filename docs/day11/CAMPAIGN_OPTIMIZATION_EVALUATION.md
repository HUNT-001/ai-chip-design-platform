# Campaign optimization evaluation (E6 execution side, E2)

> Scope: synthetic fixture and Python stand-in simulator. This is a demo, not validation. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

E6 ran every combined plan through the Day 8 scheduler: 100 campaigns over 10 seeds, with 2 workers and adaptive rules on.

| Measure | Result |
|---|---|
| Campaigns executed | 100. All COMPLETED. |
| Audit chains intact | 100/100 |
| Adaptive decisions taken | 170. These are rule firings: repeat on failure and expand to dependants. |
| Mean parallel efficiency, 2 workers | 0.27 |
| Planning (risk + recommendation + plan) per scenario | under 0.1 s on these graphs (see E9 for the planning-time scaling) |

## What the numbers mean

- **Low parallel efficiency is expected here, not a defect.** Each run is ~40 ms of simulator time plus ~45 ms of evidence capture (E2), and a campaign has 1–4 tests. There is nothing to overlap. The figure says nothing about real simulator runs.
- **Cost reduction is real but comes from selection, not from the scheduler.** The combined plan costs 0.23 s against 0.53 s for run-all (44%) and still detects every fault class in this fixture. Dependency-only costs 18% of run-all and detects 75% (see `TEST_SELECTION_EVALUATION.md`).
- **The adaptive rules work as written** (170 firings, no stuck campaigns). Their contribution can't be separated from the plan's repeats without a code switch, so it is listed as unproven in the ablation study.

## Campaign planning claims, checked

| Day 8 claim | Day 11 finding |
|---|---|
| The planner preserves mandatory tests | Holds: every executed plan kept its mandatory tests (unit tests plus 100 executions). |
| The planner beats simpler selection | **Only when it can spend more.** It ties dependency selection at a 25% or 50% budget (E6). |
| Over-budget plans name what they would drop and never drop mandatory tests | Not re-tested in Day 11. Day 10 showed it on one decode scenario. |
