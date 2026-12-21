# Day 13 implementation backlog

> Same rules as before: one issue per PR, red test first, "Refs #N" only, nothing in frozen paths before round 3, my go-ahead for every PR.

## Do next (Day 12 found the gap)

| # | Item | Why | Red test first |
|---|---|---|---|
| 1 | Holdout generator: multi-file fault commits and module-dependency edges | E4/E6 fixtures have 0 dependency edges and one module per fault commit, so top-K localisation, dependency root cause and the planner's extra signals can't be measured | A generated history has at least one fault commit touching two modules and at least one dependency edge |
| 2 | Deterministic E6 budgets | E6 costs come from measured run durations, so recall at a budget moves between runs even on main (Day 12 re-run) | Two runs of one seed give the same selection |
| 3 | Overfitting-patch case in E7 | A patch that passes every known test but is wrong is the failure mode Day 9B ranked first; E7 has none | The case is rejected, or the report says it isn't |
| 4 | VOE: record the checkout path at intake | `assessment()` re-checks against the store's copies, where the commit can't be looked up | An intake with a repo base keeps `missing:source.commit_in_repository` on re-assessment |
| 5 | Deterministic test order in E2 plans | Mandatory tests with equal priority come out in a different order between runs | Two runs give the same `plan_tests` |
| 6 | Remove `make push` (Day 10 F9) | Still open | `make help` lists no push target |

## After my laptop runs

| # | Item | Depends on |
|---|---|---|
| 7 | Time one Ibex Verilator build | My laptop (WSL) |
| 8 | Round 3 (Ibex RVFI), as pre-registered | 7 |
| 9 | #217 RTL-bug round, as pre-registered | 8 |
| 10 | Adapter from #217 runs into the Day 11 harness (E4 and E7 inputs, truth kept separate) | 9 |
| 11 | Re-run E3 and the Ibex part of E9 with `sample_graph.json.gz` | The sample file on the machine that runs it |

## Later

- Signed records or a trusted runner, so independence and outcomes aren't only declared (closes `forged_outcome_resealed`).
- Hybrid storage (SQLite durable, graph as cache), once real histories exist (ADR-012-4).
- First-request latency after a write (the per-revision cache helps warm requests only).
- Forge panels after Codegeist (22 Dec).
