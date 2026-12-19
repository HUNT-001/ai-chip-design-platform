# Platform demonstration script

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

A 15-minute live walk-through for an engineer or reviewer. Two terminals and a browser. Say at the start: "The design and simulator are synthetic; every run is a real process with a sealed record. Nothing here is a simulator or hardware result."

## Before (2 minutes, can be done ahead)

```bash
python3 -m ava_graph demo setup --workspace /tmp/ava-demo        # copy the reader token
python3 -m ava_graph workspace --workspace /tmp/ava-demo --tokens /tmp/ava-demo/tokens.json   # terminal 2
```

Browser: http://127.0.0.1:8765/, paste the token, pick `tinysoc-c`. Show the synthetic banner and the Project panel (91 executions of history, 7 commits).

## Scenario A — verification and evidence (4 min)

| Do | Say | Point at |
|---|---|---|
| `workflow change --scenario alu_and` | an engineer changes one module | Project panel → Recent revisions |
| `workflow start --objective "Verify the alu_and change before merge"`, `workflow run` | risk and plan, then it stops | `approval: awaiting_approval` |
| Planning panel | why these tests: `t-and` reads the file; `t-decode` is its prerequisite | reasons, cost basis |
| `workflow approve --by "<your name>"`, `workflow run` | the scheduler runs; an adaptive rule repeats the failing test | Verification panel: runs, adaptive decisions |
| Evidence panel | each record's validation, integrity, trust and the rule that set it | SUPPORTED vs FAILED |

## Scenario B — failure intelligence (3 min)

| Do | Say | Point at |
|---|---|---|
| Failure intelligence panel | a regression needs a recorded passing baseline | baseline execution, cause `source_change` |
| hypotheses table | H2 is strongly supported, not confirmed: no reproduction yet | missing evidence; supporting/contradicting counts |
| test history | every earlier run of `t-and` | trust per run |

## Scenario D — controlled debugging (3 min)

| Do | Say | Point at |
|---|---|---|
| Investigation panel | the proposed patch reverts only the suspect hunk | diff |
| `workflow approve --what patch --by "<your name>"`, `workflow run` | validation in throwaway worktrees with a control | comparisons: fixed vs stable_pass, refs unchanged, hardware_executed false |

## Scenario C — planning under a budget (2 min)

```bash
python3 -m ava_graph workflow accept --workspace /tmp/ava-demo --project tinysoc-c --by "<your name>"
python3 -m ava_graph workflow change --workspace /tmp/ava-demo --project tinysoc-c --scenario decode
python3 -m ava_graph workflow start  --workspace /tmp/ava-demo --project tinysoc-c --objective "Plan decode at 30%" --budget-fraction 0.3
python3 -m ava_graph workflow run    --workspace /tmp/ava-demo --project tinysoc-c --until plan
```

Planning panel: 7 mandatory tests, over budget, the cut named but not applied.

## Failure handling (1 min)

Pick `tinysoc-c-faults` after running `demo tour` (or the loop in the scenario guide): Audit panel lists each failed, blocked or unavailable stage with its class.

## Close

"What this shows: one workflow, explicit states, evidence you can check, nothing claimed without a baseline or a reproduction. What it does not show: a real RTL bug on real tools — that is the pre-registered laptop round next."

Clean up: `python3 -m ava_graph demo clean --workspace /tmp/ava-demo`.
