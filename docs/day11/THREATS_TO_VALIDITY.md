# Threats to validity

> Scope: these threats apply to a demo on synthetic fixtures and an Ibex sample with no passing runs. Nothing in Day 11 is validation. There is no sandbox and no project isolation.

## Construct validity (are we measuring what we claim?)

| Threat | Where | Effect | Mitigation | Remaining |
|---|---|---|---|---|
| "Root cause" means commit or environment attribution, not module or line localisation | E4 | Top-K module localisation can't be scored: the engine names one commit, and each fault commit touches one module. | Stated in every result | Real multi-file commits needed |
| "Patch correct" means "reverts to the pre-fault expression" | E7 | A correct revert of a correctly attributed one-line fault is correct by construction | Injected bad patches test validation separately | No overfitting patch was tested |
| "Detection" uses the fixture's own tests as the oracle | E6 | A fault no test reads is invisible to every strategy equally | 20 scenarios have no detectable fault and are reported separately | Coverage is "reads the module", not RTL coverage |
| E1 expected states were set by the evaluator | E1 | Another evaluator might accept SUPPORTED for a wrong-commit record | Expectations committed before the run; each wrong verdict argued in the report | One person's judgement |
| The graph-vs-SQL comparison sets an in-process Python store against SQLite | E3 | Says nothing about a graph database server, or about SQL on a server | Stated in the report | A Neo4j or Postgres run would answer it |

## Internal validity (could something else explain the result?)

| Threat | Where | Mitigation |
|---|---|---|
| **Same author for engine, generator, fault classes, baselines and scorer** | E4, E6, E7 | Fresh seeds, separate processes, leakage scan (0 markers in 25 graphs), import guard (0 engine imports of the generator), and an OOD fault model. **This does not remove the threat.** The engine was written for these ten event classes, and it scores 1.0 on all 25 histories. |
| Baseline strength chosen by the same author | E4 | Three baselines of increasing care. A fourth (`careful_trust_rtl`) was added after the first results showed the third blaming README-only commits. It is labelled post hoc. |
| Post-hoc analysis choices | all | Methodology committed (`c7e22673`) before the final runs. One post-hoc baseline, reported separately. No metric or threshold changed after the runs. |
| Timing noise from shared hardware | E3, E9 | Timing runs ran alone after the others. Sides alternate order, 15–21 reps. Day 9/10 comparisons are flagged as cross-session. |
| E2 runner timing includes process spawn | E2 | Simulator time is taken from the records' own `duration_s`, and capture and scheduler overhead are reported apart |

## External validity (does it generalise?)

| Threat | Severity |
|---|---|
| tinysoc modules are single `assign` expressions; there's no state, timing, X-propagation or protocol | **High**: real RTL bugs look nothing like this |
| One fault per event and one event per class per history | High |
| The OOD split changes only the mutation operator. The engine reasons about commits, tools, configuration and trust, not about expressions, so this split was never likely to move its scores. | High: the OOD result says less than its name suggests |
| The Ibex sample has 0 passing runs, so it supports no regression, root-cause or patch claim | High |
| Python stand-in simulator; no Verilator, Spike, Icarus or Vivado | High |
| 4-CPU cloud container; latencies on Pavan's laptop will differ | Medium |

## Conclusion validity (statistics)

| Threat | Where | Handling |
|---|---|---|
| Deterministic outcomes reported with binomial intervals | E1, E2, E6 | Called out: identical outcomes across chains or seeds mean one rule decided, not a sampled rate |
| Ceiling effects (engine F1 = 1.0, patches 24/24) | E4, E7 | Reported as ceiling. The intervals only bound how often the rule fails on *this* fixture |
| Tiny scenario variance across seeds | E6 | Seeds change only the mutation. The paired sign tests (p = 0.002) are exact but say "the same result 10 times", not "robust across conditions" |
| Pooling scenarios within a seed | E6 | Seeds are the resampling unit |
| Multiple comparisons | E4, E6 | Not corrected. Every reported difference is either a full tie or a sweep (10/10 or 15/15 seeds), so the uncorrected and corrected conclusions match |
