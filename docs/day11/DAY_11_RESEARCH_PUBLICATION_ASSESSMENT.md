# Day 11 research publication assessment

> Scope: today's evidence is synthetic, plus an Ibex sample with no passing runs. That makes it a demo, not validation. There is no sandbox and no project isolation. Nothing is submitted or published.

## Is there a credible paper today?

**No.** Every quantitative result comes from fixtures written by the engines' author, and the main engines sit at a ceiling (F1 1.00) on them. A reviewer would ask for third-party real bugs first, and they would be right to. Combining existing tools (a provenance record, a graph, selection heuristics) is not a contribution in itself.

## Strongest direction: Day 9B's Paper 1, sharpened by Day 11

**"Confirmed means reproduced: evidence-gated root causes and patch acceptance in RTL verification"**

| Element | Content |
|---|---|
| **Research question** | Do evidence requirements reduce wrongly confirmed root causes and wrongly accepted patches on real hardware bugs, compared with testbench-pass acceptance and ungated attribution? What do they cost in withheld confirmations? The requirements are an integrity-checked record, reproduction, a control run and a contradiction check. |
| **Problem** | Repair and triage tools score success by testbench pass, which overstates correctness. Day 9B's literature check found that in RTL-Repair, 9 of 12 passing repairs did not match ground truth. |
| **Prior work** | Revision-debugging and triage tools; LLM repair; real-bug benchmarks (HWE-Bench, RTL-Repair, CirFix); software patch-overfitting studies; assurance cases. The citations are in Day 9B's `SOURCES.md`. |
| **Gap** | Public hardware tools document no evidence-graded confirmation or sealed run records (Day 9B; not a patent search). |
| **Contribution** | (1) A precise tier rule over sealed records. (2) An adversarial analysis of its trust assumptions: Day 11 E1 found two false-VERIFIED paths, and the paper would report the fixed rules. (3) An evaluation on third-party real bugs against testbench-pass and ungated baselines. |
| **Architecture** | `ava_evidence` records → trust assessment → evidence-gated investigation → patch validation against a control in isolated worktrees. The graph is internal plumbing. |
| **Method** | Pre-registered, with the holdout untouched until the engine commit is frozen. Same inputs for every method, truth in separate files, separate processes. This is the Day 11 harness, pointed at real data. |
| **Baselines** | Testbench-pass acceptance; ungated top-1 attribution; the Day 11 trust-aware script (`careful_trust_rtl`); SBFL Ochiai; EQY equivalence as the strongest independent check. |
| **Ablations** | Trust labels off (Day 11: precision 1.00 → 0.94); reproductions off (confirmation tier disappears); control run off. |
| **Results required** | Confirmed-cause precision and confirmation rate on ≥ 20 real bugs; wrong patch acceptance against testbench-pass; the cost in withheld confirmations. |
| **Known limits** | RISC-V cores and Verilator only. A fix commit may not be the only valid fix. Single author. HWE-Bench tests were LLM-generated (Day 9B). |
| **Reproducibility** | Day 11 package: one entry point, seeds, hashes, manifest. Plus pinned HWE-Bench and RTL-Repair revisions after their licence checks. |

## Claims, today and later

| Claim | Supportable now? |
|---|---|
| The trust rules catch tamper, damage and contradiction in sealed records | Yes, on synthetic records (E1). This is a workshop-level result at most. |
| The trust model has exploitable assumptions (human attestation, declared tool names) | Yes (E1). A useful negative result. |
| Evidence gating avoids wrong confirmations | Synthetic only (0/45). Needs real bugs. |
| Validation against a control rejects patches that break other tests | Synthetic only (12/12). Needs overfitting patches from real repair tools. |
| The engine beats conventional analysis | **No.** A trust-aware script nearly ties it. |
| The planner beats dependency selection | **No.** It ties at a fixed budget. |

## Prerequisites, in order

1. Fix the two false-VERIFIED paths (Day 12), so the paper reports the fixed rules.
2. Round 3 and the #217 round on the laptop: first real passing baseline, then real RTL bugs, both pre-registered.
3. A 5-task HWE-Bench trial, plus the licence checks for its six upstream projects.
4. At least 20 holdout tasks per experiment, then one pre-registered run.

Venue fit (from Day 9B): DVCon US for an industry paper on the record format and trust analysis. ICCAD or DAC only once the real-bug results exist.
