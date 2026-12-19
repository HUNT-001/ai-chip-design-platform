# Statistical validity review

> Scope: reviews results from synthetic fixtures and an Ibex sample with no passing runs. They are a demo, not validation. There is no sandbox and no project isolation.

## Review of each reported result

| Result | Sample | Check | Issue found | How it is reported |
|---|---|---|---|---|
| E1 false VERIFIED 20/180 | 10 chains × 18 attacks | Determinism | All 10 chains gave the same state for every attack, so the effective sample is one outcome per attack type. | Reported per attack type. The binomial intervals in the raw file are flagged as overstated. |
| E2 35/35 correct | 7 cases × 5 reps | Determinism | Same pattern as E1 | "Each case behaved as expected every time" |
| E3 latency ratios | 150 timings per side per question, 2 generator seeds | Spread, order effects | Sides alternate order. p10/p90 overlap for b1/b2 on the Ibex sample. | Ratio with p10/p90 for both sides. A ratio near 1 with overlapping spreads is called a tie. |
| E4 engine F1 1.00 | 25 histories, 460 failing runs, about 4,950 rows | Ceiling, leakage, selection | **Ceiling effect.** Same-author generator. Leakage scan clean (0 markers), import guard clean. | "1.00 on this fixture", not an accuracy estimate. The 95% upper bound on the confirmed-wrong rate is 0.08 (0/45). |
| E4 engine vs baselines | Paired, 15 + 10 histories | Pairing, multiple comparisons | Every pairwise difference is a full sweep (all histories one way) or a full tie, so correcting for multiple comparisons can't change any conclusion. | Mean paired F1 difference, bootstrap 95% CI, exact sign test |
| E4 post-hoc baseline | Same histories | Post hoc | Written after seeing the first results | Separate file, labelled post hoc everywhere it appears |
| E6 recall at budget | 10 seeds × 8 detectable scenarios | Clustering, determinism | Scenarios share a history within a seed, so seeds are the unit. Scenario outcomes barely vary across seeds, because only the mutation changes. | Bootstrap over seeds. Ties reported as ties, and "p = 0.002" glossed as "same result 10 times" |
| E7 24/24 correct | 24 faults, 6 histories | Construct | Correct by construction for revert patches | Reported as a construction property. The 12/12 bad-patch rejection is the informative part. |
| E9 latencies | 21 reps per op | Cross-session comparison | Day 9 numbers came from another session, 11–39% slower | Shown side by side and attributed to machine load, not code |

## Leakage, selection and overfitting checks

- **Dataset leakage.** Truth is written to separate files. The engine and the baselines run as subprocesses given only the graph and opaque ids. The graph scan for class names and truth words found nothing in 25/25 histories, and `engine_imports()` returned [].
- **Selection bias and cherry-picking.** All seeds in each range are reported. Smoke seeds (9001–9906) are excluded by rule, not by result.
- **Overfitted thresholds.** The engines have no tuned thresholds; the tiers are rules. The Day 8 planner's cost scale is fixed. Day 11 changed no parameter.
- **Unreported failed experiments.** Two harness bugs were found in smoke runs and fixed before the final runs: a `seal()` call that crashed on a malformed field, and a wrong edge-id key in the ablation code. No final run failed, and all 7 experiments exited 0.
- **Missing baselines.** Signature-matching, module-dependency and historical-correlation root-cause baselines were not built (see `ROOT_CAUSE_EVALUATION.md`). Proprietary EDA baselines can't be accessed.
- **Inappropriate metrics.** Accuracy is never used on imbalanced rows (about 12 positives in 198). Precision, recall, F1 and the false positive rate are used instead.

## Separating what can be said

| Kind | Statements |
|---|---|
| **Observed** | The counts and timings in each report. |
| **Statistical** | Engine > every pre-registered baseline on regression and root-cause F1 in 25/25 histories. Combined = dependency selection at a fixed budget in 10/10 seeds. The graph store answered faster than SQLite on every question at every synthetic size (ratio 1.28–9.1), and by 1.5× or more on b3, b4 and b5 everywhere, the Ibex sample included. |
| **Engineering interpretation** | The trust labels carry most of the analysis value. The graph is an index, not a capability. Per-request recompute does not scale past about 10k executions. |
| **Hypotheses needing real data** | Evidence gating reduces wrong confirmations on real bugs. Seed-aware analysis matters on real intermittent failures. Structure-aware selection holds up when real modules depend on each other. |
