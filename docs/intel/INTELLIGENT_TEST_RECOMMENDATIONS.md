# Test recommendations

`ava_graph/intel/recommend.py`: `recommend_tests(files=..., commit=..., modules=...)`
turns a change's impact into a ranked, explained list of tests. It runs
nothing. Every item says `status: not run (recommendation only)`, and the
answer carries `authorization: nothing is executed: running a campaign is the
user's decision`.

## Each recommendation

| Field | Meaning |
|---|---|
| `priority` | `mandatory`, `high` or `optional` |
| `why_selected` | the impact rule(s) and the files they matched |
| `addresses` | the module(s) or risk it covers |
| `evidence` | the rule rows from `change_impact`, each with its graph path |
| `history` | failures, failed signatures, regressions on these files, intermittency |
| `diagnostic_value` | `high`, `medium` or `low`, with the reason |
| `repeats` | 1, or 5 for a test known to be intermittent |
| `suggested_setup` | config sha, seed, tools and inputs of the test's latest verdict |

## Priority

* `mandatory`: R1 (read a changed file) or R2 (known defect in a changed file
  targets it).
* `high`: only an inferred link (R3 instantiating module, R4 annotation).
* `optional`: no path to the change, but the latest record cannot be relied
  on (no run, no run with a verdict, a dirty tree, weak trust), so a run restores a baseline. Said as
  that, never as impact.

Tests with no path and a reliable latest record are listed under `excluded`
with the reason, including tests that already fail for a reason the change
does not touch (the fixture's tool-version CSR failure is excluded from an ALU
change).

## Diagnostic value

* `high`: the test regressed before when these files changed, or it has a
  failure annotated to a changed module. It is known to discriminate here.
* `medium`: a direct test with no recorded failure (it may have passed, been incomplete, or never run; `history.recorded_runs` says how many runs exist).
* `low`: an inferred link.

## Suggested campaigns

Recommendations are grouped as `mandatory`, `high`, `optional` with the number
of runs each needs (repeats included), so the user can approve one group at a
time.

## Results

On the fixture, both labelled changes give exactly the labelled mandatory and
excluded sets. On the real Ibex sample, a change to the load-store unit makes
`ibex-rtl:loadstore` mandatory (R2), 22 store and extra-write trace-mutation
tests `high` (R4), and 8 unrelated tests `optional` because they have no
usable baseline: the 4 other `ibex-rtl:*` tests have never run, and the 4
`ibex-mut:*:base` tests have only incomplete runs. The other 54 tests are
excluded. `ibex-rtl:loadstore` itself has never run either, which its
`history.recorded_runs` (0) and its reason text say.

## Use

```
python -m ava_graph query --graph g.json recommend_tests --args '{"files": ["rtl/alu.sv"]}'
```
