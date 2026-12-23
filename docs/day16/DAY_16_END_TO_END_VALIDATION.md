# Day 16 end-to-end validation

One complete, reproducible diagnosis-to-approval run, on real tools.

## As a test

`tests/test_day16_repair.py::test_real_tools_closed_loop` (skipped when the EDA tools are missing): builds a scratch repo, injects a fault, runs a real Day 14 campaign, then triage -> correlation -> localization -> RERUN_IDENTICAL and REVERT_REGION experiments -> RESTORE_REGION candidate -> screen -> isolated validation through the Day 15 planner with a control run -> assessment (VOE VALIDATED, REQUIRES_HUMAN_REVIEW) -> engineer approval through `assess.decide` -> graph queries q5 and q10. Passes on this machine.

## As an evaluation scenario (S03)

```
python scripts/day16_eval.py --work /tmp/d16A --out docs/day16/raw --only S03 --force
```

Recorded in `raw/S03.json`; graph export and the ten queries in `raw/graph_queries_S03.json` (196 edges, 5 failures, 9 hypotheses).

1. Fault campaign: 4 failing tests (ALU cocotb, sim, formal, top random).
2. Triage: all DESIGN; correlation: two groups.
3. Diagnosis: region `phase15/rtl/mc_alu.sv:15` (SLTU case item), CONFIRMED after rerun reproduced and the region restore fixed every failing test; restoring the decoy region left them failing.
4. Candidate RP-2ed7ba43053e: RESTORE_REGION, 2 changed lines, diff sha256 `3bf1bd16...84f0f5`, audit log 3 entries, chain verified.
5. Validation in worktree branch `ava-patch/v-rp-2ed7ba43053e-7f0c09` (refs checked unchanged): Verilator lint ok, Yosys synth of `mc_alu` ok; Day 15 plan selected and ran 5 tests (`t_alu_cocotb`, `t_alu_formal`, `t_alu_sim`, `t_top_random_iv`, `t_top_smoke`), objectives MET, stop OBJECTIVES_MET; control run on the unpatched revision reproduced the 3 ALU failures; comparison: 3 fixed, 0 newly failing; formal `t_alu_formal` executed and passed; evaluation-only full regression: all 12 tests pass.
6. Outcome PATCH_VALIDATED_FOR_REVIEW, state REQUIRES_HUMAN_REVIEW. Nothing merged or pushed (`merged: false`, `pushed: false` in `validation.json`).

Approval in the eval is not recorded: the harness never approves. The approval path is exercised by the test above and by `test_lifecycle_system_cannot_approve_and_tampering_is_caught` and `test_validation_needs_a_named_engineer`.
