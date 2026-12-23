# Day 16 threats to validity

- **Size.** 19 scenarios, one small design (`phase15/`, seven RTL files). Counts like 11/11 top-1 say the method works on these faults, nothing about a rate on other designs.
- **Synthetic faults only.** Every fault is a one- or two-line edit I wrote. No historical bug, no public-project bug. Ibex and the #217 RTL round need the laptop.
- **Baseline makes it easy.** All but S11 and S19 have a passing baseline commit. Region restore against a baseline is close to a direct test of the answer; most strong diagnoses rely on it.
- **Catalogue overlap.** The single-edit catalogue (`repair.single_edits`) is generic but includes the operator classes I injected (signed/unsigned, slice width, operator swaps). S19's validated single edit is therefore weak evidence that the search generalizes.
- **Same author for faults and engine.** I wrote both. The scorer reads the fault diff only after the run, and the engine gets no scenario labels, but my choice of faults may still suit the engine.
- **No held-out split.** Rules and thresholds (MARGIN = 2, tier rules) were tuned during the trial runs on the same scenario set before the final run.
- **One bug found by the evaluation (S10)** was fixed and only S10 rerun. The fix removes a rule that could only turn a verdict into INCONCLUSIVE; I checked that no other scenario's triage used it (only S17 is INCONCLUSIVE, by rule T7), but the other 18 records are from the code before that commit.
- **Score is ordinal.** Hypothesis points are an uncalibrated sum; tiers grade evidence. No probability claim.
- **Validation is "tested conditions".** A candidate for review passed its plan, its control comparison and, for the evaluation only, the full regression of this design. That is not proof of correctness.
- **Timing.** Wall-clock on one 4-core cloud machine with two eval processes in parallel. Times are indicative only.
- **Flaky case.** S17 is a cocotb test that fails on its first run by design (marker file). Real intermittent failures have other shapes.
