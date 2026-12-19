# Platform ablation study

> Scope: every ablation below ran on synthetic fixtures, apart from the graph-vs-SQL timings on the Ibex sample, which has no passing runs. This is a demo, not validation. There is no sandbox and no project isolation.

**Method.** A component is removed by taking away its **input** from the unchanged engine where possible: a copy of the graph with trust labels neutralised, or with reproduction edges removed. Otherwise an equivalent baseline is swapped in. No engine code was changed, so no unrelated behaviour moved. Each row names the experiment and raw file it comes from.

| | Configuration | How it was ablated | Effect measured | Verdict |
|---|---|---|---|---|
| A | Full platform | — | Regression F1 1.00; root-cause F1 1.00; 0 of 45 wrong confirmed causes (E4) | reference |
| B | Without the verification graph | Graph-free script on the same facts (`baselines_rca.py`) | Regression F1 1.00 / root-cause F1 0.97 for the best script, which is post hoc (E4) | **Graph unproven as a capability.** Its information can be read with flat queries. |
| C | Relational SQL instead of graph traversal | Same questions in SQLite (E3) | Identical answers. SQL is 1.3–9× slower per query on synthetic graphs, 0.8–1.0× on the Ibex sample, and 2.7× smaller and 16× faster to load | **Performance trade-off only.** Hybrid recommended. |
| D | Without provenance-aware reasoning | Engine on a graph with trust neutralised (E4) | Regression precision 1.00 → 0.92; root-cause precision 1.00 → 0.94. Every new error is a contradictory-evidence failure reported as a real cause | **Essential, measurable benefit.** |
| E | Without trust and integrity validation | Consumer that trusts the record's own outcome (E1) | Bad records accepted: 18% with the trust model, 91% without | **Essential.** |
| — | Without reproduction evidence | Engine on a graph with reproduction edges removed (E4) | F1 unchanged; the "confirmed" tier disappears (45 → 0 confirmations) | Changes the confidence tier, not the answer. Value lies in grading, not accuracy. |
| F | Without historical regression information | Selection strategy "historical" vs others (E6). Not separately ablated in the root-cause engine | History-only selection is the weakest strategy (recall 0.24 at 25% budget). Its contribution to the planner can't be separated without a code switch. | **Unproven.** History alone underperforms structure. |
| G | Without risk-weighted test selection | combined vs dependency at equal budget (E6) | Recall difference 0.00 at 25% and 50% budgets (10/10 seed ties) | **No measurable benefit at fixed budget.** It only helps when it can spend more (repeats, config changes). |
| H | Without evidence-aware root-cause analysis | careful vs careful_trust scripts (E4), and ablation D | +0.06 root-cause F1 for the script that reads trust labels | **Benefit**, shared with D |
| I | Without historical failure clustering | Not ablated. The fixture has 9 signatures, and no metric depends on clustering | — | **Unproven**: not exercised by any Day 11 metric |
| J | Without LLM-based explanation | n/a. No LLM is in the analysis path. A grep of `ava_graph/` and `ava_evidence/` found no model calls; reports are templated | — | **Not applicable** |

## What deserves to stay

| Status | Components |
|---|---|
| **Essential (measured)** | `ava_evidence` trust and integrity rules; evidence-gated tiers in the investigation engine; isolated patch validation against a control (rejected 12/12 bad patches, E7) |
| **Measurable but narrow** | repeat scheduling for intermittent tests and configuration-aware selection (one scenario class each, E6); seed-aware root cause (the engine's only edge over the best script, E4) |
| **Overlapping** | risk-weighted, recommendation, combined and dependency selection give the same picks at fixed budget; the regression engine and a trust-aware script give the same answers |
| **Unproven** | the graph as a capability (vs SQL), historical clustering, adaptive campaign rules, history-based selection |
| **Adds complexity without shown benefit (on this fixture)** | the combined planner over dependency selection at fixed budget; the graph store as the durable store (4× memory, 16× load time) |

## Caveat

All of this is on a fixture written by the engine's author. An ablation that shows "no benefit" here may show benefit on real histories, where commits touch many files and module dependencies exist. The fixture graphs have 0 module-dependency edges. Treat "unproven" as "not yet tested where it could matter", not as "useless".
