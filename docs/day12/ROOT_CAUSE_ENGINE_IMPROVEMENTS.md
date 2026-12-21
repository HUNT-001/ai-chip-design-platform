# Root-cause engine improvements, Day 12

> Scope: E4's synthetic fixture (25 histories, 11 event types). No real bugs.

**Decision: no change to the root-cause logic on Day 12.** Day 11 gives no error to fix: the engine made 0 wrong root-cause calls in 25 histories (F1 1.00), and every method sits near the ceiling on this fixture. Changing ranking, signature normalisation or dependency reasoning now would be tuning without a measurement that could show it helped or hurt.

**What Day 11 did show, and what follows from it:**

| Finding | What it means | Action |
|---|---|---|
| Without trust labels the engine names a wrong cause on all 25 contradictory failures | The engine's edge comes from evidence gating, not ranking | Keep the gate; the Day 12 trust fixes make the labels it reads more honest |
| Reproductions move answers between tiers, not between right and wrong | "Confirmed means reproduced" holds | None |
| A trust-aware script reaches F1 0.97 | The fixture can't separate good from adequate | Build a harder fixture (Day 13) |
| Top-K localisation and dependency paths can't be measured | Every fault commit touches one module; 0 dependency edges | Day 13: multi-file commits and dependency edges in `intel.holdout` |

**Hypothesis tiers.** The engine already separates confirmed, strongly supported, weak and insufficient evidence, and a hypothesis is confirmed only with a matching reproduction, not by score. Day 12 leaves that rule as it is.

**Re-evaluation.** E4 re-run on the branch with the manifest command gives identical counts (`DAY_12_REGRESSION_TEST_REPORT.md`): the history cache didn't change any answer.
