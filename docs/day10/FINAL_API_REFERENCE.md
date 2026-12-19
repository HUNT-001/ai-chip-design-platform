# Final API reference

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Two HTTP surfaces and one CLI. Both HTTP surfaces use the same tokens file (`{sha256(token): role}`), listen on 127.0.0.1 by default and have no TLS.

## Response envelope (both surfaces)

```json
{"ok": true,  "op": "…", "result": {…}, "meta": {…}, "request_id": "req-…"}
{"ok": false, "op": "…", "status": 4xx|5xx, "request_id": "req-…",
 "error": {"code": "unauthorized|forbidden|bad_request|too_large|rate_limited|not_found|conflict|limit|internal|unavailable",
           "message": "…", "error_class": null | "<failure class>"}}
```

`meta` (graph API only): `revision`, `visited`, and for list answers `page`, `page_size`, `total`, `next_page`. An internal error never returns a traceback; it names the request id.

## Graph API — `python -m ava_graph serve`

`POST /` with `Authorization: Bearer <token>` and `{"op": "<name>", "args": {…}}`. Limits: 4 MB body, JSON depth 32, 120 requests/minute/token, 20 failed sign-ins/minute/client.

| Op | Role | Purpose |
|---|---|---|
| health | reader | dependencies and whether each is usable |
| stats | reader | node and edge counts |
| execution_relationships, failures, trace_failure, correlate_failures | reader | graph navigation |
| investigate_regression, module_impact, commit_impact, root_cause_report | reader | Day 4 analysis |
| compare_campaigns, compare_revisions, compare_executions, regression_events, cluster_failures, investigate_failure, change_impact, recommend_tests, explain_execution, explain_signature | reader | Day 6 intelligence |
| debug_failure, forge_debug_panel, patch_status | reader | Day 7 |
| assess_risk, plan_campaign, campaign_status | reader | Day 8 (planning writes nothing) |
| forge_context | reader | Forge panel context |
| ingest_execution | ingester | add one sealed record from under the ingest root |
| patch_decision, campaign_decision, save | admin | decisions and snapshot |

There is no op that runs a campaign or validates a patch (ADR-D10-03).

## Workspace — `python -m ava_graph workspace`

| Path | Method | Body | Result |
|---|---|---|---|
| `/`, `/index.html`, `/app.js`, `/app.css` | GET | — | the page (CSP `default-src 'self'`, `nosniff`, `DENY` framing, `no-store`) |
| `/api/workspace` | POST | `{"op": "health"}` | per-project graph and workflow state |
| `/api/workspace` | POST | `{"op": "projects"}` | `project.json` of each project |
| `/api/workspace` | POST | `{"op": "view", "args": {"project": id, "workflow_id"?: "WF-…"}}` | the view model (below) |
| `/api/graph` | POST | `{"project": id, "op": <reader op>, "args": {…}}` | the graph API answer on that project's graph |

Any valid token may read. Admin and ingester ops are refused (403) even for an admin token. Authentication happens before the project or op is looked at.

### View model (`ava-workspace-view/1.0`)

`project`, `revisions` (last 8 commits), `graph` (stats), `workflow` (stages), `workflows` (all, with status counts), `campaign` (state, audit, results, Forge campaign panel), `risk`, `plan`, `plan_unbudgeted`, `provenance`, `evidence`, `regressions`, `investigations`, `recommendations`, `patch` (diff, state, audit chain, validation), `labels_hidden`. A part not produced yet is `null`; an unreadable part is `{"error": "…"}`.

## CLI — `python -m ava_graph workflow`

| Action | Arguments | Effect |
|---|---|---|
| init-demo | `--workspace W [--seed 7]` | synthetic tinysoc-c project with history |
| register | `--project ID --graph G [--name] [--data-kind]` | analysis-only project from a snapshot |
| change | `--project ID --scenario alu_and\|shifter\|decode\|readme` | one controlled change (synthetic project only) |
| start | `--project ID --objective TEXT [--budget-fraction F] [--inject …]` | new workflow |
| run | `--project ID [--until STAGE]` | run what can run; stop at an approval |
| approve | `--project ID --by NAME [--what campaign\|patch] [--note]` | record a named approval |
| reset | `--project ID --stage STAGE` | re-run from a stage |
| accept | `--project ID --by NAME` | move `verified_revision` to the workflow's HEAD |
| show / view / projects | | JSON state |

Exit codes: 0 done, 2 refused (with the reason on stderr), 1 bad input.

`python -m ava_graph demo setup|tour|clean --workspace W` wraps these for the demonstration. Day 4–9 commands (`build`, `query`, `audit`, `serve`, `campaign`, `patch`, `ops`, …) are unchanged.
