# Product architecture recommendations

1. **Lead with the evidence and trust layer.** It is the one capability with a measured, integration-level effect (E1, E4 ablation), and Day 12 closed its known false-VERIFIED paths.
2. **Keep one process and one trust authority.** Day 12's trust fixes reached VOE, the graph and the CLI through one module. Splitting trust per component would have meant three fixes.
3. **Treat the graph as a fast in-memory index over durable records.** That is what it already is in practice. Revisit SQLite as the durable store once real histories exist (ADR-012-4).
4. **Make dependency-only selection the default.** Keep the combined planner and risk weighting as options, not as headline features.
5. **Don't describe patch generation as autonomous debugging** until an overfitting-patch case and real bugs are in the evaluation.
6. **Next evidence before next feature.** Round 3, the #217 round and the adapter into the Day 11 harness come before any new analysis capability.
