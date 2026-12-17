# Root-cause engine

Code: `ava_graph/rootcause.py` (`report(g, failure_id, baseline_outcomes)`).
Tests: `tests/test_graph_queries.py` (root-cause cases).
Sample output from real history: `docs/graph/sample/rootcause_muldiv_x0.json`.

The report is built only from the graph. It uses the Day 4 queries (Q1
trace, Q2 regression, Q3 history) and adds no facts of its own. The same
graph and the same arguments give the same report, byte for byte.

## The twelve parts

| Part | Key | Comes from |
|---|---|---|
| 1 | `1_failure_summary` | the Failure node: type, field, instruction, step, signature |
| 2 | `2_test_and_execution` | Q1 confirmed: execution id, outcome, test, trust, what it did not observe |
| 3 | `3_source_revision` | the recorded revision, commit and whether the tree was dirty |
| 4 | `4_potentially_affected_modules` | modules in the head commit's changed files (confirmed), annotated modules (inferred), kept apart |
| 5 | `5_relevant_commits` | Q2: baseline, failing commit, commits between, the ones that changed what the run depended on; or why there are none |
| 6 | `6_related_historical_failures` | other failures with the same signature, and earlier runs of the same test with their outcomes |
| 7 | `7_supporting_evidence` | the evidence files the execution's assessment rests on |
| 8 | `8_contradictory_evidence` | a CONTRADICTORY assessment, a reproduction with another outcome, runs that contradict a commit hypothesis |
| 9 | `9_missing_information` | from Q1 and Q2, plus no baseline, not reproduced, fields not observed |
| 10 | `10_candidate_root_causes` | the hypotheses, ranked (below) |
| 11 | `11_ranking_method` | the rule, the tie rule, the authority of each question and the verdict |
| 12 | `12_next_diagnostic_steps` | concrete steps that would settle what the graph cannot |

## Hypotheses

Four kinds, each tied to the graph facts and path behind it:

| Kind | Answers | Rests on | When it appears |
|---|---|---|---|
| configuration | why it fails | recorded | the run's configuration records an injected fault |
| commit | why it changed | derived, or inferred for C3 only | a commit between baseline and failure meets C1, C2 or C3 |
| environment | why it changed | recorded | configuration, inputs or tool versions differ from the baseline |
| module | why it fails | inferred | an annotation links the failing instruction to a module |

"Why does this run fail?" and "why does this test fail now when it did not
before?" are different questions. A trace comparator finding an injected
fault answers the first and says nothing about the second. So each question
gets its own ranking, its own authority and its own verdict.

A commit hypothesis is contradicted by a run that includes the commit and
passed, or a run that does not include it and already failed with the same
signature. Both are looked up in the graph, not assumed.

## Ranking

Ordinal, printed in part 11:

1. support that is all recorded or derived comes before support that needs an
   inferred link
2. fewer contradictions first
3. more supporting facts first
4. for commits, closer to the failure first

Equal on all four means equal rank. There are no percentages or scores: the
graph has no basis for a probability, and a number would look more certain
than the evidence is.

## Verdict

For each question the verdict is `established: true` only if all of these
hold:

- the records it rests on have authority VERIFIED, SUPPORTED or FAILED. If
  the failing run or its baseline is INCOMPLETE or worse, the verdict says the
  cause cannot be established from records that weak
- at least one hypothesis has no contradiction and rests only on recorded or
  derived facts
- that hypothesis is ahead of every other one on the ranking rule. Two
  hypotheses equal on the evidence are listed, and the verdict says the
  graph cannot separate them

Even then the wording is "the best-supported explanation, not a proof".
Otherwise the verdict says the root cause cannot yet be established, and why.

Tests cover each branch: established (clean scenario), a contradicting run
at the same commit blocks it, two equal explanations, weak authority, and
determinism.

## Real example

`ibex-mut:muldiv:x0_nonzero_not_first` failing at da660a4f, baseline outcomes
`pass, incomplete` (no test in the campaign ever passes, see
GRAPH_INGESTION_IMPLEMENTATION.md):

- why it fails: the configuration records an injected `x0_nonzero_not_first`
  fault; rests on a recorded edge. The failing record is FAILED, so this one
  can be established.
- why it changed: the top commit is da660a4f (#196), which changed the
  comparator the run read. But the baseline is INCOMPLETE, so the verdict is
  not established. That is correct: an incomplete baseline cannot prove a
  regression, even when the answer matches what happened.
- next steps: run the program without the injected fault, and bisect the 7
  commits between baseline and failure (at most 3 runs).

## What it does not do

- It never treats co-occurrence as cause. Modules in the head commit are
  listed in part 4 as changed, not as suspects.
- It never raises authority. A report built on INCOMPLETE records is labelled
  INCOMPLETE.
- It does not run anything. Bisecting and reproducing are next steps for a
  person or a later tool.
