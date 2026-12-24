# Forge: verification closure and readiness

Forge reads the platform through the Day 5 JSON API (`ava_graph/api.py`). Day 18 adds:

| Op | Role | What it gives |
|---|---|---|
| readiness_assess | admin | assess the checkout against every campaign under the root; returns the Forge panel |
| readiness_list | reader | stored assessments: commit, state, policy |
| readiness_dossier | reader | dossier, Forge panel, Markdown report |
| readiness_trace | reader | one requirement: objectives, tests and their executions, properties, coverage, gaps, waivers |
| readiness_gaps | reader | gaps, optionally of one class |
| readiness_coverage | reader | observations, availability, findings, uncovered points |
| readiness_closure_plan | reader | the closure plan (nothing runs) |
| readiness_verify | reader | re-derive and compare |
| readiness_compare | reader | two assessments: gates, tests, gaps, coverage |
| readiness_waiver | admin | request, approve, reject, revoke, list |

`service.forge_panel` puts the execution ids behind every gate, gap and coverage figure next to the figure, so the panel does not show a number without its records. Running a closure campaign is not an API op (the Day 8 rule: the service never runs tools); it is `python -m ava_graph.readiness run-closure --engineer <name>`.

Not built: the Forge UI views themselves (the Atlassian app is outside this repository); the ops are what it would call. Tested: `test_api_assesses_traces_and_records_waivers` (real tools).
