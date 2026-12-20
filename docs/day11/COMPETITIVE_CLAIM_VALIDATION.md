# Competitive claim validation

> Scope: every measurement behind this file is synthetic. The one Ibex sample has no passing runs. This is a demo, not validation. There is no sandbox and no project isolation. No proprietary EDA product was benchmarked or accessed.

**Method.** Each claim from Day 9B (`TECHNICAL_DIFFERENTIATION_REPORT.md`, `PRODUCT_POSITIONING.md`) is checked against a Day 11 measurement, with a fair practical baseline: what an engineer or a short script with the same data would do. Proprietary tools (Synopsys, Siemens EDA, Cadence) can't be benchmarked here legitimately, so no claim about them is made.

| Day 9B claim | Baseline compared | Day 11 evidence | Verdict |
|---|---|---|---|
| Results trace to exact revision, configuration, tool and evidence | Plain run logs and exit codes | E1: tampering, deletion, contradiction and structural damage caught 10/10 each. A consumer of plain outcomes accepts 91% of bad records; the trust model accepts 18%. | **Supported** (synthetic records) |
| Trust accounts for incomplete, invalid and contradictory evidence | Exit-code trust | E1 as above. E4: abstains on all contradictory and missing-provenance failures. | **Supported, with two holes.** A fabricated human attestation, and a "different tool" that is the same program, both reach VERIFIED. A non-existent commit stays SUPPORTED. |
| Root-cause hypotheses are weighed against supporting and contradicting evidence | naive, careful, careful+trust and post-hoc scripts on the same graph | E4: engine F1 1.00, 0 wrong confirmed causes. The best script reaches 0.97 with precision 1.00. | **Weakened.** The gating is real, but a short script that reads the same trust labels gets almost all of the accuracy. The engine's measurable edge is seed-dependent faults. |
| Failures trace through modules, tests, commits and history (graph) | SQLite with the same facts | E3: identical answers for all six questions, at similar code size | **Supported as a data model, unproven as a differentiator** |
| Graph queries are faster | SQLite, all join columns indexed | E3: 1.3–9× faster on synthetic graphs; 0.8–1.0× on the Ibex sample for one-hop and evidence trace; 2.7× larger and 16× slower to load | **Partly supported.** Faster in memory, costlier to hold. |
| Test selection uses history and structure to save cost | run-all, random, dependency, history | E6: structure-aware selection finds the fault at 25% of run-all's cost (recall 0.77 against 0.30 for truncated run-all) | **Supported** for structure-aware selection |
| The combined planner beats simpler selection | dependency-only | E6: tie at 25% and 50% budgets (10/10 seeds). It wins only when it may spend 2.5× more. | **Weakened** |
| Fixes are validated independently against a control | Accepting any patch whose target test passes | E7: 12/12 injected bad patches rejected, including a fix that also breaks decode | **Supported** (synthetic) |
| Fixes are found autonomously | none | E7: 24/24 correct, but only because the proposer reverts the culprit commit on one-line faults | **Unproven.** Correct by construction. |
| The whole decision process can be audited | none | E2: audit chains intact in 135/135 campaigns (100 in E6, 35 in E2). The chain is unsigned and its head is stored beside the data (Day 7 S6). | **Supported as tamper-evident**, not tamper-proof |
| It orchestrates verification | dvsim and vendor managers (from documentation only, not run) | E2: lifecycle is correct under faults, scheduler overhead 1.5 ms per run. There is no farm integration and no real simulator here. | **Unproven for real use** |
| "AI chip design platform" | — | No LLM in the analysis path. No design generation. | **Not supported as a product claim.** Day 9B already said so. |

## Updated position

Day 11 strengthens Day 9B's recommendation: the defensible value is an **evidence and orchestration layer beside existing verification tools**. That layer is the trust model, evidence-gated conclusions and validation against a control. It is not a replacement for any simulator, debugger or regression manager. Day 11 also shows that the analysis engines above that layer add less over simple scripts than Days 6–8 suggested, once the scripts get the same trust labels.

Claims to stop making until real data exists:
- that the engine localises root causes better than conventional analysis
- that the planner beats dependency selection at a fixed budget
- that the graph is a capability rather than a fast index
- any comparison with Synopsys, Siemens EDA or Cadence products
