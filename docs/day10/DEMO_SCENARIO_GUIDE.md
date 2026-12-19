# Demo scenario guide

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Four scenarios on the synthetic tinysoc-c project, plus failure handling and the genuine Ibex sample. Every command runs from the repository root. `W=/tmp/ava-demo`. Approvals below use `engineer:demo-tour`; use your own name when you run them by hand.

## A. Verification and evidence

Purpose: a change goes from objective to sealed, validated evidence in the graph.

```bash
python3 -m ava_graph demo setup --workspace $W
python3 -m ava_graph workflow change --workspace $W --project tinysoc-c --scenario alu_and
python3 -m ava_graph workflow start  --workspace $W --project tinysoc-c --objective "Verify the alu_and change before merge"
python3 -m ava_graph workflow run    --workspace $W --project tinysoc-c        # stops: approval awaiting
python3 -m ava_graph workflow approve --workspace $W --project tinysoc-c --by "your name"
python3 -m ava_graph workflow run    --workspace $W --project tinysoc-c        # stops: patch approval awaiting
python3 -m ava_graph workflow show   --workspace $W --project tinysoc-c --stage evidence
```

Expected: risk names `alu_and` (direct) and `core` (transitive); the plan selects `t-decode` (prerequisite) and `t-and`; the scheduler adds one repeat of the failing `t-and` (adaptive rule); 3 records, trust 1 SUPPORTED and 2 FAILED; all ingested. In the workspace: Verification and Evidence panels.

## B. Failure intelligence

Purpose: detect the failure, see its history, trace it through the graph, weigh hypotheses.

```bash
python3 -m ava_graph workflow show --workspace $W --project tinysoc-c --stage regression
python3 -m ava_graph workflow show --workspace $W --project tinysoc-c --stage root_cause
```

Expected: one regression, `t-and`, baseline = the last passing `t-and` run, cause `source_change`, file `rtl/alu_and.sv`. Root cause: two hypotheses; H2 (the commit) is `strongly_supported`, not `confirmed`, because the failing run was not reproduced in isolation; H1 (module, from the design annotation) is `weak`. In the workspace: Failure intelligence panel with supporting and contradicting evidence counts and the test timeline.

## C. Intelligent planning

Purpose: an RTL change produces a risk assessment and a prioritised campaign; a limited budget shows its effect.

```bash
python3 -m ava_graph workflow accept --workspace $W --project tinysoc-c --by "your name"
python3 -m ava_graph workflow change --workspace $W --project tinysoc-c --scenario decode
python3 -m ava_graph workflow start  --workspace $W --project tinysoc-c --objective "Plan the decode change"
python3 -m ava_graph workflow run    --workspace $W --project tinysoc-c --until plan
python3 -m ava_graph workflow start  --workspace $W --project tinysoc-c --objective "Plan the decode change at 30%" --budget-fraction 0.3
python3 -m ava_graph workflow run    --workspace $W --project tinysoc-c --until plan
python3 -m ava_graph workflow show   --workspace $W --project tinysoc-c --stage plan
```

Expected: 7 tests selected, all mandatory (every reader of `decode`), each with its reason and measured cost basis. At 30% of the measured cost the plan is flagged over budget, keeps every mandatory test, and names what a cut would leave unrun (`t-mul`, the most expensive) without applying it.

## D. Controlled debugging

Purpose: a proposed patch, its diff, validation in isolated worktrees, recorded outputs.

```bash
python3 -m ava_graph workflow show    --workspace $W --project tinysoc-c --stage patch_propose
python3 -m ava_graph workflow approve --workspace $W --project tinysoc-c --what patch --by "your name"
python3 -m ava_graph workflow run     --workspace $W --project tinysoc-c
python3 -m ava_graph workflow show    --workspace $W --project tinysoc-c --stage patch_validate
```

(Run D before C: `accept` and a new `start` replace the current workflow; earlier workflows stay readable with `view` and in the workspace.)

Expected: a revert of the suspect hunk (`a | b` → `a & b`); validation applies it in a fresh worktree, runs the front end, the targeted test, the recommended tests and every known test, each on the patched tree and on the unpatched control; `t-and` fixed, no new failure, repository refs unchanged, `hardware_executed: false`, status `VALIDATED_IN_AVAILABLE_ENVIRONMENT`.

## Failure handling

```bash
python3 -m ava_graph workflow change --workspace $W --project tinysoc-c-faults --scenario alu_and
for inj in tamper_record runner_unavailable analysis_error graph_unavailable; do
  python3 -m ava_graph workflow start --workspace $W --project tinysoc-c-faults --objective "inject $inj" --inject $inj
  python3 -m ava_graph workflow run --workspace $W --project tinysoc-c-faults
  python3 -m ava_graph workflow approve --workspace $W --project tinysoc-c-faults --by "your name" 2>/dev/null || true
  python3 -m ava_graph workflow run --workspace $W --project tinysoc-c-faults
done
```

Expected: see `DEMO_DATASET_SPECIFICATION.md`, "Failure fixtures".

## Genuine data: the Ibex sample

```bash
python3 -m ava_graph demo setup --workspace $W --ibex-graph sample_graph.json.gz   # on a clean workspace
python3 -m ava_graph workflow start --workspace $W --project ibex-sample --objective "Look for regressions"
python3 -m ava_graph workflow run   --workspace $W --project ibex-sample
```

Expected: revision `blocked` (no repository here) and everything after it blocked. Through `/api/graph` the sample answers queries; `regression_events` returns none, because no execution passes.

`python3 -m ava_graph demo tour` runs all of the above with scripted approvals and writes the observed outputs.
