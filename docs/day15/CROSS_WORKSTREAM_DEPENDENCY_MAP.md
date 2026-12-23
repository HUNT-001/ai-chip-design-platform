# Cross-workstream dependency map (Day 15)

```
phase15/catalog.json ─┐
RTL at two revisions ─┼─> planning.revdiff ─> planning.impact ─> planning.risk ─┐
history.jsonl ────────┘          (rtl)        (knowledge)        (+Day 8 risk D8) │
                                                                                  v
                              campaign.optimize.select (Day 8) <── planning.select
                                                                                  │ plan (approved)
                                                                                  v
planning.cache <── ava_evidence.trust (VOE) ── planning.engine ──> vcampaign.orchestrate (Day 14)
                                                     │                 └─> campaign.scheduler (Day 8)
                                                     v
                                  planning.graph ──> GraphStore / schema;  api vplan_* ──> Forge
```
Integration requirements: Day 14 spec format unchanged; Day 8 `select` semantics unchanged; schema additions only.
