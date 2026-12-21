# Autonomous debugging improvements, Day 12

> Scope: E7's synthetic patch set (seeds 601–606). Patches are reverts by construction.

**Decision: no change to the patch workflow on Day 12.** E7 rejected 12/12 bad patches against an unpatched control, including one that fixed the target and broke another module. The workflow already keeps the ten items the brief lists: source revision, failure reference, hypothesis, patch, diff, affected modules, targeted tests, broader regression tests, real validation outputs, and a final status with limitations. Patches are never merged automatically, and nothing runs outside the existing process limits.

**The real gap is the test set, not the code.** Every proposed fix in E7 is a revert, so "patch correctness" is correct by construction. The failure mode Day 9B named as most important, a patch that passes every known test but is wrong (an overfitting patch), is not in the set. Building it is Day 13 item 3. Until then no claim about patch generation is made.

**Re-evaluation.** E7 re-run on the branch with the manifest command: identical results (`DAY_12_REGRESSION_TEST_REPORT.md`).
