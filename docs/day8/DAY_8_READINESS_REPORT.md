# Day 8 readiness report

Checked 2026-12-18 against `main` `84788269` (merge of #226). I did not take the Day 7 summary on trust; every row below says what I actually checked.

## Recovery
- Earlier work was recovered from this project's thread history, the coordination files of Days 5–7 (kept outside the repo because they name chats), and the merged PRs. No other chat was asked anything and no work was assigned to one.
- `main` CI on `84788269`: green on Python 3.10, 3.11, 3.12, Windows 3.10 and the orchestrator smoke test (GitHub check runs, read today). No open PRs.

## Deliverables of Days 1–7
| Day | Deliverable | Where | Checked today | Status |
|---|---|---|---|---|
| 1 | Offline replay of recorded Ibex/Spike evidence; seven RTL bug patches and runner | #216, #217 | merged; their tests are in the full suite run on this branch | Works on recorded data. `run_rtl_bugs.sh` has **never run on a simulator**. |
| 1 | Six audit reports | project files `day1-audit/` | present | Done |
| 2 | Confidence never says VERIFIED on an incomplete run | #218 | in the full suite | Done |
| 3 | Evidence records, validation, trust | #219, #220 | in the full suite | Done. A SHA-256 is an integrity digest, not authenticity. |
| 4–5 | Verification graph, Forge adapter, `ci.commit` | #221, #222 | in the full suite | Done. A Forge issue showing the commit from a real report (T14) is not done. |
| 6 | Regression intelligence (`ava_graph/intel/`) | #223, fix #225 | `tests/test_intel.py` passes | Done on fixtures. Real Ibex sample has no passing runs, so no real regression event. |
| 7 | Debugging report, patches in isolation, patch validation, holdout | #226 | `tests/test_day7.py`, `tests/test_intel.py`, `tests/test_handoff_injection.py`: 73 passed on `main` | Done on the synthetic fixture. **No patch has run on Ibex.** |

## Day 7 backlog: what changed by today
| Item | State |
|---|---|
| Merge #225 and rebase Day 7 | Done (both merged Dec 18) |
| Real Ibex patch validation in WSL; Ibex runner | Not done. Needs the laptop. |
| Sandbox runners (memory, CPU, network) | Not done. The Day 8 scheduler only runs the in-process fixture; an external runner needs an explicit approval flag, which is a gate, not a sandbox. |
| Shared-include fixture | Partly: the Day 8 fixture has a `core` that instantiates every block, but tests still read their own modules, so dependency selection stays exact (named as a limit in the benchmark). |
| Control runs on real campaigns; external audit anchor; second author's faults; Forge H4; parallel validation | Not done |

## Blockers and how Day 8 handles them
- **No simulator or hardware here.** Everything Day 8 executes runs on the synthetic `tinysoc-c` fixture (Python stand-in simulator). This is stated in every report and in the results files.
- **No measured costs for real tests.** The planner refuses to invent durations; on real data most estimates would be `null` until runs record durations. Not a blocker for the code, a blocker for real-world numbers.
- **Forge feature freeze (X7).** The campaign panel is AVA-side only.
- Nothing needed isolating: no failing test on `main`.

## Result
Ready to build Day 8 on `main`. Branch: `feat/day8-campaigns`, local only.
