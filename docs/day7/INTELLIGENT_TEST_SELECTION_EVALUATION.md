# Test selection evaluation

Code: `ava_graph/intel/selection.py`. Raw: `raw/selection_seeds_101_105.{json,txt}`.

## Setup

For each holdout history (seeds 101 to 105) and each event that mutated RTL
(regression, multiple, unrelated_module, dependent_module, contradictory), each
strategy sees the graph as it stood **before** the event and the files the event
commit changed, and returns a ranking of all 9 tests. The positives are the
tests that were **run** in the event campaign and **failed** (recorded runs).
A recommendation is never counted as a detection.

25 events; 9 tests each; on average 2.44 failing tests per event.

| Strategy | What it does |
|---|---|
| random | exact expected values for a uniformly random order |
| dependency | tests whose last recorded run read a changed file, then the rest |
| history | tests by recorded failure count |
| day6 | `recommend_tests` (mandatory, then high, by diagnostic value), then the rest |

## Results (averages over 25 events)

| Metric | random | history | dependency | day6 |
|---|---|---|---|---|
| detect@1 | 0.271 | 0.24 | 1.0 | 1.0 |
| detect@3 | 0.571 | 0.36 | 1.0 | 1.0 |
| precision@1 | 0.271 | 0.24 | 1.0 | 1.0 |
| precision@3 | 0.271 | 0.24 | 0.613 | 0.613 |
| recall@1 | 0.111 | 0.093 | 0.627 | 0.627 |
| recall@3 | 0.333 | 0.193 | 0.90 | 0.90 |
| tests selected (own selection) | n/a | 5.12 | 2.44 | 2.44 |
| failures detected by the selection | n/a | 0.84 | 2.44 | 2.44 |
| missed failures | n/a | 1.60 | 0 | 0 |
| recall of the selection | n/a | 0.367 | 1.0 | 1.0 |
| detected per selected test (efficiency) | n/a | 0.251 | 1.0 | 1.0 |
| redundancy | n/a | 0.144 | 0.147 | 0.147 |
| measured cost of the selection (s) | n/a | 0.128 | 0.061 | 0.061 |

Precision@3 is below 1 for dependency and day6 because many events have fewer
than 3 failing tests, not because of wrong picks.

## Findings

1. **Day 6 ranking equals dependency selection here.** The two rankings are
   identical on 24 of 25 events; on the other they order the same three failing
   tests differently, and every metric is the same. This fixture shows no
   measurable benefit from Day 6's rules beyond the dependency lookup. The reason is the fixture: each test reads
   exactly its own chain of modules, so dependency selection is already exact.
2. Failure history alone is worse than random at K=1 on these events, because
   failures move between modules from event to event.
3. Both dependency-based strategies select every failing test with no miss and
   cost about half of what history selection costs.

## What this does not show

* Benefit on a real design. Ibex tests read broad, shared include sets
  (`ibex_pkg`, the core), so dependency selection would select most tests and
  Day 6's ranking rules (known defects, earlier failures) could matter. That
  needs a fixture with shared includes or real Ibex campaigns (Day 8).
* Cost in real simulator time. Fixture runs take about 0.03 s each, so cost
  tracks test count.

## Reproduce

```
python -m ava_graph.intel.selection --out selection.json --seeds 101 102 103 104 105
```

It rebuilds the five histories (about 200 real process runs each), so expect a few minutes on one CPU core.
