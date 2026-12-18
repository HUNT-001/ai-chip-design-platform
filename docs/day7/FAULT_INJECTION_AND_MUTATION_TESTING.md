# Fault injection and mutation testing (Day 7 fixture)

Code: `ava_graph/intel/holdout.py`.

## The design

`tinysoc` has nine single-assign modules in `rtl/*.sv`:

| Module | Expression | Read by |
|---|---|---|
| decode | `a` | t-add, t-addi, t-sub, t-and, t-sll, t-mul |
| alu_add | `a + b` | t-add, t-addi |
| alu_sub | `a - b` | t-sub |
| alu_and | `a & b` | t-and |
| shifter | `a << (b & 31)` | t-sll |
| mul | `(a * b) & 0xFFFF` | t-mul |
| agu | `a + b` | t-lw, t-sw |
| lsu | `a` | t-lw, t-sw |
| csr | `a \| b` | t-csr |

`decode` and `agu` are the indirect cases: tests named after another module
fail when they change.

## The simulator

Each test copies the modules it reads into a run directory and runs `sim.py`, a
Python reference simulator: it parses each module's `assign` with `ast`
(arithmetic and bitwise operators only, no `eval`), chains the modules, applies
16 seeded vectors (plus an overflow vector when the configuration asks for
`check_overflow`) and compares with a reference function. The process writes a
pass or fail report and `ava_evidence` seals the record (inputs, sources,
tools, outputs, digests). A fault is a real behaviour change seen by a real
process, not a marker string.

This is a stand-in for an HDL simulator. It has no clock, no X values and no
timing.

## Mutation operators

From `MUTATIONS`: `+` to `-`, `^`, `|`; `-` to `+`, `^`; `&` to `|`, `^`;
`|` to `&`, `^`; `<<` to `>>`; and `(expr) + 1` for any expression. A mutant is
kept only if it differs from the original on a fixed probe set
(`_differs`), so no equivalent mutant is counted as a fault. `benign_refactor`
uses a known-equivalent rewrite (`a + b` to `b + a`) to test the opposite case.

## Fault kinds per class

| Class | How it is injected |
|---|---|
| regression, multiple, unrelated_module, dependent_module, contradictory | commit one (or two) mutated module(s) |
| missing_provenance | the mutated module is written to the working tree but not committed, so the run is dirty |
| tool_change | every run records `tinysim 3.1`; the simulator is set to fail certain tests from that version |
| config_change | `check_overflow: true` for one test, which adds the overflow vector |
| seed_dependent | one extra run with seed 2 (wider vectors) that overflows `mul` |
| contradictory | an independent re-run recorded as passing |

About half the commit events also get a reproduction run of one failing test
(`reproduction.of`), which is what lets the engine reach "confirmed".

## What the ground truth records

Per test row: outcomes in both campaigns, whether it is a regression, and the
class. Per failing run: the expected answer (commit with its SHA, environment,
abstain or unknown). This is written only to `truth/`.

## Use in patch validation

The same `run_test` is the runner for patch validation (`make_runner`): it runs
a test against a patch worktree with the failing run's seed, tool and
configuration, and writes its run directory outside the worktree so the tree
stays clean. `elaborate` is the fixture's front end: one `module <name>(` per
file matching the file name, one `assign`, an expression the simulator can
parse, and shifts bounded to under 64 bits.

## Not covered

Real fault injection on Ibex exists from Day 4 (`ibex-mut:*`, trace mutations
in the comparator). Those faults are configuration-labelled, which is exactly
the case Day 7's confirmation rule addresses; they were not re-run today.
