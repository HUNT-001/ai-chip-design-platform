# Day 15 end-to-end validation

## Real tools, through every layer

`tests/test_day15_planning_realtools.py` (skips without tools; passed here) and every fault scenario of `scripts/day15_eval.py` run this chain:

1. A git commit changes RTL (scratch repository).
2. `service.plan_change` reads both revisions: diff, knowledge model, impact, risk, selection (plan READY).
3. `engine.create` / `approve` (named engineer) / `execute`.
4. Round 1: cache lookups, then one Day 14 campaign (`vcampaign.orchestrate`: Day 8 scheduler, sealed records, VOE intake, normalisation, conflicts) with real Verilator, Icarus, Yosys/SMT and cocotb runs.
5. Failures trigger E1; round 2 runs the added tests as a second Day 14 campaign.
6. Results stored in the cache; the same plan run again is answered from the cache after VOE re-validation.
7. Report, audit log and planning page written (`samples/S04_explain.md`, `samples/S04_run_report.json`; the audit log stays with the run, as `*.jsonl` is ignored by the repository).

Observed on S04 (real): round 1 ran t_ctrl_formal, t_ctrl_sim, t_top_random_iv, t_top_smoke (Day 14 campaign CP-562183c46bb5); the three failures triggered E1, which added t_top_random_vl; round 2 ran it (CP-239ec225ac67); stop MANDATORY_OBJECTIVE_FAILED; mc.ctrl.fsm and mc.ctrl.illegal VIOLATED.

## API path (no tools needed)

`test_api_plans_approves_and_reports_but_never_runs`: `vplan_create` on two commits, `vplan_status` (audit chain ok), refused approval by an unnamed actor, approval by a named engineer, `vplan_explain`; no run operation exists.

## Graph path

`test_graph_holds_the_plan_decisions_with_their_basis`: model and plan exported; `plan_trace` returns every selected and excluded test with its rules, objectives and module links (with strength); COMMIT_MODIFIES_MODULE points at the edited module.

## Not validated end to end

The Forge UI itself (separate repository). The Ibex/Spike flow (laptop).
