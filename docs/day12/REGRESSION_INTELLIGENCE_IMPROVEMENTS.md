# Regression intelligence improvements, Day 12

> Scope: synthetic fixtures. No real regression history exists yet.

**What changed.** `regression_events` and `intermittency` are now computed once per graph revision (ADR-012-1). `assess_risk` looks regression steps up by file instead of scanning all of them for each module. The classification rules (source change, environment or configuration, intermittent, insufficient provenance, contradictory evidence) are unchanged.

**What didn't change, and why.** E4 found 0 regression-detection errors for the engine on 25 histories, and a 190-line script given the same trust labels ties it. There is nothing measured to improve in the classification itself until a harder or real history exists.

**Measured effect.** A warm `regression_events` request went from 716 ms to 5.2 ms at 8k executions on this machine (perf9), and E4's regression counts are identical before and after. The request right after a write is not faster: it pays for deriving the history once (`DAY_12_BEFORE_AFTER_BENCHMARKS.md`, `DAY_12_REGRESSION_TEST_REPORT.md`).
