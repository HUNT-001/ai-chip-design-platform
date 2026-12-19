# Patch validation experiments (E7)

> Scope: synthetic design, injected faults and a Python stand-in simulator. A demo, not validation. VALIDATED_IN_AVAILABLE_ENVIRONMENT here is a simulation result on a stand-in, not hardware or tool sign-off. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

## Injected bad patches (2 per history, 12 in total)

| Patch | What it does | Status | Expected |
|---|---|---|---|
| fix_plus_decode_break | Restores the faulty module **and** changes decode to `a ^ 1` | TESTS_FAILED 6/6. The broader run caught the new decode failures against the control. | Not validated ✔ |
| comment_only | Adds a comment to the faulty module, with no functional change | TESTS_FAILED 6/6. The targeted test still fails. | Not validated ✔ |

**Injected patches validated: 0/12** (95% CI 0–0.24). A patch that fixes the original test but breaks another one was rejected every time, as the brief requires.

## Genuine proposals (24)

24/24 validated and 24/24 correct, with no incorrect patch validated. See `AUTONOMOUS_DEBUGGING_EVALUATION.md` for why this is expected by construction.

## What is not shown

- **An overfitting patch**: one that passes every test the platform knows but is semantically wrong. This needs a fault whose test set is incomplete. Day 9B's literature note (RTL-Repair: 9 of 12 repairs passed the testbench, only 2 matched ground truth) says this is the failure mode that matters, and Day 11 has no dataset that exercises it. It needs DS3 (RTL-Repair) or HWE-Bench on Verilator.
- **Elaboration on a real front end.** The stand-in front end is `holdout.elaborate`; Verilator and Icarus are not installed here.
- **Side effects outside the test set.** Validation can only compare the tests the graph knows.

## Commands

Re-run with `python -m research.day11.exp_patch --out DIR --seeds 601-606`. Each row of `raw/e7_patch.json` records the fault, the investigation tier, the patch's correctness against truth, and the validation status, time and new failures.
