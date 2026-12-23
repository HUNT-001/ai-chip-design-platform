# Forge: risk-aware verification planning

Forge (AVA Triage for Jira) is a separate repository; it reads the graph API. Day 15 adds four API operations (`ava_graph/api.py`):

| Op | Role | Does |
|---|---|---|
| `vplan_create` | admin | base and target commits (+ budget, mandatory tests, release flag) -> plan, impact, risk, comparison panel; stored as PLANNED. Reads git only |
| `vplan_status` | reader | state, approval, rounds, expansion, assessment, panel (with measured runtime once run), audit-chain check |
| `vplan_explain` | reader | the planning page and every decision record |
| `vplan_decision` | admin | approve (named engineer, expansion on/off, expansion budget) or reject |

Launch stays outside the service, as Day 8 set it: after approval, `python -m ava_graph.planning run --plan <dir>` on the runner. There is no run operation in the API (`test_api_plans_approves_and_reports_but_never_runs`).

The comparison panel (`service.forge_panel`): tests selected, mandatory tests, estimated runtime (labelled estimate), actual runtime (measured, "not run" until then), objectives addressed, measured coverage ("no coverage instrumentation: module-targeted only" here), known unresolved risks, evidence status. Its note says fewer tests is not equal confidence.

User steps 1-16 of the brief map to: choose revisions and budget (`vplan_create`), inspect changes, modules, objectives, risk, both plans and exclusions (create/explain), approve or reject (`vplan_decision`), launch (CLI), monitor expansion and evidence (`vplan_status`). A Forge panel in the Forge repository is not part of this change.
