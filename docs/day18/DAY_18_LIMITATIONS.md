# Day 18 limitations

What the Day 18 readiness run measured, and the limits on how far it reaches. The raw record is `docs/day18/raw/mutation/mutation.json`. To rerun it: `python -m ava_graph.readiness mutate --repo . --catalog phase18/catalog.json --out <dir> --per-module 6 --seed 18`. The first two lines below need only `mutation.generate` and `mutation.sample`, which run no tool.

## The mutation score is from a sample: 30 of 363 mutants

- `mutation.generate` produced 363 mutants of the minicore RTL: mc_ctrl 129, mc_fifo 117, mc_alu 58, mc_regfile 47, mc_rst_sync 12. mc_top gets none, because neither generator has an edit that applies to it.
- `mutation.sample` took 6 per module, stratified by operator, with seed 18: 30 mutants, 6 from each of the five modules.
- Of the 30, 3 invalid mutants failed lint or every build, 27 were killed, and 0 survived. The score of 1.0 is 27 / (27 + 0).
- The other 333 mutants never ran. Nothing here bounds how many of them would survive. With 0 of 27 surviving, a 95% upper bound on the sampled survival rate is about 11% (rule of three, 3/27). That bound holds only for mutants drawn the same way from the same pool.

## The mutants come from the generators the rest of the platform uses

- All 363 come from two existing generators: `repair.mutate` (Day 17; 263 generated, 20 sampled) and `repair.single_edits` (Day 16; 100 generated, 10 sampled). No new mutation code was written for Day 18.
- Day 17's held-out bugs came from `repair.mutate` on the same `phase15/rtl` (`scripts/day17_heldout.py`). Day 16's repair search proposes its candidates from `repair.single_edits` (`repair.py:489`). `repair/mutate.py`'s own docstring says Day 16's faults and that catalogue "were written by the same hand and share classes".
- So the score measures the tests against the platform's own fault model: operator, constant, negation, operand and signal swaps, dropped statements, case-body swaps, slice, index and reset edits. A fault outside those classes was not sampled. Examples are a missing pipeline stage, a protocol or timing error, a wrong state encoding across modules, or a multi-site change.
- The 11 operators in the sample: constant 5, operator 4, negation_add 4, negation_drop 4, concat_swap 3, signal_substitute 3, case_body_swap 2, operand_swap 2, enum_compare 1, ternary_swap 1, index 1.

## The fixture has one author

- minicore (`phase15/rtl`), its testbenches (`phase15/sim`, `phase15/cocotb`), its formal properties (`phase15/formal`), the catalog, the requirements and both policies (`phase15/`, `phase18/`) all have the same author: every commit touching them is by one person.
- The tests that killed the mutants were written by the person who wrote the design. A test writer who knows the design tends to probe where they expect bugs, and that is also where this fault model edits. A killed mutant here is evidence about this test set on this design, not about tests written independently, nor about any other design.
- No third-party RTL or third-party test was used on Day 18. The Ibex work (`validation/ibex`, #217) is separate and has not run an RTL-bug round.

## Other limits

- Three mutants were classified invalid and excluded, so they count neither as killed nor as survived.
- The run used one machine and one tool set (Verilator 5.020 2024-01-01, Debian 5.020-1, plus the Icarus, Yosys and z3 versions named in each campaign record). Reproducibility across machines was not a gate (`policy.json` 1.0.0).
- REQ-TOP-02 (throughput) is unmapped. Under policy 1.0.0 the run still reached READY_FOR_ENGINEERING_REVIEW. Policy 1.1.0 makes that INCOMPLETE (#255, `TRACEABILITY_COMPLETENESS_POLICY.md`).
