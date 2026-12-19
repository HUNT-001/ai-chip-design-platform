# Regression detection evaluation (E4)

> Scope: synthetic tinysoc histories with injected faults and a Python stand-in simulator, built by the same author as the engine. This is a demo, not validation. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

**Command.** `python -m research.day11.exp_rca --out docs/day11/raw --fresh 301-315 --ood 401-410`, then `python -m research.day11.exp_rca_posthoc --raw docs/day11/raw`. Raw output is in `raw/e4_rca.json` and `raw/e4_posthoc_baseline.json`.

**Data.** 25 histories: 15 fresh-seed and 10 out-of-distribution (OOD, a fault model the engine never saw). Each history has 11 events, one per class: regression, benign_refactor, docs_only, tool_change, config_change, seed_dependent, multiple, unrelated_module, dependent_module, missing_provenance, contradictory. That gives about 198 (base, new, test) rows per history and 11–13 true regressions. The leakage scan found 0 truth markers in all 25 graphs, and no engine module imports the generator.

## Results (pooled rows; precision and recall with 95% Wilson intervals)

| Method | Fresh F1 | Fresh precision | Fresh recall | OOD F1 | False positives (fresh) |
|---|---|---|---|---|---|
| **engine** | **1.00** | 1.00 | 1.00 | 1.00 | 0 |
| engine, trust neutralised (ablation) | 0.96 | 0.92 | 1.00 | 0.96 | 15, all contradictory-evidence rows |
| engine, reproductions removed (ablation) | 1.00 | 1.00 | 1.00 | 1.00 | 0 |
| naive script | 0.82 | 0.69 | 1.00 | 0.81 | 78 |
| careful script | 0.91 | 0.84 | 1.00 | 0.91 | 33 |
| careful + trust labels | 0.95 | 0.91 | 1.00 | 0.95 | 18 (missing_provenance) |
| careful + trust + RTL-file check (**post hoc**) | **1.00** | 1.00 | 1.00 | 1.00 | 0 |

Paired by history (fresh, 15 histories): engine − naive = +0.18 F1, engine − careful = +0.09, and engine − careful_trust = +0.05. The engine was ahead on every history, with sign test p = 0.0001 for each. Engine − post-hoc baseline = 0.00, a tie on all 25 histories.

Every method has recall 1.00. The differences are all false positives, and here is where each script's come from:

- **naive**: flags tool changes, config changes, seed-dependent flips, contradictory evidence and missing provenance as regressions.
- **careful**: drops the environment changes, but still trusts records whose evidence is contradictory or incomplete.
- **careful + trust**: trusts the trust labels, but counts a README-only commit as a source change.
- **post-hoc**: also requires the commit to touch an RTL file. That leaves nothing.

## What this shows

- On this fixture, regression detection is a solved problem for a **190-line script** (`research/day11/baselines_rca.py`) that uses the trust labels the platform already records and checks whether a commit touched RTL. The engine adds nothing measurable over that script.
- The trust labels carry the value. Removing them costs the engine 0.04 F1, and adding them to a script gains it 0.04. That is evidence for the `ava_evidence` layer, not for the regression engine's own logic.
- Reproductions don't affect detection. They only change which answers reach the "confirmed" tier (see the root-cause report).
- The OOD split changed nothing, because the engine reasons about commits, tools, configuration and trust, not about the faulty expression. So it is not a strong test of generalisation.

## Metrics not computed, and why

- **Time to detection.** Everything is offline batch analysis, so there is no detection clock. Detection happens at the first campaign that contains the failing run, for every method alike.
- **Multiple concurrent regressions.** The "multiple" class has two modules broken by one commit. Separate concurrent commits are not generated.
- **Intermittent failures.** The seed_dependent class is the only intermittent case: a fault visible under some seeds only.
- **Real regressions.** No real passing baseline exists, because the Ibex sample has 0 passes. This waits on round 3.
