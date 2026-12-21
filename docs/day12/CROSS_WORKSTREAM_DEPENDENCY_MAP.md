# Cross-workstream dependency map

```
my laptop: Ibex build timing ─> round 3 (Ibex RVFI) ─> #217 RTL-bug round
                                                            │
Day 13: holdout dependency edges ─┐                         v
Day 13: overfitting patch case  ──┼──> #217 adapter into the Day 11 harness ─> real-bug evaluation
Day 12: trust fixes (done) ───────┘                                              │
Day 12: history cache (done) ─> analysis at real history sizes ──────────────────┘
                                                            │
                                                            v
                                         paper direction: evidence-gated root cause and patch acceptance
```

The trust fixes and the history cache don't depend on each other. Everything about real bugs waits on the laptop runs.
