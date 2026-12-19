# Day 11 evaluation methodology (fixed before the final runs)

> Scope: everything below is evaluated on a synthetic design (tinysoc), a Python stand-in simulator and injected faults, plus one Ibex sample graph from real runs that has no passing executions. It is a demonstration of how the rules behave, not validation on real hardware or real regressions. There is no sandbox and no project isolation.

This file was committed on the research branch before the final runs. The harness is in `research/day11/`. Each experiment's expected outcomes and pass/fail rules are written in its module docstring and, for E1 and E2, in an `EXPECTED`/`EXPECT` table in the code. Smoke runs used seeds 9001 to 9906, which are excluded from every reported result.

## Rules that apply to every experiment

- **Same inputs for every method.** The engine and each baseline get the same graph file and the same request ids, each in its own process. Ground truth is written to a separate directory and read only by the scorer.
- **Fresh seeds.** Day 7 used seeds 1–3 and 101–105, Day 8 used 7 and 201–203, and Day 4/9 used the generator's default seed. Day 11 uses 301–315, 401–410, 501–510, 601–606, 701, 1101–1110 and generator seeds 11 and 12. None of them was used during development.
- **Not independent.** The generator, the fault classes and the engines were written by the same author. A fresh seed is independent of the development seeds, not of the author's assumptions. The out-of-distribution (OOD) split in E4 swaps in a fault model the engine never saw, but the same person wrote it.
- **Units and uncertainty.** Rates come with 95% Wilson intervals. Comparisons between methods are paired on the same history. The bootstrap resamples histories (or seeds where scenarios share a history), and the exact sign test is two-sided. With 10–25 histories, a non-significant result is reported as such and never read as "no difference".
- **Every result is labelled** with one category: synthetic controlled fixture, public project data, genuine project execution, simulation-only demonstration, or hardware-validated. Nothing in Day 11 is hardware-validated.
- **Failures are reported.** An exception or a wrong state is a result. Nothing is re-run to get a better number.

## Experiments

| ID | Research question | Hypothesis (H1) | Independent variable | Dependent variables | Ground truth | Baselines | Repetition |
|---|---|---|---|---|---|---|---|
| E1 | Can a record reach VERIFIED (or SUPPORTED) when its evidence is wrong? | Integrity and structure attacks are never VERIFIED. Attacks that rest on self-declared fields (human attestation, tool names) may be. | 18 attack types plus 2 controls | overall state, false VERIFIED, false acceptance, detection, false rejection | attack construction (`EXPECTED` table) | a consumer that trusts the record's own outcome field (ablation E) | 10 independent chains |
| E2 | Does the campaign layer keep a correct lifecycle under faults, and what does it cost? | No fault yields COMPLETED with an uncounted or forged verdict, and there are no duplicate executions. Overhead is small compared with run time. | 7 cases (normal ×2, runner exception, no-verdict record, tampered record, concurrent run, kill and resume) | final state, records, duplicate ids, runner calls, audit chain, overhead per run | case construction (`EXPECT`) | none (correctness check) | 5 repetitions |
| E3 | For the platform's questions, does the graph store beat an indexed relational design on the same facts? | Neither side wins every question. Multi-hop questions favour the graph, and lookups are similar. | store (graph vs SQLite), size (1k–50k executions), generator seed | median and p10/p90 latency, ingest, storage, memory, lines of query code | identical answers (checked before timing) | SQLite with every join column indexed | 15 rounds × 10 parameters, 2 generator seeds, plus the Ibex sample |
| E4 | Do the regression and root-cause engines beat conventional scripts, and does evidence awareness matter? | Engine F1 ≥ careful_trust baseline F1, and the engine is better than naive. Neutralising trust lowers precision. Results hold on the OOD fault model. | method (engine, 2 input ablations, 3 baselines), split (fresh, OOD) | precision, recall, F1, false positive rate, wrong confirmed causes | generator truth (hidden) | naive, careful, careful_trust (`baselines_rca.py`) | 15 fresh plus 10 OOD histories |
| E6 | At equal cost budgets, does the combined planner find more faults than simpler selection? | Combined recall ≥ dependency-only recall at 25% and 50% budgets. Random is worse than both. | strategy (7), budget (25/50/75/100%) | recall, detection, cost, time to first failure, redundancy, coverage | every test run on the changed tree (hidden) | run-all, random (20 shuffles), dependency, historical, risk-weighted, recommendation | 10 seeds × 10 scenarios |
| E7 | Is a patch called VALIDATED only when it is correct, and does validation catch bad patches? | No incorrect or injected patch is VALIDATED. Correct revert patches are VALIDATED. | condition (none, hypothesis only, patch unvalidated, patch validated) and patch origin | hypothesis accuracy, patch correctness, validated-but-incorrect, false rejection, status mix | truth mutation (from→to) | 2 injected bad patches per history | 6 histories |
| E9 | How do the current code paths scale, and did Day 9/10 assumptions hold? | Latency grows no worse than linearly with graph size. Scheduler overhead per task is milliseconds. | size (500–32k), client threads, tasks | latency, throughput, memory, overhead, setup and workflow time | n/a | Day 9 and Day 10 raw results | 21 reps |

Ablations (B to J in the brief) are built from these experiments and not run as separate code changes. Removing a component in code would also change unrelated behaviour, so an input ablation (same engine, one kind of input removed) is preferred where one exists. `PLATFORM_ABLATION_STUDY.md` says, for each ablation, which experiment answers it or why none can.

## Metrics, precisely

- **Regression detection** (E4): the positive class is a (base, new, test) row the generator labels a regression. A method predicts positive when it says `new_failure` with `regression: true`. This is the unchanged `ava_graph.intel.validation.score`.
- **Root cause** (E4): a decisive answer (confirmed or strongly_supported, with a kind) is TP when the kind is right and, for a commit, the commit is right. It is FP otherwise. An abstention is FN when the truth expects a cause and TN when the truth expects abstention.
- **False VERIFIED** (E1): any attacked record assessed VERIFIED. **False acceptance**: VERIFIED or SUPPORTED where the expected set has neither.
- **Detection** (E6): a test the strategy selected actually failed on the changed tree. Selection alone never counts.
- **Patch correct** (E7): the diff touches only files the fault mutated and restores each one to its pre-fault expression.

## Threats known before the runs

Same-author generator, small one-line modules, one fault class per event, and a stand-in simulator. Timing is on a shared cloud container with 4 CPUs. No Spike, Verilator, Icarus or Vivado is available here. The Ibex sample has no passing runs, so it can't support regression or patch experiments. `THREATS_TO_VALIDITY.md` expands this after the results.
