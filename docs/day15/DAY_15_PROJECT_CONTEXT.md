# Day 15 project context

- Repository: HUNT-001/ai-chip-design-platform, branch `feat/day15-risk-aware-planning` (local) from `main` a7800cf.
- New package: `ava_graph/planning/` (rtl, revdiff, knowledge, impact, risk, select, cache, engine, explain, graph, service, CLI). Schema and API extended (`ava_graph/schema.py`, `ava_graph/api.py`).
- New fixture: `phase15/` minicore (6 RTL modules and a shared header), 7 self-checking testbenches, 3 formal harnesses, 1 cocotb test, and `phase15/catalog.json` (11 objectives, 12 tests, policy).
- Evaluation: `scripts/day15_eval.py` builds a scratch git repository with one commit per injected fault and runs real tools through the Day 14 orchestrator.
- Rules kept: one issue per PR, red test first (commit 59344c6), "Refs #N", HUNT-001 author, no AI attribution, no push or merge without approval, VOE scripts untouched, forbidden paths unstaged.
- Out of scope here: Ibex/Spike rounds (laptop), #217 RTL-bug round, Forge UI repository (the panel document is served by the API).
