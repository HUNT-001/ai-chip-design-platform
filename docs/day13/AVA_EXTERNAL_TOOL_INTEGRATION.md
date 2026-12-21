# AVA external tool integration

AVA owns the lifecycle. Every external tool runs as a stage of a campaign that an engineer approved (Day 8 scheduler, Day 14 campaign states). Nothing in `ava_graph.eda` starts a tool on its own except `fusesoc.resolve`, which is recorded the same way.

| AVA control | How |
|---|---|
| Approval gate | `vcampaign run` refuses a campaign that is not APPROVED |
| Lifecycle per execution | `contract.lifecycle_path`; checked by `check_path` |
| Tool invocation | `stages.make_runner` only; argv lists, no shell |
| Refusals before running | missing tool, refused arguments, missing sources: a sealed record with `command: null` |
| Timeout | per stage, kills the whole process group (Day 13) |
| Cancellation | the scheduler cancels stages that have not started; a running stage is not interrupted (Day 14 backlog) |
| Duplicate execution | each execution id gets its own work directory; an existing one is refused; the scheduler keeps final verdicts on resume |
| Result collection | `executions.campaign_executions` → `CDIR/executions.json` |

Is it reliable? On the runs here: every real execution in the tests and demos normalized with no refusal, and the failure fixtures landed in the class they were built for. It has not been run on a large design or under load beyond 3 workers (Day 14).
