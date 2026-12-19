# Demo reproduction guide

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

How another engineer reproduces the Day 10 results from a clean checkout and checks them against the recorded outputs in `docs/day10/demo/`.

## 1. Fresh setup

```bash
git clone https://github.com/HUNT-001/ai-chip-design-platform.git && cd ai-chip-design-platform
git checkout <the Day 10 commit>
python3 -m ava_graph demo setup --workspace /tmp/ava-demo        # prints a reader token once
```

Check: the output lists `tinysoc-c` and `tinysoc-c-faults`, each with 91 executions, 8 campaigns, 7 commits.

## 2. Run the scenarios

```bash
python3 -m ava_graph demo tour --workspace /tmp/ava-demo --out /tmp/ava-demo.tour
```

Check against `docs/day10/demo/tour_brief.json` (recorded here):

| Check | Expected |
|---|---|
| Scenario A/B/D stages | all 16 `completed` |
| Scenario C | 7 tests selected at full and at 30% budget; over budget flagged; `t-mul` named as what a cut would leave unrun |
| `tamper_record` | evidence `partial`; patch validation waiting for approval (the tour does not approve it) |
| `runner_unavailable` | execute `unavailable`; 8 stages after it `blocked` |
| `analysis_error` | regression `failed`; root cause, patch propose, patch validate `blocked` |
| `graph_unavailable` | risk `failed`; 12 stages after it `blocked` |

Timestamps, durations, execution and campaign ids will differ; outcomes and statuses should not. If they do, compare `/tmp/ava-demo.tour/tour.json` with `docs/day10/demo/tour.json` stage by stage.

## 3. Inspect in the workspace

```bash
python3 -m ava_graph workspace --workspace /tmp/ava-demo --tokens /tmp/ava-demo/tokens.json
```

Open http://127.0.0.1:8765/, paste the token, pick `tinysoc-c`, then the first workflow ("Verify the alu_and change before merge") in the Project panel.

## 4. Run the tests

```bash
bash scripts/release_check.sh          # raw output under release-check/<time>/
python3 -m pytest tests/test_day10.py -q -p no:cacheprovider
```

## 5. Clean up

```bash
python3 -m ava_graph demo clean --workspace /tmp/ava-demo
rm -rf /tmp/ava-demo.tour /tmp/ava-demo.setup.json release-check/
```

## What will not reproduce here

Anything that needs Verilator, Spike, Vivado, the Ibex repository or an FPGA: `run_rtl_bugs.sh`, live Ibex tandem runs, a real Ibex patch validation. Those are laptop steps (see `RELEASE_CANDIDATE_ASSESSMENT.md`).
