# Day 16 implementation ownership matrix

| Workstream | Files permitted to change | Depends on | Acceptance | Evidence |
|---|---|---|---|---|
| Triage and correlation | `repair/triage.py`, `repair/correlate.py`, `repair/evidence.py` | Day 13, 14, 15 | categories never call a tool failure a design defect; groups keep every record | `test_triage_*`, `test_correlation_*`, scenarios S09, S10 |
| Localization and root cause | `repair/localize.py`, `repair/rootcause.py`, `repair/experiments.py`, `repair/sandbox.py` | Day 7 tiers, Day 15 rtl | confirmed only after intervention and reproduction | `test_confirmed_needs_an_intervention_and_a_reproduction`, S01-S07 |
| Guarded repair | `repair/repair.py` | Day 7 patch | no patch below strongly supported; static checks | `test_weak_diagnosis_gets_no_patch`, `test_static_check_*`, S11, S15 |
| Validation, VOE, approval | `repair/validate.py`, `repair/assess.py` | Day 15 engine, ava_evidence | a candidate breaking another test is rejected; approval needs a named engineer and clean VOE | `test_compare_*`, `test_lifecycle_*`, S13, S14 |
| Graph, API, CLI | `repair/graph.py`, `repair/service.py`, `repair/__main__.py`, `schema.py`, `api.py` | store, api | ten graph queries; no API op runs anything | `test_api_*`, `test_real_tools_closed_loop` |
| Evaluation | `scripts/day16_eval.py`, `docs/day16/` | all of the above | expectations fixed before runs | `raw/` |

All rows owned by this session for Day 16.
