# Day 17 implementation backlog

Ordered by what the Day 16 evidence says blocks most.

1. **Multi-region interventions.** S08 (top overrides an ALU parameter) and S12 (two defects) stay WEAK or MULTIPLE_PLAUSIBLE because every experiment and candidate restores one region. Add paired restores for the top two regions when single restores each fix part of the failing set. Acceptance: S08 and S12 reach a validated two-region candidate or an explicit "two causes" diagnosis.
2. **Real bugs.** Run the loop on Ibex (RVFI round 3) and the #217 RTL bug on the laptop, with Spike. No Day 16 number covers a real defect.
3. **Day 13 VOE should judge a record at its own commit.** Day 13 hashes against the checkout it is given; Day 16 now ignores its INVALID for triage (commit 9102b20). Fix at the source: check sources at the record's revision.
4. **Baseline-RTL/current-testbench experiment.** Ran once (S09). It needs a stored baseline RTL diff; make the planner compute it from git when the record has a baseline commit.
5. **Evidence reuse in validation.** Validation runs with `use_cache=False`. Allow Day 15 reuse when the reuse key proves the inputs are identical; saves roughly the control-run cost (8-30 s per candidate here).
6. **Forge panel.** The backend payload (`service.forge_panel`, API ops `repair_case`, `repair_candidate`, `repair_decision`) exists; the Forge UI does not show it yet. That change belongs in the Forge repository.
7. **Coverage in the comparison.** `BASELINE_VS_PATCH_COMPARISON` reports test outcomes only; add coverage bins where Verilator coverage is on.
8. **A held-out fault set.** Write 10+ new faults by a different method (mutation tool, or someone else) before any further rule tuning, and report on those separately.
9. **Calibration.** Only once 8 exists: check whether the tiers mean the same thing on held-out faults.
10. **Model-backed repair, only if a model is actually available.** Keep the same request contract and guards; record the model and prompt hash. Until then the engine stays deterministic and says so.
