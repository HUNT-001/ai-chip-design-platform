# Adaptive verification execution

Source: `ava_graph/planning/engine.py`.

Lifecycle: `create` (PLANNED) -> `approve` (named engineer; BLOCKED plans refused; expansion on/off and an expansion budget) -> `execute` (RUNNING, rounds) -> FINISHED, or INTERRUPTED and resumable. `reject` is final. Every step is appended to the Day 7 hash-chained audit log (`audit.jsonl`); the state is saved after each round.

A round: cache lookup per unsettled test (mandatory first) -> one Day 14 spec of the tests to run -> `vcampaign.orchestrate` (Day 8 scheduler, sealed records, VOE intake, normalisation, conflicts) through `day14_executor` -> per-test outcome (pass / fail / no_verdict / invalid) -> cache store -> expansion rules.

Expansion rules (add only):

| Rule | Trigger | Adds |
|---|---|---|
| E1 | a test failed | unselected tests linked (declared or stronger) to its modules, to the modules that instantiate them, and to its objectives |
| E2 | a test ended without a verdict | one retry, never counted as a pass |
| E3 | a Day 14 conflict on a check | formal tests on that check (independent engine) |
| E4 | a high-risk module has no selected test with a non-inferred link | the strongest such test |

The failure-driven example from the brief maps as: failure (round 1) -> normalised by Day 14 -> VOE assessed by Day 14 intake -> modules and objectives from the knowledge model -> E1 adds tests -> round 2 runs them -> outcomes join the assessment.

Supported: initial planning, prioritisation (mandatory first), failure expansion, risk expansion, tool-unavailable (the Day 14 runner records the stage as not run; the test is no_verdict and the campaign INCOMPLETE), budget (expansion budget), retry, interruption and resumption, partial completion, evidence preservation (each round is its own Day 14 campaign directory).

Not supported: killing a running round mid-stage from the planner (Day 14 backlog item 3), resource budgets beyond the Day 14 limits (workers, cpu, memory per stage).
