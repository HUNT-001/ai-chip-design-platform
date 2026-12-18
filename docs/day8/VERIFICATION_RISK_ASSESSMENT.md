# Verification risk assessment

Code: `ava_graph/campaign/risk.py`. Schema: `ava-campaign-risk/1.0`. Entry point: `assess(g, files, commit=None, modules=None, config_changes=None, repo=None)`.

## What it answers
Given a change (files, or modules, and optional test configuration changes), which modules are at risk and why. It reads only the verification graph. It runs nothing and writes nothing.

## Scoring (transparent and additive)
Each factor is one of three kinds. The kind is stored on every factor in the output.

| ID | Factor | Kind | Points | Fires when |
|---|---|---|---|---|
| F1 | directly_changed | measured | 3 | a file defining the module is in the change set |
| F2 | instantiates_changed_module | heuristic | 1 | the module instantiates a changed module (from the RTL scan) |
| F3 | prior_failures_annotated | measured | 1 each, max 3 | recorded failures are annotated on the module |
| F4 | prior_regression_on_file | measured | 2 | a recorded pass-to-fail step changed this module's file |
| F5 | intermittent_reader | measured | 1 | a reading test passed and failed on the same setup |
| F6 | no_reading_test | missing | 2 | no recorded run read the module's file |
| F7 | unreliable_latest_run | measured | 1 | a reading test's latest run is dirty, weak or has no verdict |
| F8 | configuration_changed | measured | 2 | a reading test's configuration is in the change set |
| F9 | coverage_gap | measured | 1 | a reading test reported functional coverage below 75% |

Levels: score 5 or more is high, 3 or more is medium, otherwise low. The overall level is the highest module level.

## Rules from the brief and how they are kept
- **Missing coverage is not low risk.** A module that no test reads gets F6 (+2) and `confidence: insufficient`. A reading test with no coverage report lowers confidence to `partial` and is listed under `missing_information`; it never subtracts points.
- **Measured and heuristic are separate.** F2 is the only heuristic factor. Every factor in the output carries its kind, and `scoring_method.kinds` explains the three kinds.
- **Many dependents is not high risk.** Blast radius (`impact.instantiated_by`, `impact.tests_reading`) is reported but scores 0 points. `test_dependents_alone_add_no_points` checks that `decode`, read by 7 tests, gets no points for its readers or dependents.

## Output fields
`assessment_id` (RA-…, a digest of the inputs and graph state), `affected_modules`, `relevant_changes`, per-module `factors` with evidence ids, `supporting_evidence`, `missing_information`, `scoring_method` (factor table, levels, what is not scored), `interpretation` (one line per module, in words), `recommended_actions`, `confidence`, `executed: false`.

## Known limits
- Weights are hand-set. They were not fitted to data and nothing claims they are calibrated.
- F3 depends on failure-to-module annotations, which are design inferences (`FAILURE_AFFECTS_MODULE`), not measurements of the fault location.
- Only functional coverage from `coverage_summary.json` is read. Code coverage, assertions and formal results are not in the graph.
- On real Ibex data, F1 needs source-read evidence that most Ibex runs do not record yet (register T46).
