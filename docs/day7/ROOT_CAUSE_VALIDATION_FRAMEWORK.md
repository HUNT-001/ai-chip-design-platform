# Root-cause validation framework

Code: `ava_graph/intel/validation.py`, `holdout.py`, `infer.py`.
Raw results: `raw/validation_day7_engine.{json,txt}`, `raw/validation_day6_engine.{json,txt}`.

## What it measures, and what it does not

Counts and rates on synthetic histories: a 9-module design ("tinysoc"), a
Python reference simulator, faults injected by operator mutation. They show
whether the engine behaves as specified on the kinds of fault the generator
makes. **They are not accuracy on real designs or real regressions.** No
Verilator, Spike, Vivado or hardware ran. The generator and the engine were
written by the same person (me), so the holdout is independent of the
development seeds, not of my assumptions.

## Separation of the engine from the truth

1. `holdout.build(seed)` makes a git repository, commits, and runs every test as
   a real process that writes a sealed `ava-evidence/1.0` record. The ground
   truth is returned separately.
2. `validation.prepare` writes `graphs/<seed>.json` (what the ingester recorded),
   `requests/<seed>.json` (opaque execution ids and campaign pairs) and
   `truth/<seed>.json` into three directories.
3. `infer.py` runs as a **separate process** given only the graph and the
   requests, with `--engine-root` choosing which engine is imported (the Day 7
   branch or a `main` worktree for Day 6).
4. `leakage()` searches each graph file for class names, mutant expressions and
   truth markers. `engine_imports()` checks by AST that no engine module
   imports the generator, the fixture, the scorer or the demo scripts. Both
   were empty on every run.
5. Execution, campaign and commit names are hashes; commit messages say
   "update". Nothing the engine reads names the scenario class.

## Development and holdout split

| Split | Seeds | Histories | Test rows | Failures | Regression positives |
|---|---|---|---|---|---|
| dev | 1, 2, 3 | 3 | 594 | 55 | 35 |
| holdout | 101 to 105 | 5 | 990 | 89 | 56 |

Each history contains each of the 11 event classes once (in a seeded order),
each followed by a restoring campaign. The brief's 10 classes map as follows:

| Brief class | Generator class | Expected answer |
|---|---|---|
| genuine regression | `regression` | the commit |
| no RTL change, no regression | `benign_refactor`, `docs_only` | no regression |
| environment or tool-version change | `tool_change` | environment |
| configuration-only change | `config_change` | environment / configuration |
| seed-dependent intermittent failure | `seed_dependent` | environment |
| multiple simultaneous failures | `multiple` (two modules mutated) | the commit |
| missing provenance | `missing_provenance` (uncommitted edit, dirty tree) | abstain |
| contradictory evidence | `contradictory` (an independent re-run passes) | abstain |
| fault unrelated to the suspected module | `unrelated_module` (`decode` mutated; ALU tests named after other modules fail) | the commit |
| fault in a dependent module | `dependent_module` (`agu` mutated; load/store tests fail) | the commit |

Failure expectations on the holdout: 64 commit, 15 environment, 10 abstain.

I developed against the dev seeds only. The F4 defect was found there
(root-cause recall went 0.50, 0.94, 1.00 as I fixed it). The holdout was first
run once, after the engine froze; the final run in `raw/` reproduces that run
exactly.

## Scoring

* **Regression detection**, per test row (base campaign, new campaign, test):
  positive when the engine says `new_failure` with `regression: true`.
* **Root cause**, per failing run: decisive means tier confirmed or strongly
  supported. TP = decisive and right (commit prefix matches, or environment /
  configuration kind for an environment fault). FP = decisive and wrong.
  FN = not decisive when a commit or environment cause was expected.
  TN = not decisive when the right answer is to abstain.
* **Confirmed precision**: of the runs graded confirmed, how many were right.

## Results

| Engine | Split | Regression TP/FP/TN/FN | P / R / F1 | Root cause TP/FP/TN/FN | P / R / F1 | Confirmed (right/total) |
|---|---|---|---|---|---|---|
| Day 7 | dev | 35/0/559/0 | 1.00/1.00/1.00 | 48/0/7/0 | 1.00/1.00/1.00 | 4/4 |
| Day 7 | holdout | 56/0/934/0 | 1.00/1.00/1.00 | 79/0/10/0 | 1.00/1.00/1.00 | 8/8 |
| Day 6 (`main`) | dev | 35/0/559/0 | 1.00/1.00/1.00 | 24/0/7/24 | 1.00/0.50/0.67 | 24/24 |
| Day 6 (`main`) | holdout | 56/0/934/0 | 1.00/1.00/1.00 | 42/0/10/37 | 1.00/0.53/0.69 | 42/42 |

Holdout tiers: Day 7 strongly supported 71, confirmed 8, insufficient 10.
Day 6 confirmed 42, weak 37, insufficient 10.

Holdout root cause by class (TP / FN / TN):

| Class | Day 7 | Day 6 |
|---|---|---|
| regression | 6 / 0 / 0 | 4 / 2 / 0 |
| multiple | 14 / 0 / 0 | 4 / 10 / 0 |
| unrelated_module | 33 / 0 / 0 | 23 / 10 / 0 |
| dependent_module | 11 / 0 / 0 | 11 / 0 / 0 |
| tool_change | 5 / 0 / 0 | 0 / 5 / 0 |
| config_change | 5 / 0 / 0 | 0 / 5 / 0 |
| seed_dependent | 5 / 0 / 0 | 0 / 5 / 0 |
| missing_provenance | 0 / 0 / 5 | 0 / 0 / 5 |
| contradictory | 0 / 0 / 5 | 0 / 0 / 5 |

Reading:

* Day 6 never made a wrong decisive call here, but graded 37 of 79 answerable
  failures "weak" and graded every decisive answer "confirmed" without a
  reproduction or control. On the dev split I traced the same kind of miss to
  the separate-episode rule (F4); I did not inspect the 37 holdout misses one
  by one, to keep the holdout out of development.
* Day 7 is right on every row of this generator. That says the rules match the
  construction; it does not say the rules are right on real failures, where
  causes overlap and records are messier.
* Confirmed is now rare (8 of 79) because it needs a reproduction, which the
  generator adds for about half of the events.

## Limitations

* Synthetic design of one-line modules; faults are single operator mutations.
  Timing, X-propagation, protocol and multi-cycle bugs are not modelled.
* One author for generator, labels and engine.
* Each class appears once per history; 5 holdout histories is a small sample.
* Regression detection is the same for both engines because that code did not
  change; its perfect score is a property of this generator's clean histories.

## Reproduce

```
python -m ava_graph.intel.validation --out OUT --split both --label day7 --engine-root .
python -m ava_graph.intel.validation --out OUT6 --split both --label day6-main --engine-root PATH_TO_MAIN_WORKTREE
```

About 2 minutes per engine in this container (8 histories of about 200 real
process runs each, then about 0.5 s of inference per history). On a laptop
expect 3 to 5 minutes on one CPU core.
