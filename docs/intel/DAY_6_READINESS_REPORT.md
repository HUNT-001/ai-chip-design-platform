# Day 6 readiness report

Before building on Day 5, I checked what actually landed rather than trusting
the Day 5 reports. Checked on 2026-12-17.

## What I verified, and how

| Claim from Day 5 | How I checked | Result |
|---|---|---|
| The `ci.commit` change (#222) is merged | `git log origin/main` | Merged: `4deb8665` is in `main` at `bd2f0428` |
| CI is green on that merge | GitHub check runs for `bd2f0428` | Green: pytest on 3.10, 3.11, 3.12, Windows pytest 3.10, orchestrator smoke test |
| AVA's Forge event still matches Forge's own code | Ran `tests/test_graph_forge_contract.py` with `AVA_FORGE_DIR` pointing at a clone of Forge `482501a` (node 22) | Passed, including the live test that runs Forge's `parseReport` and `ci.js` on the exact body AVA sends |
| Forge has not moved since Day 5 | `git fetch` of the Forge repo | Still `482501a` |
| The Day 4 graph engine loads the real sample | `GraphStore.load` on the Day 4 sample graph | 14,289 nodes, 43,372 edges, 480 executions at 6 revisions, loads in about 0.7 s |
| The whole suite still passes on `main` | Full suite on the Day 6 branch (which contains `main`) | See DAY_6_VALIDATION_REPORT.md |

## What Day 5 did not finish

These are still open and Day 6 does not pretend otherwise:

- **No real Forge issue shows the commit yet.** The contract is proven by test;
  a run of a real report through Forge's demo site is still a manual step.
- **No simulator run of the seven Ibex RTL bugs.** `run_rtl_bugs.sh` needs
  Verilator and Spike on a laptop.
- **The record digest in Forge** waits on a maintainer decision, because Forge
  drops unknown `ci` keys.

## What the real data can and cannot support

The only real graph is the Day 4 sample: 480 executions of the comparator on
real Ibex/Spike traces, each with one injected trace fault. Its outcomes are
402 `fail` and 78 `incomplete`. **It has no passing execution.** So:

- a real *regression* (a pass followed by a fail at a later commit) cannot be
  found in it, and Day 6 reports zero real regression events rather than
  inventing one;
- its failures are injected trace faults, not RTL bugs, so a "root cause" on
  this data means "which recorded change explains the failure", and the
  engine says the injected fault (a configuration change) explains it;
- only 6 of its executions record which source files they read, so the
  direct RTL-impact rule (R1) has almost nothing to work with on it.

For anything that needs a pass/fail history I built a small labelled
**synthetic** scenario (`ava_graph/intel/scenarios.py`): 4 real git commits
in a temporary repository, 4 campaigns, 33 executions sealed with the real
`ava-evidence/1.0` code. Its labels are written down before any scoring, and
every result based on it is marked synthetic.

## Starting point for Day 6

- Branch `feat/regression-intelligence` from `main` at `bd2f0428`, local.
- Builds on the Day 4 graph (`ava_graph`) and the Day 3 trust states. No
  existing module is rewritten. Two existing modules get small, tested
  additions (see DAY_6_EXECUTION_REPORT.md).
- AVA side only for Forge: decision "no new Forge features before the
  Codegeist submission" holds.
