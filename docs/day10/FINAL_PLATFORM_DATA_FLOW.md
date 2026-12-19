# Final platform data flow

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

The sixteen workflow stages, what each reads and writes, and what happens when it cannot do its work. Paths are relative to `<workspace>/projects/<project>/`.

| # | Stage | Reads | Writes | Not possible → status |
|---|---|---|---|---|
| 1 | project | `project.json` | — | no project → blocked |
| 2 | revision | repo `HEAD`, `verified_revision` | changed files | no repo → blocked; dirty tree → partial |
| 3 | objective | workflow input | — | empty → blocked |
| 4 | risk | graph, changed files | `reports/WF/risk_assessment.json` | no change → blocked; graph unreadable → failed (component_unavailable) |
| 5 | plan | graph, catalog, risk | `campaigns/CP-*/campaign.json`, `reports/WF/campaign_plan*.json` | planner error → failed |
| 6 | approval | engineer name (CLI) | campaign audit `approve` | none yet → awaiting_approval |
| 7 | execute | campaign, repo working tree | `runs/<execution>/`, `campaigns/CP-*/records/`, `results.json`, audit | no runner → unavailable; campaign FAILED → failed |
| 8 | provenance | records | `reports/WF/provenance.json` | a required field missing → partial (named per record) |
| 9 | evidence | records, run dirs | `reports/WF/evidence_assessment.json` | INVALID or broken integrity → record rejected, stage partial |
| 10 | graph | valid records, repo | `graph.json` | no valid record → blocked; ingest error → failed |
| 11 | regression | graph (this campaign's executions) | `reports/WF/regression_events.json` | engine error → failed (analysis_failure) |
| 12 | root_cause | graph, failing executions | `reports/WF/investigation_<test>.json/.md` | no failure → skipped (with reason) |
| 13 | recommend | graph, changed files | `reports/WF/recommendations.json` | — |
| 14 | patch_propose | investigation reports, repo | `patches/P-*/` | no commit-level conclusion strong enough → skipped (each report's reason listed) |
| 15 | patch_validate | patch, repo, graph, runner | worktrees (removed), `runs/validation/`, `reports/WF/patch_validation.json`, patch audit | no approval → awaiting_approval; rejected/tests failed → failed; partly run → partial |
| 16 | workspace | everything above | `reports/WF/workspace_view.json` | always runs; it publishes blockers too |

A stage whose prerequisite did not complete is set to `blocked` with `blocked_by`; if the prerequisite was `skipped`, it is `skipped` with the reason carried over. A stage that raises is `failed` with a failure class and the function where it failed; nothing after it pretends to have run. `workflow reset --stage X` puts X and every later stage back to `not_started` after a fix; records and patches already written stay.

## Source of truth and derived data

```
runner ──► run dir (artifacts) ──► sealed record ──► campaign records/ + audit.jsonl     [truth]
                                         │
                                         ├─► validate + trust ──► reports/WF/evidence…  [derived]
                                         └─► ingest (valid only) ──► graph.json          [derived]
                                                                       │
                       risk, plan, regression, investigation, recommend, patch ◄┘
```

If the graph and the records disagree, the records win: `python -m ava_graph ops reconcile --campaign-root campaigns --graph graph.json --ingest` repairs the graph (Day 9).

## Synthetic and genuine data in one workspace

| Project | Data | What the workflow can do |
|---|---|---|
| `tinysoc-c`, `tinysoc-c-faults` | synthetic design, real processes, sealed records; labels in `labels/` (never read) | all 16 stages |
| `ibex-sample` (optional) | the Day 4 Ibex records (real Ibex traces with injected trace faults, no passing run) | project and objective; stops at revision (no repository here); its graph is queryable through `/api/graph` |

Evaluation labels and analysis inputs are kept apart: the generator writes `labels/` and no stage reads it (`tests/test_day10.py::test_ground_truth_labels_are_never_read`); the engine import guard (`intel/validation.engine_imports`) keeps analysis modules from importing the generator.
