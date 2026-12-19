# Demo dataset specification

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

## Synthetic: tinysoc-c (seed 7)

| Part | Content | Source |
|---|---|---|
| Design | 10 modules (`decode`, `alu_add`, `alu_sub`, `alu_and`, `shifter`, `mul`, `agu`, `lsu`, `csr`, top `core`), one `assign` each | `campaign/bench.py`, `intel/holdout.py` |
| Simulator | `tinysim-c` 3.0, a Python reference model run as a separate process | `campaign/bench.py` (`SIM`) |
| Tests | 11 (`t-decode`, `t-agu`, `t-add`, `t-addi`, `t-sub`, `t-and`, `t-sll`, `t-mul`, `t-lw`, `t-sw`, `t-csr`), vector counts 64–40,000 | `bench.TESTS`, `bench.VECTORS` |
| Catalog | dependencies (smoke tests first), resources, sign-off tests | `bench.CATALOG` |
| History | 91 executions in 8 campaigns over 7 commits: two clean baselines, then three fault episodes (shifter mutation, 16-bit `mul` truncation, `lsu` mutation), each followed by its revert | `campaign/benchmark.history` |
| Records | `ava-evidence/1.0`, sealed, with source hashes, tool versions, seed, config digest, exit status, `isolation` | `run_and_record` |
| Nondeterminism | `t-mul` reads an operand range from an undeclared file derived from the execution id (an unrecorded factor, on purpose) | `bench.JITTERED` |

### Controlled changes (`workflow change --scenario`)

| Scenario | Change | Expected effect (label only) |
|---|---|---|
| `alu_and` | `a & b` → `a \| b` | `t-and` regresses |
| `shifter` | `<<` → `>>` | `t-sll` regresses |
| `decode` | `a` → `a ^ 0` (equivalent) | every decode reader is affected; nothing fails |
| `readme` | README only | low risk |

The expected effect is written to `labels/changes.json`. No stage reads `labels/`.

### Failure fixtures (`workflow start --inject`)

| Injection | What it does | Expected handling |
|---|---|---|
| `tamper_record` | appends a byte to one run's `bug_report.json` after sealing | evidence `partial`, that record `INVALID`, kept out of the graph |
| `runner_unavailable` | the execute stage reports no runner | execute `unavailable`, dependants `blocked` |
| `analysis_error` | the regression engine raises | regression `failed` (analysis_failure), root cause and patch `blocked`, recommend still runs |
| `graph_unavailable` | the graph snapshot is reported unreadable | risk `failed` (component_unavailable), everything after it `blocked` |

## Genuine project data: Ibex sample (optional)

| Part | Content |
|---|---|
| Records | 480 Day 4 records of real Ibex trace runs at 6 revisions, with **injected trace faults** (not RTL bugs) |
| Graph | 14,289 nodes, 43,372 edges (`sample_graph.json.gz`, SHA-256 in the Day 4 coordination folder) |
| Outcomes | 402 fail, 78 incomplete, **0 pass** |
| What it can show | graph queries, failure history, investigation tiers; it cannot show a regression, because there is no passing baseline |

The previously reported Ibex sample is used only for what it supports. Establishing a legitimate passing baseline needs a clean Ibex run on the laptop (pre-registered round 3).

## Determinism

Fixture content (design text, tests, history episodes, outcomes) is fixed by the seed. Timestamps, execution durations and the campaign/workflow ids that include a workflow id differ between runs. Three fresh setups here gave identical stage statuses, run counts, outcomes, trust states and patch comparisons; scenario C selected the same seven tests each time, with `t-add` and `t-addi` in either order because their measured costs are nearly equal (`demo/determinism_check.json`).
