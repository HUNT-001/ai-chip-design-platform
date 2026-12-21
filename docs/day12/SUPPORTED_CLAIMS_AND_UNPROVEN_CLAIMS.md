# Supported and unproven claims

| Claim | Status after Day 12 | Basis |
|---|---|---|
| Records are traceable and tamper-evident | Experimentally demonstrated (synthetic) | E1: every integrity attack caught |
| VERIFIED can't be manufactured by self-declared facts | Partially demonstrated | E1 Day 12 harness: 0/200 false VERIFIED. Independence is still declared, not authenticated. |
| A forged, resealed record is caught | Not supported | Stays SUPPORTED until re-run (documented limit) |
| Evidence-gated root causes ("confirmed means reproduced") | Experimentally demonstrated (synthetic) | E4: 45/45 confirmed correct; removing trust labels causes 25 wrong calls |
| Root-cause analysis beats conventional analysis | Overstated | Trust-aware script F1 0.97 vs 1.00 (post hoc) |
| Validation against an unpatched control | Experimentally demonstrated (synthetic) | E7: 12/12 bad patches rejected |
| Autonomous fix generation | Not supported | Patches are reverts by construction |
| Structure-aware selection saves cost | Experimentally demonstrated (synthetic) | E6: recall 0.77 at 25% cost |
| The combined planner beats simpler selection | Not supported | Tie on 10/10 seeds |
| The graph is faster | Partially demonstrated | Faster per query in memory; larger and slower to load than SQLite (E3, not reproduced here) |
| Analysis ops scale to large histories | Partially demonstrated | Warm requests no longer grow with history (Day 12); the first request after a write still does |
| Works on real RTL bugs | Plausible but unverified | Needs round 3 and the #217 round on my laptop |
| "AI chip design platform" as a product claim | Incorrect or overstated | No LLM in the analysis path; no design generation |

No new differentiation claim was added on Day 12.
