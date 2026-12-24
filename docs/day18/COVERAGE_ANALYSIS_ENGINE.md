# Coverage analysis engine

Levels the assessment reports: module (each observation), objective (observations whose module the objective names; inferred link), requirement (through its objectives), test and execution (each observation lists its runs; each uncovered point lists the instances it was seen in).

Per measured point the engine keeps the hit count and the runs that hit it. Uncovered design points get an explanation from their own label only, marked `basis: inferred`:

- `potentially_unreachable`: a `default` arm
- `insufficient_stimulus_or_constant`: a toggle bit that never changed
- `missing_stimulus_or_unknown`: anything else

An uncovered point is never called a design defect. Unreachability is not proven (no formal reachability check is run for coverage points).

Measured results are in DAY_18_COVERAGE_VALIDATION.md, written from the real runs.
