# Research to engineering priority matrix

Scores are 1 (low) to 3 (high). "Confidence" is how sure the measurement is; "Risk" is the chance of breaking something else.

| Finding (Day 11) | Severity | Impact | Research value | Confidence | Complexity | Risk | Decision |
|---|---|---|---|---|---|---|---|
| Fabricated human attestation reaches VERIFIED | 3 | 3 | 3 | 3 (deterministic, 10/10) | 1 | 1 | **Fix on Day 12** |
| Same program under another name reaches VERIFIED | 3 | 3 | 3 | 3 | 1 | 2 (changes Day 3 test fixtures) | **Fix on Day 12** |
| Missing commit stays SUPPORTED | 2 | 2 | 2 | 3 | 1 | 1 | **Fix on Day 12** |
| Analysis ops rescan history per request (8.6 s at 32k) | 2 | 3 | 1 | 3 (real timings) | 2 | 2 | **Fix on Day 12** |
| Forged outcome resealed stays SUPPORTED | 2 | 2 | 2 | 3 | 3 (needs signed records or a re-run) | 2 | Document; Day 13 design note |
| Hybrid storage (SQLite durable, graph cache) | 1 | 2 | 1 | 2 (E3 not reproduced here) | 3 | 3 | Defer; ADR written |
| No dependency edges or multi-module commits in the holdout | 2 | 2 | 3 | 3 | 2 | 1 | Day 13 (unblocks top-K and dependency RCA) |
| No overfitting patch in E7 | 2 | 1 | 3 | 3 | 2 | 1 | Day 13 |
| Adapter from #217 runs into the Day 11 harness | 2 | 3 | 3 | n/a | 2 | 1 | Day 13, needs my laptop runs first |
| Combined planner ties dependency-only | 1 | 1 | 2 | 3 | 1 | 1 | No change: keep the simpler default documented |
| Calibration of root-cause tiers | 1 | 1 | 2 | 1 (0 errors, categorical tiers) | 1 | 1 | Report only |
