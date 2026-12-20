# Release candidate verification report

> Scope: verifies the Day 10 release candidate in a cloud container with no EDA tools. The demo is synthetic plus an Ibex sample with no passing runs, so this is a demo, not validation. There is no sandbox and no project isolation.

**Candidate.** `main` at `0849ff11` (PR #234 merged), checked out as a clean detached worktree. The release candidate was not modified.

| Check | Command | Result |
|---|---|---|
| Full test suite | `bash scripts/release_check.sh` | **3,313 passed, 11 skipped, 8 xfailed, 0 failed**, in 8 min 07 s on my machine. 2 files were not run: `test_agents.py` (pytest-asyncio missing) and `test_llm_handler_narrow.py` (httpx missing). CI's count is the one to quote. |
| Count against Day 10 | — | Day 10's check at `5766333a` showed 3,312 passed. The one extra is the Windows read-only red test added in `11ef2028`. Nothing else changed. |
| Day 10 demo from scratch | `bash scripts/demo10.sh <ws> sample_graph.json.gz` | Exit 0 in 31 s. Two synthetic projects (91 executions, 8 campaigns and 7 commits each) and the Ibex sample (14,289 nodes) loaded. Scenario A completed all 16 stages, with patch validation ending in `completed`. The four failure injections gave the Day 10 states (runner_unavailable → execute `unavailable` and dependants `blocked`; analysis_error → regression `failed`; graph_unavailable → risk `failed`). |
| Demo clean | `python -m ava_graph demo clean --workspace <ws>` | removed |
| Reader token handling | setup output | Printed once. Kept out of the saved output in `raw/release_check/demo10_output.txt`. |
| Local branches | `git merge-base --is-ancestor` | All 15 branches are in `main`, so no work is stranded |
| Frozen paths | none touched by Day 11 | The research branch adds only `research/` and `docs/day11/` |

Raw output is in `docs/day11/raw/release_check/`: SUMMARY, command, environment, not_run, and the demo output with the token line removed.

## Independent findings about the candidate (from Day 11 experiments)

| Finding | Severity | Source |
|---|---|---|
| Two ways to reach VERIFIED with fabricated independence: a made-up human attestation, and the same program under another tool name | **High** for any claim built on VERIFIED | E1 |
| A record naming a commit not in the repository stays SUPPORTED | Medium | E1 |
| Analysis API ops grow superlinearly: `plan_campaign` 8.6 s and `assess_risk` 6.2 s at 32k executions; `recommend_tests` falls to 0.3 requests/s | Medium (fine for the demo, not for years of nightly runs) | E9 |
| Graph store memory about 33 KB per execution (1.06 GB at 32k) | Medium | E9 |
| Campaign lifecycle correct under 7 injected fault types | — (good) | E2 |
| 12/12 bad patches rejected by validation | — (good) | E7 |

**Verdict.** The candidate is as Day 10 described it: functional and reproducible on its fixtures. The trust-model findings mean no external statement should say "VERIFIED" means independently confirmed until Day 12 items 1–3 land.
