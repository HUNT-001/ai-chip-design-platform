# Risk model calibration and limitations

**Status: not calibrated.** Scores are prioritisation heuristics.

Why: calibration needs held-out, labelled regressions with enough of them to fit and test a mapping from score to defect probability. This repository has the 10 injected faults of the Day 15 evaluation and the two Day 14 ALU campaigns. Using the evaluation faults to set weights would leak the test set into the model, so the weights were fixed before the evaluation ran and were not changed after it.

What the evaluation does report (`DAY_15_FAULT_INJECTION_RESULTS.md`): the risk level of the module that carried each fault, so a reader can see whether faulty modules ranked high. With 10 faults this is a sanity check, not a calibration.

Limitations:
- Change classes come from line patterns and structure; a pattern can match a line for the wrong reason (it is listed in the evidence so a reviewer can see it).
- Statistical factors are counts over small histories, not rates.
- Missing data adds points by design, so a new design with no history ranks everything at least medium.
- The output carries `calibration.status` so no consumer can read the score as a probability.
