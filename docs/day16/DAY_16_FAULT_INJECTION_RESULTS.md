# Day 16 fault-injection results

19 scenarios, all synthetic faults on the `phase15/` design, all run on real tools (Verilator 5.020, Icarus 12.0, cocotb 1.9.2, Yosys 0.33 with yosys-smtbmc, Z3 4.8.12). Expected outcomes were written in `scripts/day16_eval.py` (`SCENARIOS[*].expect`) before any run. Raw per-scenario records: `raw/S01.json` ... `raw/S19.json`; aggregate: `raw/metrics.json`, `raw/summary.json`.

Result: **19 of 19 met their written expectation.** S10 met it only after a triage fix found by this run (below).

| # | Scenario | Spec item | Triage | Diagnosis | Repair outcome | Met |
|---|---|---|---|---|---|---|
| S01 | busy flag inverted | 1 logic | DESIGN | CONFIRMED x2 | validated for review | yes |
| S02 | SUB adds, plus decoy edit | 2 arithmetic | DESIGN | CONFIRMED x4 | validated for review, decoy untouched | yes |
| S03 | SLTU compares signed, plus decoy | 3 signedness | DESIGN | CONFIRMED x2 | validated for review, decoy untouched | yes |
| S04 | SLL uses 4 shift bits, plus decoy | 3 width | DESIGN | CONFIRMED x3 | validated for review, decoy untouched | yes |
| S05 | error state not sticky | 4 FSM | DESIGN | CONFIRMED x3 | validated for review | yes |
| S06 | FIFO count not reset (Icarus X, Verilator 2-state passes) | 5 reset | DESIGN | CONFIRMED x2 | validated for review | yes |
| S07 | FIFO hides last entry | 6 protocol | DESIGN | CONFIRMED x4 | validated for review | yes |
| S08 | top overrides a new ALU parameter | 7 dependent modules | DESIGN | WEAK x2 | INSUFFICIENT_EVIDENCE_FOR_REPAIR | yes |
| S09 | SV golden for SLTU made signed, RTL unchanged | 8 testbench | VERIFICATION | STRONGLY_SUPPORTED (testbench) | NO_RTL_REPAIR | yes |
| S10 | syntax error in rst_sync | 9 infrastructure | INFRASTRUCTURE (compilation) | NOT_APPLICABLE | none | yes (after fix) |
| S11 | register 0 writable, no passing baseline | 10 insufficient evidence | DESIGN | WEAK x3 | INSUFFICIENT_EVIDENCE_FOR_REPAIR | yes |
| S12 | SUB and AND both broken | 11 multiple causes | DESIGN | CONFIRMED (top_smoke group), MULTIPLE_PLAUSIBLE, WEAK x2 | one candidate PATCH_REJECTED, rest insufficient | yes |
| S13 | engineer diff: SLL fixed to 3 bits, still wrong | 12 compiles but fails | DESIGN | CONFIRMED | engineer diff PATCH_REJECTED | yes |
| S14 | engineer diff fixes SLTU, breaks SUB | 13 fix one, break another | DESIGN | CONFIRMED | engineer diff PATCH_REJECTED (newly failing) | yes |
| S15 | engineer diff also edits an unrelated file | 15 unrelated files | DESIGN | CONFIRMED | REJECTED_BY_STATIC_CHECK | yes |
| S16 | SLL fault fixed then reintroduced | 16 reappears | DESIGN, regression REAPPEARED | CONFIRMED x3 | validated for review | yes |
| S17 | test fails once, passes on rerun | 17 not reproducible | INCONCLUSIVE | STRONGLY_SUPPORTED (testbench/reference) | NO_RTL_REPAIR | yes |
| S18 | FIFO fault, yosys-smtbmc withheld in validation | 14 incomplete evidence, 18 needs formal | DESIGN | CONFIRMED x4 | PATCH_VALIDATION_INCOMPLETE | yes |
| S19 | pre-existing SLTU defect, no baseline | (extra) single-edit search | DESIGN | STRONGLY_SUPPORTED x2 | 1 of 4 single edits validated for review | yes |

Spec items 14 and 18 are both covered by S18: validation could not run the formal test, so the evidence is incomplete and the outcome is INCOMPLETE, not VALIDATED.

## Notes on the cases that are not a clean "fix found"

- **S08**: restoring the ALU region makes the top tests pass, but the ALU formal proof passes on its own (independent engine). The defect is the interaction (the top overrides the parameter), so the system cannot say which side is "the" cause and stays WEAK. That is the correct abstention for a one-region engine; a two-region intervention is Day 17 work.
- **S12**: the top-level smoke test only exercises SUB, so its group is correctly CONFIRMED on the SUB region. The candidate for it is rejected because the Day 15 plan pulls in the ALU tests, where AND is still broken. No candidate was claimed to fix both.
- **S17**: the single failure did not reproduce, so triage is INCONCLUSIVE and no RTL repair is attempted. The STRONGLY_SUPPORTED hypothesis is "testbench/reference", from rule T7 (the exhaustive ALU proof passes on the same RTL bytes). That is a reasonable lead, not a finding about the flaky test.
- **S19**: there is no passing baseline, so region restore is impossible; the single-edit catalogue produced 4 candidates, one validated. The catalogue contains the operator class I injected, see `DAY_16_THREATS_TO_VALIDITY.md`.

## Bug found by the run (S10)

The first run of S10 triaged all four compile failures INCONCLUSIVE and then confirmed and "repaired" the group. Two causes:

1. Day 13's VOE view hashes sources against the checkout it is given, so a campaign recorded at another commit reads as `artifact_modified`. Triage treated that as invalid evidence. Fix: only a broken record digest or Day 14's own INVALID/CONTRADICTORY verdict makes evidence invalid; the Day 13 view becomes an uncertainty note (commit 9102b20).
2. `rootcause.apply_experiment` re-tiered with `group_ok=True`, so an experiment could promote an all-INCONCLUSIVE group. Fix: the report carries `group_ok` (same commit).

Red tests first: `test_failed_build_is_infrastructure_even_when_day13_compares_sources_to_another_checkout`, `test_an_inconclusive_group_stays_unresolved_after_an_experiment` (commit 8cc2a8e). After the fix, S10 was rerun alone; S17 (the only other INCONCLUSIVE triage) was checked and did not depend on the removed rule.

## Cost

Wall time per scenario: median 163 s, min 30 s (S10), max 267 s (S16); 2,873 s total over two processes. Experiments run: 47 identical reruns, 60 region restores, 3 independent-engine runs, 1 baseline-RTL/current-testbench run, 1 reseed. Per-scenario diagnose / experiments / repair seconds are in `raw/metrics.json` (`times_s`).
