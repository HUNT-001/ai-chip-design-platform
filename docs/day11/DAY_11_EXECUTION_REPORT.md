# Day 11 execution report

> Scope: every result below comes from synthetic fixtures, apart from E3's timing on the Ibex sample graph (real Ibex/Spike traces with injected trace faults, 0 passing runs). This is a demonstration, not validation. There is no sandbox and no project isolation. Nothing in Day 11 is hardware-validated. The Atlassian app is unchanged.

**What was done.** Release candidate `main` 0849ff11 was re-verified. The methodology was written and committed (`c7e22673`) before the final runs. A 7-experiment harness (`research/day11/`) was built and run on fresh seeds, plus one post-hoc baseline. 27 reports are in `docs/day11/`. All of it is on the local branch `research/day11-evaluation`; nothing was pushed, filed or published, and no frozen path was touched.

## Final presentation

**1. Strongest three experimentally supported capabilities**
1. **Evidence integrity.** Tampered, deleted, contradictory or structurally damaged records were caught every time (13 attack types × 10 chains). Without the trust model, 91% of bad records are accepted; with it, 18% (E1).
2. **Evidence-gated conclusions.** 0 of 45 confirmed root causes were wrong. The engine abstained on every contradictory or unprovenanced failure. With the trust labels removed, the same engine named a wrong cause on all 25 contradictory failures (E4).
3. **Validation against an unpatched control.** 12/12 bad patches were rejected, including one that fixes the target and breaks another module (E7). Close behind: structure-aware selection reaches recall 0.77 at 25% of run-all's cost (E6), and the campaign lifecycle handled 35 of 35 fault cases correctly (E2).

**2. Three largest weaknesses**
1. **Two false-VERIFIED paths.** A fabricated human attestation, and an "independent" run that is the same program under another tool name, both reach VERIFIED (10/10 each). A commit missing from the repository stays SUPPORTED (E1).
2. **Analysis doesn't scale.** At 32k executions `plan_campaign` takes 8.6 s and `assess_risk` 6.2 s, and cost grows faster than the data. `recommend_tests` falls from 48.6 to 0.3 requests/s, and the store needs about 1 GB (E9).
3. **The engines beat simple scripts by less than Days 6–8 implied.** A 190-line script given the same trust labels ties regression detection and reaches root-cause F1 0.97 against 1.00 (post hoc). The combined planner ties dependency selection at fixed budgets.

**3. Strongest baseline comparisons**
- Root cause: engine vs careful+trust+RTL script (post hoc), F1 1.00 vs 0.97. The engine was ahead on 25/25 histories, and its only edge is seed-dependent faults.
- Selection: combined vs dependency-only at 25%/50% budgets, recall 0.77/0.86 for both, a tie on 10/10 seeds.
- Graph vs SQLite on identical answers: the graph is 1.3–9× faster per query on synthetic graphs and 0.8–1.0× on the Ibex sample for two questions. SQLite is 2.7× smaller and 16× faster to load.

**4. Ablation results**
- **Essential:** the trust model (E) and evidence-aware reasoning (D, H). Removing trust drops root-cause precision from 1.00 to 0.94.
- **Changes confidence, not answers:** reproductions. Remove them and the "confirmed" tier vanishes (45 → 0), but F1 is unchanged.
- **No measurable benefit at a fixed budget:** risk weighting and the combined planner (G).
- **Unproven:** the graph as a capability (B and C; SQL answers identically), historical information (F), failure clustering (I) and adaptive rules.
- **Not applicable:** LLM explanation (J). There is no LLM in the analysis path.

**5. Differentiation claims**

| Verdict | Claims |
|---|---|
| Supported | traceability and integrity of records; trust-aware handling of bad evidence (with the two holes above); validation against a control; structure-aware cost-saving selection; tamper-evident audit |
| Weakened | root cause beats conventional analysis; the planner beats simpler selection; the graph is faster (yes in memory, but costlier to hold) |
| Unproven | autonomous fix generation (revert by construction); orchestration at real scale; anything about real bugs |
| Not supported | "AI chip design platform" as a product claim |

**6. Result categories.** E1, E2, E4, E6 and E7 are synthetic controlled fixtures. E3 is synthetic plus the Ibex sample (genuine executions of the platform's comparator on real Ibex/Spike traces, with injected trace faults). E9 timings are real measurements on synthetic data. There are no public-project bug results, no simulation of real RTL, and no hardware results.

**7. Experiments that could not be performed**
- Anything on real RTL bugs: Ibex round 3, the #217 round, HWE-Bench and RTL-Repair. These need Verilator and Spike on the laptop, and licence checks.
- The legacy AVA loop (needs Spike and Verilator).
- Top-K module localisation, because every fault commit touches one module.
- Signature-matching and dependency root-cause baselines. The fixture has 0 dependency edges and no prior cause labels.
- An overfitting patch.
- Multi-campaign concurrency, and queue wait time.
- Forge, whose repo is not reachable from here.

**8. Most promising paper direction.** Evidence-gated root causes and patch acceptance ("confirmed means reproduced"), evaluated on third-party real bugs against testbench-pass acceptance and against Day 11's trust-aware script. It is not credible yet. It needs the trust fixes, round 3, the #217 round and at least 20 real holdout bugs (`DAY_11_RESEARCH_PUBLICATION_ASSESSMENT.md`).

**9. What to build in Day 12.** First, fix the three trust-model holes, each as its own issue with a red test first. Then materialise analysis facts so ops stop rescanning history, and move to hybrid storage (SQLite durable, graph cache). Then the adapter that feeds #217 runs into the Day 11 harness. On the laptop: time one Ibex build, then round 3 (`DAY_12_IMPLEMENTATION_BACKLOG.md`).

## Three reproducible experiments with raw outputs and exact commands

| Experiment | Command (from the repository root, on the research branch) | Raw output | Key number to check |
|---|---|---|---|
| E1 trust attacks | `python -m research.day11.exp_trust --out OUT --chains 10 --seed0 1101` (12 s) | `docs/day11/raw/e1_trust.json` | `summary.false_verified.k` = 20, from `human_attestation_fabricated` and `independent_is_same_program` |
| E4 regression and root cause | `python -m research.day11.exp_rca --out OUT --fresh 301-315 --ood 401-410` (11 min), then `python -m research.day11.exp_rca_posthoc --raw OUT` | `e4_rca.json`, `e4_posthoc_baseline.json` | engine root-cause F1 1.00; careful_trust 0.90; post-hoc 0.97 |
| E6 test selection | `python -m research.day11.exp_selection --out OUT --seeds 501-510` (6.5 min) | `e6_selection.json` | `by_budget["25%"]`: combined 0.772 = dependency 0.772; run_all 0.296 |

The whole suite: `python -m research.day11.run_all --out OUT --parallel 4 --sample sample_graph.json.gz` (about 75 min on 4 CPUs). Re-running reproduces every count exactly; timings vary by machine.

## Release candidate

3,313 passed, 11 skipped, 8 xfailed, 0 failed on my machine. 2 files were not run (pytest-asyncio and httpx are missing); CI's count is the one to quote. The Day 10 demo rebuilds from scratch in 31 s with the Day 10 states (`RELEASE_CANDIDATE_VERIFICATION_REPORT.md`).

## Rules kept

- Nothing pushed, no issue filed, no tag or release, no external contact.
- No voe* script run.
- No frozen path touched: comparators, converters, schema, `validation/ibex/`, `ava_shared/`, runner and scripts are unchanged. The release candidate is unchanged.
- No protected path staged.
- Commits are HUNT-001 only, with no attribution.
- One analysis was added post hoc: the `careful_trust_rtl` baseline. It is labelled as such everywhere it appears, and I confirmed it did not change the pre-registered baselines' outputs.
