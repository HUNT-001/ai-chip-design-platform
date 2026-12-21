# Confidence calibration report

> Scope: E4 raw results (`docs/day11/raw/e4_rca.json`), 15 fresh and 10 out-of-distribution synthetic histories.

**Brier score and ECE are not used.** The engine's confidence is a category (confirmed, strongly supported, weak, insufficient evidence), not a probability, so neither metric applies without inventing numbers for the tiers. And with 0 engine errors there is no miscalibration to detect: every tier would score perfectly.

**Precision per tier (computed from the raw file):**

| Method | Confirmed | Strongly supported | Insufficient evidence (abstain) |
|---|---|---|---|
| Engine | 45/45 correct | 361/361 correct | 54 abstentions, all correct |
| Engine without trust labels | 45/45 | 361/386 (0.935): 25 false positives | 29 |
| Careful + trust script | none issued | 331/381 (0.869) | 79, of which 25 missed a real cause |

**Reading.** On this fixture the tiers are ordered as they should be, and the strongly-supported tier is the one that degrades when trust labels go. That is the only calibration signal available. Real calibration needs labelled real failures with errors in them: the #217 round and at least 20 real holdout bugs (Day 13).
