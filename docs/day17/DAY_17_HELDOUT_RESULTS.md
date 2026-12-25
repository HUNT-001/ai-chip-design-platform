# Day 17 held-out results

12 mutants of the phase15 design, made by operators the repair catalogue does not contain and frozen (`heldout/manifest.json`, commit `297e55a`) before any engine run. Real tools throughout: Verilator 5.020, Icarus 12.0, cocotb 1.9.2, Yosys 0.33 with yosys-smtbmc, Z3. Raw records: `heldout/<mode>/H-*.json`; counts: `heldout/summary.json`.

## Counts

| Mode | Fixed | Fix came from | Wrong patch passed | Abstained | Region top-1 |
|---|---|---|---|---|---|
| history (Day 16 as it was) | 4 of 12 | baseline restore, all 4 | 0 | 8 | 8 |
| norestore | 0 | - | 0 | 11 (+1 no patch passed) | 8 |
| blind | 0 | - | 0 | 11 (+1 no patch passed) | 3 |
| lifted (probe) | 0 | - | 0 | 6 (+6 no patch passed) | 8 |

"Fixed" means validated for review and proven equivalent to the original module by Yosys's equivalence check (`ava_graph/repair/equiv.py`: registers matched by name, both copies started with every register at zero, so a fault that only changes a register's value before its first write can read as equal; see `DAY_17_PUBLIC_BUG_RESULTS.md`). Region top-1 counts mutants whose changed line is inside the top-ranked RTL region.

## What this says

- **Day 16's numbers were on faults that suited the engine.** With everything Day 16 had (baseline, region-revert experiments, restore), the engine fixed 4 of 12 held-out faults, against 9 of 11 of its own design faults. In every case the failing tests split into 2 to 5 groups of one test each. The 8 abstentions then had three causes:
  - two-line case-body swaps (H-5a6bceccf2, H-9e614c3184): two regions changed, so restoring either alone fixes only part, which is Day 16's one-region limit (as in S08 and S12);
  - no region hypothesis at all, only a module (H-799e183864 and H-2aee245cf0 change the FIFO reset condition, H-c63dfcd6fd deletes a statement): the localiser found no region for the changed line;
  - three controller mutants with the right region on top (H-0c419c9c47, H-94dd81f3a7, H-e9d021b5fd), where the controller's formal proof passed beside the failing simulation and the region revert did not clear every group, so the rules kept the cause WEAK.
- **Every fix was the baseline's own text.** All 4 are `baseline_restore`. Take restore and region revert away and no case reaches a repairable tier on an RTL region except H-f189a81430, where the catalogue had nothing that passed.
- **The catalogue cannot write these fixes, by construction, and it did not pretend to.** With the evidence gate lifted, 6 cases got catalogue candidates; none passed validation. On this design the 12-test regression (with formal proofs) caught every wrong catalogue edit.
- **Without a baseline, localisation mostly fails.** Blind mode put the changed line in the top region for 3 of 12 (all ALU mutants, where the failing operation decodes to one case item); for 9 there was no RTL region hypothesis at all.
- **One wrong strong diagnosis.** H-0c419c9c47 (the controller reads its own ready output instead of the valid input) made Icarus pass and Verilator fail the same random top test. In the norestore and blind runs the engine read that as simulators disagreeing and ranked TOOLCHAIN at strongly_supported. The fault is in the RTL, so the label is wrong; the simulators most likely resolve the feedback the mutant creates differently, which I did not confirm. No patch followed.
- **Hangs.** The first (discarded) walk met a mutant that sends the controller to ERR; every testbench hung until its timeout. Day 16 triage would file that under infrastructure. It was counted, not scored.

## Per mutant

Rank in brackets: where the changed line sits among the RTL region hypotheses.

| Mutant | Operator | Change | history | norestore | blind | lifted (probe) |
|---|---|---|---|---|---|---|
| H-799e183864 | signal_substitute | `mc_fifo.sv:31` 'rst_ni' -> 'pop' | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) |
| H-0c419c9c47 | signal_substitute | `mc_ctrl.sv:51` 'cmd_valid_i' -> 'cmd_ready_o' | abstained (top-1) | abstained (top-1) | abstained (not top-3) | abstained (top-1) |
| H-94dd81f3a7 | enum_compare | `mc_ctrl.sv:71` compare against ERR instead of EXEC | abstained (top-1) | abstained (top-1) | abstained (not top-3) | abstained (top-1) |
| H-f189a81430 | concat_swap | `mc_alu.sv:15` '{31'b0, (a_i < b_i)}' -> '{(a_i < b_i), 31'b0}' | fixed (restore) (top-1) | no patch passed (top-1) | no patch passed (top-1) | no patch passed (top-1) |
| H-9e614c3184 | case_body_swap | `mc_alu.sv:15` swap the bodies of '`MC_OP_SLTU:' and '`MC_OP_SLL:' | abstained (top-1) | abstained (top-1) | abstained (top-1) | no patch passed (top-1) |
| H-c63dfcd6fd | statement_delete | `mc_ctrl.sv:71` delete 'if (state_q == EXEC) res_q <= alu_y_i;' | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) |
| H-2aee245cf0 | negation_add | `mc_fifo.sv:31` negate the whole condition | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) |
| H-e9d021b5fd | statement_delete | `mc_ctrl.sv:70` delete 'if (state_q == IDLE && cmd_valid_i) cmd_q <= cmd_i;' | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) | abstained (not top-3) |
| H-7c03c115d3 | operand_swap | `mc_fifo.sv:42` 'count - 1'b1' -> '1'b1 - count' | fixed (restore) (top-1) | abstained (top-1) | abstained (not top-3) | no patch passed (top-1) |
| H-1fb9dd01df | term_drop | `mc_fifo.sv:41` drop '&& !pop' | fixed (restore) (top-1) | abstained (top-1) | abstained (not top-3) | no patch passed (top-1) |
| H-28a1b6d6a1 | negation_drop | `mc_regfile.sv:19` drop '!' | fixed (restore) (top-1) | abstained (top-1) | abstained (not top-3) | no patch passed (top-1) |
| H-5a6bceccf2 | case_body_swap | `mc_alu.sv:10` swap the bodies of '`MC_OP_ADD:' and '`MC_OP_SUB:' | abstained (top-1) | abstained (top-1) | abstained (top-1) | no patch passed (top-1) |
