# Root-cause evaluation (E4)

> Scope: synthetic histories, injected faults, a stand-in simulator and a same-author generator. This is a demo, not validation. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

**Commands and data.** Same as `REGRESSION_DETECTION_EVALUATION.md`. Each history has 17–21 failing runs to explain (281 fresh, 179 OOD). The truth expects a commit (12–16 per history), the environment (3), or an abstention (2–3: contradictory evidence and missing provenance). Truth labels were hidden from every method, which ran in separate processes on the graph alone.

## Results, fresh split (15 histories, 281 failing runs; OOD figures in brackets)

| Method | F1 | Precision | Recall | Wrong "confirmed" causes |
|---|---|---|---|---|
| **engine** | **1.00** (1.00) | 1.00 | 1.00 | **0 of 26** confirmed (0 of 19) |
| engine, trust neutralised | 0.97 (0.97) | 0.94 | 1.00 | 0 of 26 |
| engine, reproductions removed | 1.00 (1.00) | 1.00 | 1.00 | n/a: nothing reaches "confirmed" |
| naive: blame the failing run's commit | 0.84 (0.83) | 0.72 | 1.00 | n/a |
| careful: diff against the last passing run | 0.84 (0.83) | 0.76 | 0.93 | n/a |
| careful + trust labels | 0.90 (0.90) | 0.87 | 0.93 | n/a |
| careful + trust + RTL-file check (**post hoc**) | **0.97** (0.97) | **1.00** | 0.94 | n/a |

Paired by history: the engine was ahead of every baseline on all 15 fresh and all 10 OOD histories (p ≤ 0.002 each). The margins were +0.16 F1 over naive, +0.10 over careful + trust, and **+0.03 over the post-hoc baseline**.

## Where each method goes wrong

| Method | Errors |
|---|---|
| engine | none |
| engine, trust neutralised | names a cause for the contradictory-evidence failure (15/15 histories) instead of abstaining |
| naive | blames a commit for tool, config, seed and contradictory failures; never abstains |
| careful + trust | blames the README-only commit that landed with a tool or config change; abstains on seed-dependent faults |
| post hoc | **only** seed-dependent faults: the last passing run is at the same commit under another seed, so it abstains |

## Localisation metrics the brief asked for

- **Exact module / top-K.** The engine returns one cause (a commit, or an environment). Every fault commit touches one module, apart from the "multiple" class, which touches two. Exact module localisation is therefore equal to commit accuracy (1.00), and top-K adds nothing. A real top-K test needs multi-file commits.
- **Hypothesis precision.** All 248 decisive answers were right, and all 33 abstentions were correct (fresh split; OOD 158 and 21).
- **Contradicting evidence.** The engine abstained on every contradictory record (15/15 fresh, 10/10 OOD). Without trust labels it did not.
- **Incorrect confirmed-cause rate.** 0 of 45 confirmed causes across both splits (95% CI 0–0.08).
- **Investigation time.** The engine took about 0.5 s per history (17–21 failures plus about 18 campaign comparisons), the baseline scripts about 0.09 s. Neither figure says anything about an engineer's time.

## Honest reading

- **What holds up.** The engine's evidence gating works as designed. It never confirms a wrong cause, and it abstains when the evidence is contradictory or the provenance is missing. The tiering is the part a simple script doesn't have.
- **What doesn't.** "The engine localises root causes better than conventional analysis" is supported only weakly. A post-hoc script with trust labels and an RTL-file check reaches F1 0.97 with perfect precision. The engine's measurable edge is the seed-dependent class: it reasons about seeds, and the script doesn't.
- **What can't be concluded.** Anything about real bugs. The engine scores 1.0 on all 25 histories, a ceiling, which is what you'd expect when one person wrote both the faults and the rules. Day 9B's DS2/DS3 holdouts (HWE-Bench, RTL-Repair) are the test that matters.

## Not performed

The simple failure-signature matching, module-dependency, historical-correlation and graph-reasoning baselines from the brief were not built separately. The fixture's graph has no prior cause labels for signatures to match against, and its graphs carry no module-dependency edges (0 MODULE_DEPENDS_ON_MODULE edges), so those baselines would reduce to the scripts above. They need a real history (DS4) to be meaningful.
