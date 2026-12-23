# Adaptive patch regression policy

The candidate is treated as a new revision change (failing revision -> candidate commit) and planned by Day 15 unchanged:

- change impact (`planning.impact`) on the patched module, its parents and header users; risk (`planning.risk`);
- mandatory tests by rules M1-M9, including the policy's `always_run` and required objectives;
- **added for repair**: every original failing test of the group is mandatory (`plan.repair_additions`);
- the adaptive engine may add tests (E1 failure expansion, E2 retry without verdict, E3 contradiction, E4 risk gap) and never removes one;
- unknown impact forces the full regression (Day 15 M7).

Evidence reuse: validation runs with `use_cache=False`. No result from the failing revision or an earlier run is reused for the candidate. The Day 15 cache could prove identity for untouched tests; I left it off for Day 16 so every reported candidate result was executed on the candidate commit. Turning it on with its identity checks is a Day 17 item for cost.

The evaluation also runs the full regression on the candidate (`full_regression=True` in `scripts/day16_eval.py`) to measure whether the selection missed anything; this is evaluation only.
