# Cross-workstream dependencies (Day 14)

```
Day 12 trust fixes (PR #240) --> Day 14 branch is based on it (trust.assess is what VOE intake calls)
Day 8/9 scheduler ------------> runs every campaign stage (unchanged)
ava_evidence manifest/repro --> records and reproduction (unchanged)
voe/evidence_intake.py -------> per-execution assessment in campaign analysis (unchanged)
graph schema -----------------> Day 14 kinds added; existing kinds unchanged
Forge repo -------------------> would call vcampaign_* ops (not changed here)
```

If #240 changes before it merges, I rebase Day 14 on the new head; Day 14 touches none of its files.
