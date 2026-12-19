# Forge campaign integration

Decision X7 holds: no new Forge feature before M7 (Dec 21). So the panel exists only on the AVA side, inside the existing `ava_graph/forge.py` and `ava_graph/api.py`, the same way Day 7's debug panel did. Nothing in `ava-triage-forge` changed.

## Payload: `forge.campaign_panel(plan, status=None)`
Schema `ava-forge-campaign/1.0`, read-only. If it would exceed 120 kB (`MAX_PANEL_BYTES`), the excluded-test and record lists are cut to 10 and `truncated: true` is set.

| Brief asks the panel to show | Field |
|---|---|
| why the campaign exists | `why` (objective, overall risk, assessment id) |
| what changed | `changes` (files, configuration changes) |
| modules at risk | `modules_at_risk` (per-module factors and level) |
| selected tests and why | `selected_tests` (priority, stage, repeats, top reasons, estimate) |
| excluded tests and why | `excluded_tests` |
| trade-offs | `trade_offs` |
| unmet requirements | `unmet_requirements` (missing information, unmeasured costs, over budget, tests not run) |
| results | `results` (runs, passed, failed, errors, blocked, cancelled, failing tests, measured times, efficiency), `null` before execution |
| evidence | `evidence` (audit chain check, run record ids), `adaptive_decisions`, and `checkpoints` (approval before any run) |

## API ops (`python -m ava_graph serve`)
| Op | Role | Effect |
|---|---|---|
| `assess_risk` | reader | risk assessment from the graph |
| `plan_campaign` | reader | a `PLANNED` manifest; `panel: true` adds the Forge payload. Nothing is stored or run. |
| `campaign_status` | reader | state, results and panel of a stored campaign; `UNTRUSTED` if its audit chain or plan digest fails |
| `campaign_decision` | admin | `approve` or `cancel`, with a named engineer; returns `executed: false` |

There is no op that runs a campaign. A stored campaign is created with the CLI (`campaign plan --out <root>`), and execution starts from the CLI on the machine that has the runner, after approval. `serve` takes `--campaign-root` and `--campaign-catalog`.

## Approval before execution
The panel shows the plan; approving is the admin op or `campaign approve --engineer <name>`; running is `campaign run`, which refuses anything not approved. `test_api_campaign_ops_and_roles` checks that a reader cannot approve, that an approval returns `executed: false`, and that no run op exists.

## Forge side (after M7, not done)
The Forge chat would add a panel that calls `plan_campaign` / `campaign_status` and renders the fields above, with the approve button calling `campaign_decision`. I did not write a handoff to the Forge chat today; register T66 is Designed only.
