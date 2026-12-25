# Day 17 public-bug results

33 bugs from the RTL-Repair benchmark set at commit `846e584`: 28 CirFix defects (seeded by the CirFix authors in small designs) and 5 real bugs from open-source FPGA projects (Ma et al., reduced by the RTL-Repair authors). Each bug's recorded I/O trace became a self-checking Icarus testbench; the case list was frozen (`public/cases.json`, commit `d640c45`) before any scored run. Raw records: `public/<mode>/*.json`; counts: `public/summary.json`.

## Counts

| Mode | Fixed | Fix came from | Wrong patch passed | Abstained | Region top-1 |
|---|---|---|---|---|---|
| history | 12 of 33 | baseline restore, all 12 | 0 | 21 | 26 |
| norestore | 0 | - | 0 | 33 | 26 |
| blind | 0 | - | 0 | 33 | 0 |
| lifted (probe) | 2 of 33 | catalogue edit | **2** | 7 (+22 no candidate or none passed) | 26 |

Of the 5 real FPGA bugs: history restored 2 (c4, d11); every other mode fixed none; in the lifted probe d11 got a wrong patch through validation.

## What this says

- **On someone else's bugs, every fix again came from the baseline.** 12 restores, 11 proven equivalent to the original by Yosys (what that check compares is below) and 1 (the async FIFO, c4) byte-identical where yosys gave no proof.
- **Without the baseline the engine never reached a repairable tier.** One trace test per design gives one failing test and no second view, so the rules stop at WEAK or MULTIPLE_PLAUSIBLE. That is the correct abstention for that evidence, and it means no repair was attempted.
- **Blind mode produced no RTL region at all** on any of the 33: the localiser's structural evidence (operation decode, unreset registers, objectives naming a module) does not exist for a single trace test.
- **The catalogue fits 2 of 33**, the two it can express in one edit (`first_counter_overflow/buggy_overflow`, `fsm_full/buggy_num`); with the gate lifted it found both, and Yosys proved both equivalent to the reference (see the note below on what that check compares).
- **Validation is weaker than "validated" suggests on thin tests.** With the gate lifted, 2 of the 4 catalogue patches that passed validation were not equal to the reference: `decoder_3_to_8/buggy_var` (a constant moved 8 -> 9) and the real bug `axis-frame-fifo/d11` (a reset value added). Both pass the one recorded trace. The evidence gate is what kept these from reaching review in the real modes.
- **What "equal to the original" means here.** It is `ava_graph/repair/equiv.py`: Yosys's equivalence check (`equiv_make`, `equiv_simple`, `equiv_induct`, registers matched by name) on the one module, then a bounded miter search (`sat -seq 30`) from all-zero registers when the proof does not close. As its docstring says, both copies start with every register at zero, so a fault that only changes what a register holds before its first write (a missing reset value) can read as equal. It is equivalence to the reference module under those conditions, not a proof that either module meets its specification.

## Per case

| Case | Source | One catalogue edit fixes it | history | norestore | blind | lifted (probe) |
|---|---|---|---|---|---|---|
| decoder_3_to_8 / wadden_buggy1 | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no patch passed |
| decoder_3_to_8 / wadden_buggy2 | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no patch passed |
| decoder_3_to_8 / buggy_num | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no patch passed |
| decoder_3_to_8 / buggy_var | CirFix (seeded) | no | fixed (restore) | abstained | abstained | wrong patch passed |
| decoder_3_to_8 / super_buggy | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no patch passed |
| first_counter_overflow / kgoliya_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | no patch passed |
| first_counter_overflow / wadden_buggy2 | CirFix (seeded) | no | abstained | abstained | abstained | no patch passed |
| first_counter_overflow / buggy_all | CirFix (seeded) | no | abstained | abstained | abstained | no patch passed |
| first_counter_overflow / buggy_counter | CirFix (seeded) | no | abstained | abstained | abstained | no patch passed |
| first_counter_overflow / buggy_overflow | CirFix (seeded) | yes | fixed (restore) | abstained | abstained | fixed (catalogue) |
| flip_flop / wadden_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | no candidate |
| flip_flop / wadden_buggy2 | CirFix (seeded) | no | abstained | abstained | abstained | no candidate |
| fsm_full / wadden_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| fsm_full / wadden_buggy2 | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| fsm_full / ssscrazy_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| fsm_full / ssscrazy_buggy2 | CirFix (seeded) | no | abstained | abstained | abstained | no patch passed |
| fsm_full / buggy_num | CirFix (seeded) | yes | fixed (restore) | abstained | abstained | fixed (catalogue) |
| fsm_full / buggy_var | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no patch passed |
| fsm_full / super_buggy | CirFix (seeded) | no | abstained | abstained | abstained | no patch passed |
| lshift_reg / wadden_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | no candidate |
| lshift_reg / wadden_buggy2 | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no candidate |
| lshift_reg / kgoliya_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| lshift_reg / buggy_num | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| lshift_reg / buggy_var | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| mux_4_1 / wadden_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | no candidate |
| mux_4_1 / wadden_buggy2 | CirFix (seeded) | no | abstained | abstained | abstained | no candidate |
| mux_4_1 / kgoliya_buggy1 | CirFix (seeded) | no | abstained | abstained | abstained | abstained |
| mux_4_1 / buggy_var | CirFix (seeded) | no | fixed (restore) | abstained | abstained | no candidate |
| axis-adapter-s3 / s3 | real bug, FPGA project | no | abstained | abstained | abstained | no patch passed |
| axis-async-fifo-c4 / c4 | real bug, FPGA project | no | fixed (restore) | abstained | abstained | no candidate |
| axis-frame-fifo-d11 / d11 | real bug, FPGA project | no | fixed (restore) | abstained | abstained | wrong patch passed |
| axis-frame-len-d13 / d13 | real bug, FPGA project | no | abstained | abstained | abstained | no candidate |
| axis-switch-d8 / d8 | real bug, FPGA project | no | abstained | abstained | abstained | no patch passed |

## Excluded (15 of 48)

| Case | Reason |
|---|---|
| decoder_3_to_8 / kgoliya_buggy1 | the bug is not caught by the trace (COMPILE_ERROR) |
| first_counter_overflow / wadden_buggy1 | the bug is not caught by the trace (PASS) |
| sdram_controller / wadden_buggy1 | no I/O-table testbench for this bug |
| sdram_controller / wadden_buggy2 | no I/O-table testbench for this bug |
| sdram_controller / kgoliya_buggy2 | no I/O-table testbench for this bug |
| sdram_controller / buggy_num | no I/O-table testbench for this bug |
| sdram_controller / buggy_v2 | no I/O-table testbench for this bug |
| sdram_controller / buggy_var | no I/O-table testbench for this bug |
| sdram_controller / buggy_githubbug | no I/O-table testbench for this bug |
| axi-lite-s1 / s1b | the original design does not pass the generated testbench (FAIL) |
| axi-lite-s1 / s1r | the original design does not pass the generated testbench (FAIL) |
| axi-stream-s2 / s2 | the original design does not pass the generated testbench (FAIL) |
| axis-fifo-d12 / d12 | the original design does not pass the generated testbench (FAIL) |
| axis-fifo-d4 / d4 | the original design does not pass the generated testbench (FAIL) |
| zipcpu-spi-c1-c3-d9 / * | 522k-row trace; beyond the generator's 5,000-row limit |
