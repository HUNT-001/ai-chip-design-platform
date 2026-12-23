# Day 15 implementation ownership matrix

| Component | Owner | Files | Tests | Evidence | Blockers | Branch |
|---|---|---|---|---|---|---|
| RTL reader, revision diff | this thread | planning/rtl.py, revdiff.py | reader and diff tests (13) | unit fixtures; fault commits | macro-built instances are flagged, not expanded | feat/day15-risk-aware-planning |
| Knowledge model | this thread | planning/knowledge.py, phase15/catalog.json | 3 | - | no measured coverage anywhere | same |
| Impact | this thread | planning/impact.py | 6 | fault commits | - | same |
| Risk | this thread | planning/risk.py | 3 | - | not calibrated | same |
| Selection | this thread | planning/select.py (+ Day 8 optimize.select) | 8 | fault commits | - | same |
| Cache | this thread | planning/cache.py | 9 | real records in unit tests; real runs in eval | - | same |
| Engine | this thread | planning/engine.py (+ Day 14 orchestrate) | 8 | eval rounds | mid-stage cancel (Day 14 item 3) | same |
| Graph, API, Forge panel | this thread | planning/graph.py, service.py, api.py, schema.py | 5 | - | Forge UI repo | same |
| Explanation, CLI | this thread | planning/explain.py, __main__.py | 1 | sample page | - | same |
