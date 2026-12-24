# Verification closure planner

Code: `ava_graph/readiness/closure.py`. It does not schedule anything itself: runnable actions become one Day 14 campaign spec via `planning.engine.vspec_for` and run through `planning.engine.day14_executor` (Day 14 orchestrator, Day 8 scheduler). The API has no run op; `python -m ava_graph.readiness run-closure --engineer <name>` runs it, with the engineer recorded as the approver.

Inputs: the assessment's open gaps, the catalog (tests, stages, cost hints), the policy's mandatory tests, a budget, recorded durations when given, and which coverage-instrumented tests exercise each module. Outputs: chosen actions, deferred actions with the reason, runnable tests, estimated cost, protected and manual actions, and the gap ids the runnable actions are expected to close.

Its use on real evidence is reported in CLOSURE_PLAN_EVALUATION.md.

Not built: generating new stimuli or new tests (actions `expand_test_suite`, `generate_additional_stimuli` are listed for an engineer), and Day 15 risk scores as a tie-breaker (the planner orders by mandatory, severity, gap class and value per second).
