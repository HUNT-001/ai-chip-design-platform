# Day 12 execution report

> Scope: synthetic fixtures only, plus real timings on one machine. No Verilator, Spike, Vivado or FPGA run happened; those need my laptop (WSL). Nothing was pushed, merged, tagged or released. No voe* script was run, no frozen or protected path was touched, and the release candidate (`main` at `6dbbf5b`) is unchanged.

**Branch:** `feat/day12-evidence-driven`. Red tests were committed before each fix.

## What Day 11 revealed

Three trust holes (two false-VERIFIED paths and an unchecked commit) and analysis ops that rescan the whole history on every request. Re-checking it, I also found that Day 11's VERIFIED control was itself a same-program check, so its "0 false rejections" proved nothing, and that E2 and E6 don't reproduce exactly.

## What I changed

1. A human attestation no longer confirms; it can still dispute (`ava_evidence/trust.py`).
2. An independent tool check must run a different program: command, or the bytes of an input the command names (`trust.program_fingerprint`).
3. With a full git checkout as the repo base, a commit that isn't in it makes the record INCOMPLETE (`ava_evidence/validate.py`).
4. Derived history (facts, per-test executions, intermittency, regression events) is computed once per graph revision (`ava_graph/intel/history.py`); `assess_risk` looks regression steps up by file.

## What I chose not to change

Root-cause ranking, regression classification, test selection and the patch workflow: Day 11 found no error in them to fix, and the fixtures sit at a ceiling, so any change would be tuning without a measurement. Hybrid storage: E3 couldn't be reproduced here and the risk to the release candidate is high. No component was removed.

## Three demonstrations

### 1. Architecture / data flow: derived history per graph revision

Justification: E9 and the re-measurement on main (`recommend_tests` 1,019 ms, `plan_campaign` 2,052 ms per warm request at 8k). Equivalence, from each checkout:

```
python research/day12/compare_answers.py > answers.json
diff raw/answers_main.json raw/answers_branch.json     # no output: identical answers
```

Contract tests: `python -m pytest tests/test_day12_analysis_index.py` → `6 passed` (2 failed before the fix: facts recomputed on an unchanged graph; 982 ms at 8k against a 250 ms bound).

### 2. Engineering intelligence against its baseline: the trust model (E1)

```
python -m research.day12.exp_trust12 --out docs/day12/raw --chains 10 --seed0 1101
== day11 harness: false VERIFIED 0/180, false acceptance 20, detection 160, false rejection VERIFIED controls 10/10
== day12 harness: false VERIFIED 0/200, false acceptance 10, detection 190, false rejection VERIFIED controls 0/10
```

Baseline, the Day 11 command on main: false VERIFIED 20/180, false acceptance 40/180, detection 140/180. Unit tests: `python -m pytest tests/test_day12_trust_fixes.py` → `11 passed` (7 failed before the fix).

### 3. Before and after benchmark: perf9, unchanged, same machine

```
python -m ava_graph.bench.perf9 --out FILE --sizes 500 2000 8000 32000 --reps 21
recommend_tests @ 8k, main:   median 1018.957 ms, p95 1171.698, min 740.383, max 1336.788 (n 21)
recommend_tests @ 8k, Day 12: median   20.773 ms, p95   23.743, min  19.202, max   26.370 (n 21)
```

49× faster warm at 8k, 56× at 32k. `plan_campaign` 13× and 16×. The first request after a write is not faster for the op that derives the history (`DAY_12_BEFORE_AFTER_BENCHMARKS.md`).

## Results in one place

| Component | Improved measurably? |
|---|---|
| VOE trust model | Yes: false VERIFIED 20 → 0, false acceptance 40/180 → 10/200 |
| Analysis ops (risk, recommend, impact, plan, regression events) | Yes, warm: 13–139× at 8k; memory +4% |
| First request after a write | No; up to 2× better for ops that used history several times, slower for `regression_events` when it pays the derivation |
| Root cause, regression detection, selection, patch validation | Not changed; answers identical (E4, E7, direct comparison), E6 within its own noise |
| `cluster_failures` | Not changed (1.1×, noise) |

**Tests:** 3,829 passed locally, 1 failed and 1 collection error that also happen on main (missing pytest-asyncio and httpx here). CI's count will come from the draft PR.

**Differentiation:** stronger in one place. "VERIFIED means reproduced and independently confirmed by a different program" now holds on the attack set. No new claim was added; the planner and risk weighting should stop being presented as differentiators.

## Still incomplete

- `forged_outcome_resealed` stays SUPPORTED (needs signed records or a re-run).
- Independence is declared, not authenticated.
- VOE's `assessment()` can't check the commit against its own copies.
- E3 and the Ibex part of E9 weren't re-run (no sample graph here).
- E2 and E6 aren't exactly reproducible.
- Nothing about real bugs: round 3 and the #217 round still need my laptop.

## Day 13

`DAY_13_IMPLEMENTATION_BACKLOG.md`: holdout dependency edges and multi-module commits, deterministic E6 budgets, an overfitting-patch case, the VOE checkout path, deterministic E2 order, removing `make push`; then the laptop runs and the #217 adapter.

## Reproduce

Every command is above. Raw outputs are in `docs/day12/raw/`; Day 11's raw files are unchanged.
