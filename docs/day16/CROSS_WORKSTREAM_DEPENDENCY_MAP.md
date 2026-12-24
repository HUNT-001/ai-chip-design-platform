# Cross-workstream dependency map (Day 16)

```
Day 13 eda (error classes, executions) ----\
Day 14 vcampaign (records, normalize, correlate, orchestrate) --> repair/triage, evidence, sandbox
Day 15 planning (knowledge, rtl, revdiff, service, engine)   --> repair/triage, localize, validate
Day 7 intel/patch (check_diff, isolate, audit log)           --> repair/repair, sandbox, validate, assess
Day 6/7 intel/investigate (tiers, confirmation rule)         --> repair/rootcause
ava_evidence (manifest digests, trust)                       --> repair/assess (VOE)
schema/store (graph)                                         --> repair/graph
api                                                          <-- repair (three ops)
```

No Day 16 change edits Day 6, 7, 13, 14 or 15 modules; the only shared files changed are `ava_graph/schema.py` (new kinds appended), `ava_graph/api.py` (three ops appended) and `tests/test_cli_encoding_invariant.py` (two script entries).
