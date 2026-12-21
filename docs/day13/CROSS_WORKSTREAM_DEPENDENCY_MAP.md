# Cross-workstream dependency map

```
ava_evidence.manifest (records, isolation, run)  ◄── every tool execution
        ▲
vcampaign.stages (kinds, commands) ◄── eda.config (checks) ◄── vcampaign.spec
        ▲
vcampaign.normalize (per-check results) ◄── eda.classify ◄── eda.contract (execution results)
        ▲                                                         ▲
vcampaign.graphx (campaign ingest) ◄─────────── eda.executions ───┘
        ▲                                            │
ava_graph.schema (kinds) ◄── eda.graph (lifecycle props, RESULT_HAS_COUNTEREXAMPLE, traces)
eda.fusesoc ──► spec (top, sources, defines) ──► vcampaign
VOE (ava_evidence.validate) ◄── eda.contract, ingest
Forge: vcampaign.forgeview (status) — the Forge repo is not changed
```

Schema owners: records `ava_evidence`; stage kinds `vcampaign.stages`; execution results `eda.contract`; graph kinds `ava_graph.schema`. A change to one goes with its tests in the same PR.
