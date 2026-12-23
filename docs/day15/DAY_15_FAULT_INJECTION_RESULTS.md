# Day 15 fault-injection results

Protocol: `DAY_15_EVALUATION_PROTOCOL.md` (written before the runs). Command: `python scripts/day15_eval.py --work /tmp/d15eval --out docs/day15/raw`. Raw: `raw/day15_eval.json` (all runs), `raw/day15_impact.json`, `raw/day15_post.json` (S14 keys, S11 through the engine, benign change B01).

Tools (all real): Verilator 5.020, Icarus Verilog 12.0, Yosys 0.33 with yosys-smtbmc, Z3 4.8.12, cocotb 1.9.2. Every fault commit is a real git commit in a scratch repository; every outcome below comes from a sealed Day 14 record.

## Baseline

Full regression at the baseline commit, three times: 12 of 12 tests pass every time; wall time 31.0, 27.2, 28.0 s (median 28.0 s) with 3 workers.

## Ground truth and detection (S01-S10)

| Fault | Tests failing in the full regression | Day 15 selected | Day 15 caught it | Day 8 selected | Day 8 caught it | Adaptive run stop |
|---|---|---|---|---|---|---|
| S01 ALU SLTU signed | alu sim, alu formal, alu cocotb, top random (Verilator) | 5 | yes | 6 | yes | MANDATORY_OBJECTIVE_FAILED |
| S02 top overrides new ALU parameter | top random (Icarus), top random (Verilator) | 10 | yes | 6 | yes | MANDATORY_OBJECTIVE_FAILED |
| S03 FIFO hides last entry | fifo sim, fifo formal, top random x2 | 8 | yes | 5 | yes | MANDATORY_OBJECTIVE_FAILED |
| S04 ERR not sticky | ctrl sim, ctrl formal, top smoke | 4 | yes | 5 | yes | MANDATORY_OBJECTIVE_FAILED |
| S05 FIFO count not reset | fifo formal, top random (Icarus) | 4 | yes | 5 | yes | MANDATORY_OBJECTIVE_FAILED |
| S06 SLL 4 bits | alu x3, top random x2 | 5 | yes | 6 | yes | MANDATORY_OBJECTIVE_FAILED |
| S07 reset released after one edge | rst sim only | 4 | yes | 4 | yes | MANDATORY_OBJECTIVE_FAILED |
| S08 register 0 writable | regfile sim, top smoke, top random x2 | 3 | yes | 4 | yes | MANDATORY_OBJECTIVE_FAILED |
| S09 macro-built rst_sync + release fault | rst sim only | 10 | yes | 9 | yes | MANDATORY_OBJECTIVE_FAILED |
| S10 header moves SUB | alu x3, top smoke, top random x2 | 7 | yes | 8 | yes | MANDATORY_OBJECTIVE_FAILED |

- Fault detection recall: Day 15 selection 10/10, Day 15 adaptive run 10/10, Day 8 10/10 (after the link fix below), full regression 10/10. Missed regressions compared with full regression: 0.
- False successes (OBJECTIVES_MET on a faulty commit): 0 of 10.
- Mandatory compliance: every mandatory test in every plan ran (adaptive runs settled all scheduled tests).
- Failing tests not selected (detection still held): t_top_random_vl in S01, S03, S06, S08, S10. The selector takes one test per independence group for a critical objective, and both top random tests share a testbench, so it picked the cheaper Icarus variant (30 programs). In S01 only the Verilator variant (60 programs) failed; in S03, S06, S08 and S10 both failed. Each time other selected tests caught the fault, and expansion rule E1 added the Verilator variant in the next round.
- Expectations met as stated: S01, S03, S04, S06, S07, S08, S10. S02: as stated (alu unit tests pass; only top tests fail). S05: as stated: Verilator tests pass (2-state), Icarus top test and the FIFO formal check fail, and Day 14 reports a `TESTBENCH_DISAGREEMENT` on `mc_top.random`. S09: the fault was caught, but not for the stated reason: mc_top is itself edited, so it is direct and the opaque-module rule did not mark it unknown; t_rst_sim was mandatory through M5.
- One conflict also appeared in S01 (Icarus passed, Verilator failed the same check).

### Day 8 baseline: a gap found and fixed

The first evaluation run (before the fix) gave Day 8 an empty selection for S01 to S04: every test "not affected". Cause: Day 14 records cite repository files with `base: repo`, and `ingest.git.link_sources` only linked `_src/` copies, so the Day 8 rule R1 never saw which files a Day 14 run read. Fixed with a red test first (commits 9dccea8, then the fix); after it, 60 source artifacts link to git files with 0 mismatches and Day 8 catches all 10 faults.

## Change impact (S01-S10, tool-free)

| Metric | Value |
|---|---|
| Direct-impact precision | 0.80 (12 of 15 predicted direct modules were edited or use a macro the commit changed) |
| Direct-impact recall | 1.0 |
| Transitive impact | mc_top indirect in all 8 faults where it was not edited |
| Uncertainty rate (unknown band) | 0.0 |
| Affected modules wrongly excluded | 0 |
| Runtime (diff + model + impact + risk) | median 0.021 s, max 0.022 s |

False positives: mc_alu and mc_ctrl in S09, mc_ctrl in S10 (they use other macros of the edited header; the reader treats any user of a changed header as direct). The S10 truth label first listed mc_ctrl and was corrected to the stated definition. Change classes and the risk of each faulty module are in `raw/day15_impact.json`; S05's removed reset line matched no class (unclassified, low confidence) and scored highest, as missing information is meant to.

## Planner-level cases (S11-S18)

| Case | Result |
|---|---|
| S11 ALU tests lose their mappings | Day 15 selected only top smoke and top random (Icarus), both of which pass on S01, so the selection **did not detect** the fault. It was not silent: the plan lists mc.alu.arith and mc.alu.formal as unresolved, the impact lists "no test verifies it" gaps, and the engine (fed S01's measured outcomes) stops at UNRESOLVED_OBJECTIVES, not success. |
| S12 no history | same selection as with history; M3 (no history) on every module; estimates from catalog hints, labelled |
| S13 fabricated history | t_fifo_sim gains a historical link but is excluded as redundant (X2); the mandatory set is unchanged; detection unchanged |
| S14 outdated / tampered cache | t_alu_sim's key differs between the baseline and S01 (only `repo_files.phase15/rtl/mc_alu.sv` differs), so the baseline entry is never used at S01; the S01 lookup reuses S01's own failing result. A tampered cached sim.log is rejected (integrity BROKEN) |
| S15 conflicting outcomes (S05) | Day 14 conflict recorded; the adaptive run stops at MANDATORY_OBJECTIVE_FAILED; never OBJECTIVES_MET |
| S16 budget 1 s | BLOCKED; all mandatory tests kept; the cut is shown, not applied |
| S17 interrupted after round 1 (S04, real run) | INTERRUPTED with t_top_random_vl pending; the resumed run ran only that test; settled results unchanged |
| S18 yosys missing | BLOCKED: t_alu_formal is mandatory; the three formal tests listed as unavailable |

## Benign change (B01, real run)

Two comment edits and one XOR rewritten as an equivalent expression: the full regression passes 12/12 (27.9 s wall, 67.8 s tool time); Day 15 selected 5 tests, ran them in one round, and stopped at OBJECTIVES_MET in 14.2 s wall (27.3 s tool time).
