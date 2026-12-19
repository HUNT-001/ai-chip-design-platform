# Final system architecture (release candidate)

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

One Python codebase, stdlib-first, files on disk as the store, one optional local HTTP process. No message queue, no database server, no microservices: nothing measured on Days 4–9 needs them (ADR-D10-04).

## Components and responsibilities

```
                 engineer (CLI)                       engineer (browser, read-only)
                      │                                         │
            python -m ava_graph workflow ...          python -m ava_graph workspace
                      │                                         │  token auth, CSP, 127.0.0.1
                      ▼                                         ▼
 ┌──────────────── workflow (ava_graph/workflow.py) ───────┐  ┌─ workspace.py + web/ ─┐
 │ 16 stages, each: completed | partial | failed | blocked │  │ view_model() from disk│
 │ | unavailable | awaiting_approval | skipped             │  │ /api/graph → reader   │
 └──┬──────┬──────┬──────┬───────┬───────┬──────┬──────┬───┘  │ ops of GraphService   │
    │      │      │      │       │       │      │      │      └───────────┬───────────┘
  risk  planner scheduler ava_evidence ingest  intel  patch,            api.GraphService
 (campaign/)     (AVA side) (VOE side) (graph) (regression, patch_validation  (Day 4–9 ops)
                   │          │          │      root cause,  (intel/)
                   │          │          │      recommend)
                   ▼          ▼          ▼
              runner  ──►  sealed record ──► graph snapshot + journal (derived)
          (fixture here;    ava-evidence/1.0
           Verilator/Spike  campaign audit chain
           on the laptop)   (source of truth)
```

| Component | Owns | Reads | Does not do |
|---|---|---|---|
| AVA orchestrator (`ava_patched.py`, AGENT_*) | tandem RTL/ISS runs, bug reports, confidence | RTL, ISS logs | graph analysis |
| `ava_evidence` (provenance, validation, trust) | records, seals, validation states, trust states, reproduction | run directories | decide outcomes from labels |
| `voe` | research-track kernel and policies | records | Day 10 workflow (not wired) |
| `ava_graph` store + ingest | the graph (derived) | records, RTL tree, git log | change records |
| `ava_graph.intel` | regression, clusters, investigation, debug, recommendations, patches, patch validation | graph, repo | read generator labels (guarded) |
| `ava_graph.campaign` | risk, plans, campaigns, adaptive decisions | graph, catalog | run anything without an approval |
| `ava_graph.workflow` (new) | stage order, stage state, project registry, failure handling | everything above | analysis of its own (it composes) |
| `ava_graph.workspace` (new) | read-only HTTP view | workflow state, reports, graph | run, approve, write |
| `ava_graph.forge` | Forge event/body and panel data | graph, plans | talk to Atlassian |
| Atlassian Forge app | Jira issues, Rovo agent | the ingest body | (separate repository) |

## Data ownership

| Data | Owner | Kind | Rebuild |
|---|---|---|---|
| `campaigns/CP-*/records/*.json` | scheduler | source of truth | — |
| `campaigns/CP-*/campaign.json`, `audit.jsonl` | scheduler | source of truth | — |
| `patches/P-*/patch.json`, `patch.diff`, `audit.jsonl` | patch | source of truth | — |
| `runs/<execution>/` | runner | artifacts referenced by records | re-run |
| `graph.json` (+ journal) | ingest | derived | `ops reconcile --ingest` from records |
| `reports/<WF>/*.json` | workflow | derived | re-run stages |
| `workflow.json`, `workflows/WF-*.json` | workflow | state | — |
| `project.json` | workflow | registry | — |
| `labels/` | demo generator | ground truth for checking demos | never read by a stage |

## Identifiers

| Thing | Format | Made by |
|---|---|---|
| Execution | free text, `[\w.-]` (`CP-…-t-and-r1-a0`, `x-base1-t-and-3`) | runner/scheduler |
| Campaign | `CP-` + 12 hex (digest of the plan body, which includes the workflow id) | planner |
| Patch | `P-` + 12 hex | patch |
| Workflow | `WF-` + 16 hex | workflow |
| Request | `req-` + 16 hex | API, workspace |
| Graph node | `Kind:hash` | store |
| Project | `[A-Za-z0-9][\w.-]{0,63}` | engineer |

## Status vocabularies (kept, mapped, not renamed)

Renaming would break Days 3–9 records and tests, so each vocabulary stays where it is and the workflow maps them (ADR-D10-05).

| Layer | Values | Meaning |
|---|---|---|
| Execution outcome | pass, fail, incomplete, error | from the observed exit status only |
| Validation state | COMPLETE, INCOMPLETE, UNVERIFIED, CONTRADICTORY, INVALID | record quality |
| Trust state | VERIFIED, SUPPORTED, FAILED, INCOMPLETE, UNVERIFIED, CONTRADICTORY, INVALID | what the evidence supports |
| Campaign state | PLANNED, APPROVED, QUEUED, STARTED, COMPLETED, FAILED, CANCELLED, BLOCKED | lifecycle; COMPLETED says nothing about pass/fail |
| Patch state | PROPOSED, APPROVED_FOR_VALIDATION, … | lifecycle |
| Patch validation | VALIDATED_IN_AVAILABLE_ENVIRONMENT, PARTIALLY_VALIDATED, TESTS_FAILED, PATCH_REJECTED, PATCH_NOT_TESTED, REQUIRES_HARDWARE_VALIDATION | result |
| Hypothesis tier | confirmed, strongly_supported, supported, weak, … | evidence grade, not a probability |
| Workflow stage | completed, partial, failed, blocked, unavailable, awaiting_approval, skipped, not_started | stage outcome |
| Failure class | component_unavailable, execution_failure, infrastructure_failure, evidence_collection_failure, evidence_validation_failure, analysis_failure, presentation_failure | why a non-verdict happened |

## Execution lifecycle

1. Plan (`PLANNED`) → named engineer approves (`APPROVED`) → `QUEUED` → `STARTED`.
2. Each task: `run_and_record` with an environment allow-list and process limits → sealed record written atomically → digest checked before the outcome counts.
3. Retries only for runs without a verdict; dependents of a failed prerequisite are blocked; adaptive rules add runs between rounds and log the reason with an audit reference.
4. `COMPLETED` or `FAILED`; an interrupted run is recovered to `BLOCKED` and resumed with its verified records reused.

## Trust and evidence lifecycle

Record → `validate` (state) → `trust.assess` (trust state, rule, reasons) → workflow keeps everything except `INVALID` or broken integrity → graph ingest → analysis reads trust per execution (weak and dirty passes carry caveats) → workspace shows the state, the rule and the reasons.

## Authentication and authorisation

| Surface | Auth | Roles | Notes |
|---|---|---|---|
| Graph API (`serve`) | bearer token, sha256 stored | reader < ingester < admin | rate limits, failed sign-in limit, depth limit, audit log |
| Workspace (`workspace`) | same tokens | any valid token reads; graph forwarding only for reader ops | no writes at all |
| CLI | local user | — | approvals record the name given; there is no identity check |
| Runner | none | — | runs as the local user (not a sandbox) |

There is no project isolation inside one service: any valid token reads every project in the workspace (risk R2).
