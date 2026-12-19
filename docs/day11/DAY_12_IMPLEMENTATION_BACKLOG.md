# Day 12 implementation backlog

> Scope: the priorities below come from a demo evaluation on synthetic fixtures, not validation. There is no sandbox and no project isolation.

Each item follows Pavan's rules: one issue per PR, red test first, "Refs #N" only, nothing in frozen paths before round 3 (comparators, converters, schema, `validation/ibex/`, `ava_shared/`, the runner, scripts). Every PR needs his go-ahead.

## Must do (Day 11 found a defect)

| # | Item | Evidence | Red test first | Touches |
|---|---|---|---|---|
| 1 | A fabricated human attestation must not make a record VERIFIED | E1: 10/10 false VERIFIED | `human_attestation_fabricated` from `exp_trust.py` as a unit test | `ava_evidence/trust.py` |
| 2 | An "independent" tool check must differ in program or input hashes, not only in tool name | E1: 10/10 false VERIFIED | `independent_is_same_program` as a unit test | `ava_evidence/trust.py` |
| 3 | A record naming a commit not in the repository must not be SUPPORTED when the repository is available | E1: 10/10 SUPPORTED | `commit_random_resealed` as a unit test | `ava_evidence/validate.py` |
| 4 | Analysis ops rescan the whole history per request: 8.6 s for `plan_campaign` at 32k executions, superlinear growth | E9 | Perf guard: `recommend_tests` at 8k executions under a set bound | `ava_graph/campaign`, `intel` (materialised or incremental facts) |

Items 1–3 change what `voe/evidence_intake.py` passes on. Check the VOE tests stay green, without running any voe* script.

## Should do (Day 11 found a gap in the evidence)

| # | Item | Why |
|---|---|---|
| 5 | Hybrid storage: SQLite as the durable store, with the graph rebuilt in memory as a cache | E3: SQL is 2.7× smaller and 16× faster to load; the graph is faster to query |
| 6 | Adapter from #217 runs to E4 and E7 inputs: graph, opaque requests and a separate truth file | Lets the Day 11 harness run on real Ibex bugs the day round 3 and #217 finish |
| 7 | Multi-file commits and module-dependency edges in the holdout generator | E4/E6 fixture has 0 dependency edges, and every fault commit touches one module, so top-K and dependency effects can't be measured |
| 8 | An overfitting-patch case for E7: a patch that passes every known test but is wrong | The failure mode Day 9B says matters most; untested |
| 9 | Remove `make push` (F9) | Still open from Day 10 |

## Laptop (Pavan, WSL)

| # | Item | Notes |
|---|---|---|
| 10 | Time one Ibex Verilator build | Needed before any honest estimate for rounds 3 and #217 |
| 11 | Round 3, as pre-registered | First passing Ibex baseline |
| 12 | #217 RTL-bug round, as pre-registered | Then run the Day 11 harness on it (item 6) |

## Later

- 5-task HWE-Bench trial and its upstream licence checks.
- RTL-Repair licence and harness check.
- Forge panels (handoff H5) after Codegeist (22 Dec).

## Ordering note

Nothing here removes a component. You've said you want the platform built up, not cut down, and Day 11's "unproven" verdicts mean "not yet tested where it could matter". The reason to put real-data runs ahead of new analysis features is that the engines already sit at a ceiling on the fixture, so a new feature can't show its value until real histories exist.
