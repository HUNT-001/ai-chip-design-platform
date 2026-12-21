# Day 14 implementation ownership

| Area | Files | Owner | Tests |
|---|---|---|---|
| Spec, states | `vcampaign/spec.py` | Day 14 | `test_spec_validation_*`, `test_vcd_values_and_campaign_states` |
| Planner | `vcampaign/planner.py` | Day 14 | `test_plan_is_a_dag_*` |
| Stage runner, drivers | `vcampaign/stages.py`, `vcampaign/drivers/*` | Day 14 | s01-s15, `test_real_tools_*` |
| Normalization | `vcampaign/normalize.py` | Day 14 | s07, s08, s14, real |
| Correlation | `vcampaign/correlate.py` | Day 14 | s02, s08, s10, s11, `test_correlation_rules_*` |
| Assessment | `vcampaign/assess.py` | Day 14 | every fixture test |
| Lifecycle | `vcampaign/orchestrate.py`, `__main__.py` | Day 14 | s05, s12, s15, tamper test |
| Graph | `schema.py` (additions), `vcampaign/graphx.py` | Day 14 | s01, API test |
| API / Forge view | `api.py` (4 ops), `vcampaign/forgeview.py` | Day 14 | `test_api_plans_reports_and_never_runs` |
| Scheduler, records, trust, VOE intake | unchanged | earlier days | existing suites |
