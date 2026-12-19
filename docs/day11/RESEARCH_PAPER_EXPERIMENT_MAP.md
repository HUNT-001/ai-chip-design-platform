# Research paper experiment map

> Scope: maps planned experiments. Nothing here has been run on real data; Day 11 results are synthetic and a demo, not validation. There is no sandbox and no project isolation.

For the paper candidate in `DAY_11_RESEARCH_PUBLICATION_ASSESSMENT.md`.

| Paper claim | Experiment | Day 11 status | Data needed | Harness reuse | Blocker |
|---|---|---|---|---|---|
| C1: the trust rules catch record tampering and contradiction | E1 extended with fixed rules | Done on synthetic data; 2 holes found | Synthetic is enough, plus records from real Verilator runs | `exp_trust.py` | Day 12 trust fixes |
| C2: evidence gating lowers wrong confirmations | E4 on real bugs | Synthetic: 0/45 wrong; the post-hoc script nearly ties | HWE-Bench Ibex/CVA6 tasks; #217 bugs; replayed Ibex history | `exp_rca.py`, `baselines_rca.py`, `infer.py` | Laptop runs; adapter from task to truth file |
| C3: validation against a control lowers wrong patch acceptance | E7 on real repair outputs | Synthetic: 12/12 bad rejected | RTL-Repair and CirFix outputs; published HWE-Bench agent patches | `exp_patch.py` (needs `propose_from_diff` input) | Licence checks; Verilator front end |
| C4: cost of gating (withheld confirmations) | E4 confirmation rate | Synthetic: 45 confirmed out of 406 decisive answers | as C2 | `exp_rca.py` | as C2 |
| C5: ablations | trust off, reproductions off, control off | First two done on synthetic data | as C2/C3 | `exp_rca.ablate` | as C2 |
| C6: overhead is small next to simulation | E2 on Verilator | Synthetic: 1.5 ms scheduler, about 45 ms capture per run | Real Ibex runs | `exp_ava.py` | Laptop |

Minimum sizes (pre-registered before the real runs): at least 20 bugs per claim. Report every miss. Freeze the engine commit hash and the analysis plan in a file before touching the holdout.
