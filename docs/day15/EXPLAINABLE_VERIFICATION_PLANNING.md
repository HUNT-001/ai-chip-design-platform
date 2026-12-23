# Explainable verification planning

`ava_graph/planning/explain.py` renders one Markdown page per plan, copying every number from the plan, impact and risk documents (nothing is recomputed, so the page cannot disagree with the data):

1. baseline and target revisions, plan status; 2. detected changes (file, category, classes); 3. affected modules by band with reason and confidence; 4. affected objectives with exposure and selected tests; 5. risk per module with every factor and its kind; 6. mandatory tests with rule and detail; 7. optional tests; 8. excluded tests with rule, reason and alternatives considered; 9. runtime estimates (labelled estimates); 10. tool availability; 11. gaps; 12. uncertainty and assumptions, coverage semantics, expected risk reduction (heuristic); 13. expansion triggers; 14. after execution: stop condition, measured wall and tool time, rounds, reuse, objective status.

Each selection or exclusion carries: decision rule, input facts, evidence references, policy constraint, alternatives considered, and why an alternative was not taken (redundancy names the tests that already reach the same pairs).

No confidence percentages are produced. The only ratio shown (expected risk reduction) is labelled as the share of risk points with a non-inferred selected test.

Access: CLI `python -m ava_graph.planning explain --plan <dir>`, API `vplan_explain`. A sample page for a real fault scenario is `samples/S04_explain.md`.
