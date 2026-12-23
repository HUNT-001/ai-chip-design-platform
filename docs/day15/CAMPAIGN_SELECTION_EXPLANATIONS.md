# Campaign selection explanations

Each catalog test gets one decision record in `plan.decisions[]`:

```json
{"test": "t_fifo_sim", "decision": "excluded", "mandatory": false, "rules": ["X1"],
 "reasons": [{"rule": "X1", "meaning": "...", "detail": "it reaches no affected module ...", "facts": {}}],
 "input_facts": {"modules": {"mc_fifo": {"basis": "declared", "band": "unaffected"}}, "objectives": [],
                 "risk": null, "cost": {"seconds": 1.2, "basis": "median of 3 recorded run(s)"},
                 "tools": ["verilator"], "history": {"runs": 3, "fails": 0, "flaky": false}},
 "alternatives_considered": [], "evidence_refs": []}
```

Per-scenario decision tables from the real evaluation are in `raw/day15_eval.json` (`scenarios.SNN.day15.decisions`) and summarised in `DAY_15_FAULT_INJECTION_RESULTS.md`. The engineer-facing page for any plan is `python -m ava_graph.planning explain --plan <dir>` (or API `vplan_explain`).
