# Campaign execution planner

`ava_graph/vcampaign/planner.py:plan(spec)` returns an `ava-campaign-plan/1.0` document with the fields the scheduler reads (`selected_tests` with `requires` and `resources`, `resource_requirements.pool`, `execution_constraints`) plus a `vcampaign` block: spec digest, objectives, the DAG's waves, each tool's probed version and the tools that are missing.

- A stage is a scheduler "test", one repeat, no adaptive rounds.
- Only the stages in the spec run. Nothing is added because an adapter exists.
- Missing tools are reported at plan time (`unavailable_tools`, `warnings`); the plan is still made so the gap is visible, and those stages record NOT_RUN.
- There is no duration estimate: these stages have no measured history, so the plan says so instead of guessing.
- Nothing runs until `approve` names an engineer.

Example (from the clean ALU spec): waves `[[cc-build, fv-prove, iv-build, vl-build], [cc-test, iv-sim, vl-sim]]`.
