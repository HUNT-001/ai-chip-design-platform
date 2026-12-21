# Forge integration

Forge (AVA Triage for Jira) is a separate repository and I did not change it. What I added here is the service side it would call, in `ava_graph/api.py` and `ava_graph/vcampaign/forgeview.py`, under the same roles, limits and audit log as every other operation:

| Step | Operation | Role |
|---|---|---|
| Define objectives, tools, configuration | the spec document | - |
| Validate and review the plan | `vcampaign_plan` (returns the plan; `executed: false`) | admin |
| Approve or cancel | existing `campaign_decision` | admin |
| Launch | outside the service: `python -m ava_graph.vcampaign run <cdir> --repo <checkout>` | engineer |
| Stage states | `vcampaign_status` (PLANNED, QUEUED, RUNNING, COMPLETED, FAILED, SKIPPED, NOT_RUN, TIMED_OUT, CANCELLED, INVALID_EVIDENCE) | reader |
| Results, evidence, conflicts, assessment, reproduce commands | `vcampaign_results` | reader |
| Graph questions | `vcampaign_query` | reader |

Launch stays outside the service on purpose: the Day 8 rule is that the API has no operation that runs anything (`test_day8.py` asserts `run_campaign` is not an operation), and running EDA tools from an HTTP request would cut across that. `test_api_plans_reports_and_never_runs` checks the operations, the roles and that no `vcampaign` run operation exists.

Not done: a Forge panel in the Forge repository, and screenshots. Both wait for Codegeist (22 Dec), as the Day 13 backlog says.

The CLI prints the same documents: `python -m ava_graph.vcampaign status <cdir>`.
