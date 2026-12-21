# Day 11 findings reconciliation

> Scope: every Day 11 result is from synthetic fixtures, apart from E3's timing on the Ibex sample graph. Nothing here is hardware- or simulator-validated. No Verilator, Spike, Vivado or FPGA run happened on Day 12.

## How I checked

1. **Raw files are the ones the run wrote.** All seven `docs/day11/raw/*.json` match the sha256 values in `raw/manifest.json`. The one recorded edit after the run (a path in `e9_perf.json`) is listed in the manifest.
2. **Scripts exist and run.** Every command in the manifest maps to a module in `research/day11/`.
3. **Re-runs on main (`6dbbf5b`).** E1 re-run with the manifest command: the summary is identical to the committed raw file. Timings of the analysis ops at 8k executions were re-measured on this machine (`DAY_12_BEFORE_AFTER_BENCHMARKS.md`).
4. **Re-runs on main and the Day 12 branch.** E1, E2 and E6 were re-run on main; E2, E4, E6 and E7 on the branch, with the manifest commands, to check reproducibility and that answers did not change (`DAY_12_REGRESSION_TEST_REPORT.md`).
5. **Not re-run.** E3 (graph vs SQLite, 27 min) and the Ibex part of E9 need `sample_graph.json.gz`, which is not in this environment. Day 12 changes neither the graph store nor the SQL baseline.

## Classification

| # | Day 11 conclusion | Verdict | Basis |
|---|---|---|---|
| 1 | Tampered, deleted, contradictory or damaged records are caught every time | Supported with limitations | E1 reproduced exactly. 13 attack types, synthetic records, one stand-in tool. |
| 2 | Without the trust model 91% of bad records are accepted, with it 18% | Experimentally supported | E1 reproduced exactly (100/110 vs 20/110). |
| 3 | A fabricated human attestation reaches VERIFIED (10/10) | Experimentally supported | Reproduced. Fixed on Day 12. |
| 4 | A same-program "independent" run reaches VERIFIED (10/10) | Experimentally supported | Reproduced. Fixed on Day 12. |
| 5 | A commit missing from the repository stays SUPPORTED | Experimentally supported | Reproduced. Fixed on Day 12 when the repository is given. |
| 6 | 0 false rejections of VERIFIED controls | **Inconclusive: the control was invalid** | The control's "independent" run was the same program (`gen.py`) under the name `spike`, which is attack 4. Any fix for 4 rejects it. Day 12 adds a valid control (a second program). |
| 7 | A failing run rewritten to pass and resealed is accepted as SUPPORTED | Supported (documented limit) | Listed in the VOE report but left out of the execution report's "three weaknesses". A seal is a checksum, not a signature; only a re-run catches it. Unchanged on Day 12. |
| 8 | 0 of 45 confirmed root causes wrong; engine abstains on contradictory or unprovenanced failures | Supported with limitations | Synthetic fixture, every method near ceiling, one module per fault commit. Re-run on the branch: identical counts. |
| 9 | Without trust labels the engine names a wrong cause on all 25 contradictory failures | Experimentally supported | `engine_trust_neutral`: 15 + 10 false positives, all at the strongly-supported tier. |
| 10 | Reproductions change confidence, not answers | Experimentally supported | `engine_no_repro`: same TP/TN, the confirmed tier drops 45 → 0. |
| 11 | The engine beats a trust-aware script by little (F1 1.00 vs 0.97) | Supported with limitations | The 0.97 baseline was added after the run and is labelled post hoc. |
| 12 | 12/12 bad patches rejected against an unpatched control | Supported with limitations | Patches are reverts by construction; no overfitting patch exists in the set. |
| 13 | Structure-aware selection: recall 0.77 at 25% of run-all's cost | Supported with limitations | Synthetic histories. E6 is not exactly reproducible: costs come from measured durations, so a main re-run gives 0.771 and run_all 0.275 (Day 11: 0.772, 0.296). |
| 14 | The combined planner and risk weighting add nothing at a fixed budget | Experimentally supported | A tie with dependency-only selection on 10/10 seeds. |
| 15 | The campaign lifecycle handled 35/35 fault cases | Supported with limitations | Instant stand-in runner; no real simulator. Re-run on the branch: identical. |
| 16 | Analysis doesn't scale: `plan_campaign` 8.6 s at 32k executions | Experimentally supported | Re-measured at 8k on this machine: 2.1 s median before Day 12. |
| 17 | The graph is 1.3–9× faster per query; SQLite is 2.7× smaller and 16× faster to load | Supported with limitations (not reproduced here) | Raw file intact; the Ibex sample graph isn't available in this environment. |
| 18 | The graph, historical information, clustering and adaptive rules add measurable value | Not experimentally evaluated | The fixture has 0 dependency edges and one module per fault commit. |
| 19 | Anything about real RTL bugs | Not experimentally evaluated | Needs Verilator and Spike on my laptop (round 3, #217 round). |

No Day 11 conclusion was contradicted outright. Two corrections change how Day 11 reads: the VERIFIED control was not independent (row 6), and a fourth accepted forgery (row 7) belongs next to the three holes.

**Also found while re-running.** Two Day 11 experiments are not exactly reproducible: E6's budgets come from measured durations, and E2's plans list equal-priority mandatory tests in a different order from run to run. Neither changes a Day 11 conclusion, but both weaken "re-running reproduces every count exactly" in the Day 11 execution report, which holds for E1, E4 and E7 only. Day 13 items 2 and 5.
