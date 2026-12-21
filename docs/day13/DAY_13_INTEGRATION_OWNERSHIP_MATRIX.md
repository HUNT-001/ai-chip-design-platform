# Day 13 integration ownership matrix

| Workstream (brief) | Owns | Day 13 files | Session |
|---|---|---|---|
| AVA: orchestration, simulator execution | runner, lifecycle, timeouts | `ava_evidence/manifest.py`, `vcampaign/stages.py`, `eda/contract.py` | this thread |
| VOE: evidence, trust | validation, reproduction | `ava_evidence/repro.py`, `eda/contract.py: check_execution` | this thread |
| Graph | external execution relationships | `ava_graph/schema.py`, `eda/graph.py` | this thread |
| Forge | workflow visibility | none (service view `vcampaign status` reused) | after Codegeist |
| EDA research | tool capabilities, contracts | `EDA_TOOLCHAIN_RESEARCH.md`, `eda/fusesoc.py` | this thread |
| Security | process execution risks | `eda/config.py`, threat model | this thread |

One thread did all of it, so there were no conflicting schemas to reconcile.
