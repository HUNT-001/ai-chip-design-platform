# Engineering demo report

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Observed on 19 December 2026 in a 4-vCPU cloud container (Python 3.13.18), from a fresh workspace made with the documented procedure (`bash scripts/demo10.sh`). Raw outputs are in `demo/`.

**Data labels.** tinysoc-c is a synthetic design with a Python reference simulator. Every run is a real process with a sealed `ava-evidence/1.0` record, but nothing below is a Verilator, Spike, Vivado, FPGA or ASIC result. Approvals were recorded as `engineer:demo-tour` by the tour script, not by a person. The Ibex sample is genuine project data: real Ibex trace records with injected trace faults.

## Acceptance 1: fresh setup with the documented procedure

| | |
|---|---|
| Command | `bash scripts/demo10.sh /tmp/acc sample_graph.json.gz` |
| Observed | exit 0 in 29.8 s; three projects (`tinysoc-c` and `tinysoc-c-faults` with 91 executions, 8 campaigns, 7 commits each; `ibex-sample` with 14,289 nodes); reader token printed once, only its hash in `tokens.json` |
| Evidence | `demo/acceptance1_fresh_setup_and_tour_stdout.txt` (token removed) |
| Determinism | three fresh setups: identical statuses, counts, trust states and patch comparisons; scenario C ordered two equal-cost tests differently (`demo/determinism_check.json`) |

## Scenario A: verification and evidence (`alu_and`: `a & b` → `a | b`)

| Step | Observed |
|---|---|
| Revision | HEAD `2fc72990`, clean tree, changed file `rtl/alu_and.sv` against the verified revision |
| Risk | overall **medium**: `alu_and` direct (score 3, evidence complete); `core` transitive with "no test reads it, so a fault here would not be detected by the recorded tests" |
| Plan | `t-decode` (prerequisite in the catalog) and `t-and`; estimated 0.066 s from the median of measured runs |
| Approval | campaign refused to run until approved; approved by `engineer:demo-tour` |
| Execution | 3 runs (the adaptive rule added a second `t-and` at the same setup to separate a deterministic failure from a one-off): 1 passed, 2 failed, campaign COMPLETED, audit chain intact (6 entries), measured wall 0.23 s |
| Provenance | 3 of 3 records complete on 9 required fields (commit, source hashes, test id, config digest, tools, seed, exit status, environment, artifacts) |
| Evidence | trust: 1 SUPPORTED, 2 FAILED; none rejected |
| Graph | 3 records ingested; 382 → 398 nodes, 2,821 → 2,926 edges |
| Workspace | Verification and Evidence panels show the same rows (`demo/acceptance2_workspace_render.txt`) |

## Scenario B: failure intelligence

| Step | Observed |
|---|---|
| Detection | 1 regression: `t-and`, baseline `x-h-lsu-r-t-and-3` (its last passing run), cause `source_change`, file `rtl/alu_and.sv`; no failure without a baseline |
| History | the test timeline in the investigation lists every earlier `t-and` run with commit, outcome and trust |
| Graph trace | the investigation records the relationships it traversed (failure → execution → test, execution → revision → commit, failure → module ← file) |
| Hypotheses | H2 (commit `2fc72990`) **strongly_supported**: "only the source bytes differ between the baseline and the failing run … but the failing run has not been reproduced"; H1 (module, from the design annotation) **weak** |
| Missing evidence | "the failing execution has not been reproduced"; "no run isolates this commit alone" |
| Recommendation | `t-and`, mandatory, "the test regressed before when these files changed" (not executed by the report) |

The conclusion is never called confirmed: that needs a reproduction.

## Scenario C: intelligent planning (`decode` rewritten as `a ^ 0`)

| Step | Observed |
|---|---|
| Risk | overall **high**: `decode` score 5 (directly changed, intermittent reader, coverage gap) |
| Full plan | 7 tests, all **mandatory**: `t-decode`, `t-and`, `t-sll`, `t-mul`, `t-add`, `t-addi`, `t-sub` (every test that reads `decode`); each with its reason and measured cost |
| 30% budget | flagged **over budget**; all 7 kept; "mandatory tests alone need 0.367 s, over the 0.269 s budget"; a cut would leave `t-mul` unrun, which is named and not applied |

Every selected test was mandatory because each reads the changed module. The planner's `high` tier (a test that reads a module instantiating the changed one) and its `optional` tier did not appear in any plan I made on this fixture, so they are **not demonstrated**. A change to the top module `core.sv` produced an empty plan, because no test's recorded inputs include `core.sv`; the risk assessment says so ("no test reads it").

## Scenario D: controlled debugging

| Step | Observed |
|---|---|
| Proposal | revert of the suspect hunk in `rtl/alu_and.sv` (`a \| b` → `a & b`), strategy `revert-hunks`, state PROPOSED |
| Approval | validation refused until approved; approved by `engineer:demo-tour` |
| Isolation | applied in a throwaway worktree; repository refs identical before and after |
| Front end | the fixture's own front end ran and passed (not an HDL tool) |
| Runs | 22 sealed runs: 11 tests on the patched tree and 11 on the unpatched control |
| Result | `t-and` control fail → patched pass (**fixed**); the other 10 tests pass on both (**stable_pass**); no new failure |
| Status | **VALIDATED_IN_AVAILABLE_ENVIRONMENT**, `hardware_executed: false`, "simulation results only; no hardware was used" |

## Failure handling (`tinysoc-c-faults`)

| Injection | Observed |
|---|---|
| tamper_record | evidence **partial**: one record INVALID and kept out of the graph; the rest continued |
| runner_unavailable | execute **unavailable** (component_unavailable); 8 later stages **blocked**; the workspace stage still published the blockers |
| analysis_error | regression **failed** (analysis_failure); root cause and patch stages **blocked**; recommendations still ran (they need only the graph) |
| graph_unavailable | risk **failed** (component_unavailable); 12 later stages **blocked** |

## Genuine data: Ibex sample

480 executions (402 fail, 78 incomplete, **0 pass**); 0 regression events. The workflow completed `project` and `objective`, then stopped at `revision`: no repository here. A regression cannot be claimed without a passing baseline, and none is claimed.

## Acceptance 2: the workflow in the workspace

The workspace served the page with a strict CSP, refused a request without a token (401), and returned the view from the backend. `scripts/workspace_render_check.js` ran the page's own script against the live API and built all seven panels for each project with no drawing error (`demo/acceptance2_workspace_render.txt`). No screenshot was taken: there is no browser in this container.

## Acceptance 3–5

3 is scenarios B and D above. 4 is scenario C. 5 is the test-suite summary and readiness assessment in `RELEASE_CANDIDATE_ASSESSMENT.md`.

## Limits of this demonstration

Synthetic design and simulator; one small fault class (a one-expression mutation); scripted approvals; one container; no browser screenshot; no simulator or hardware.
