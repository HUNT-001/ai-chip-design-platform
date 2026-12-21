# Day 12 regression test report

> Scope: local runs on this machine. CI's count is the one to quote and will come from the draft PR's checks.

## Test suite

| Run | Passed | Failed | Skipped | xfailed | Collection errors |
|---|---|---|---|---|---|
| main `6dbbf5b`, locally | 3,812 | 1 | 12 | 8 | 1 |
| Day 12 branch, locally (`bab0043`) | 3,829 | 1 | 12 | 8 | 1 |

The one failure (`tests/test_agents.py::TestAVAOrchestrator::test_ava_generate_suite_smoke`) and the collection error (`tests/test_llm_handler_narrow.py`) also happen on main: this machine lacks pytest-asyncio and httpx, which CI installs. Last CI count on main: 3,828 passed on Linux, 3,785 on Windows.

New tests: 11 in `tests/test_day12_trust_fixes.py`, 6 in `tests/test_day12_analysis_index.py`. Changed tests: `tests/test_trust_model.py` (the honest independent check now runs a second program), `tests/test_day9.py` (the memo test states the per-revision contract), `tests/test_cli_encoding_invariant.py` (lists the Day 12 scripts).

## Day 11 experiments re-run on the branch

Commands from `docs/day11/raw/manifest.json`, output compared with the Day 11 raw files by `python -m research.day12.compare_day11 DIR` (timing fields dropped). Raw: `raw/day11_rerun_branch/`, `raw/day11_rerun_main/`.

| Experiment | Branch vs Day 11 raw | Note |
|---|---|---|
| E2 campaign lifecycle | Identical verdicts on all 7 cases × 5 reps | Test order in plans varies between runs, on main too; only verdicts are compared |
| E4 regression and root cause | Identical (every count, every method, every ablation) | The history cache changed no answer |
| E6 test selection | Differs slightly | Also differs on main: costs come from measured run durations, so budgets move between runs. Main vs Day 11 at 25%: combined 0.771 vs 0.772, run_all 0.275 vs 0.296. Branch: combined 0.767, risk_weighted 0.735. |
| E7 patch validation | Identical | |
| E1 trust attacks | Changed as intended | See `VOE_TRUST_MODEL_IMPROVEMENTS.md` |

Because E6 can't separate a code change from timing noise, the answers were also compared directly: `research/day12/compare_answers.py` builds the same graphs (300 and 2,000 executions) in both checkouts and calls every analysis op twice, plus `assess_risk` for 40 modules each. The outputs are identical between main and the branch (`raw/answers_main.json`, `raw/answers_branch.json`), and each call agreed with its repeat.

## Areas checked

| Area | Result |
|---|---|
| Trust-state correctness | E1: 0 false VERIFIED; controls VERIFIED and SUPPORTED as expected |
| Evidence integrity | Every integrity attack still caught (E1) |
| Regression detection, root cause | E4 identical |
| Graph consistency | Cached answers equal a freshly loaded graph's; writes seen at once (tests) |
| Campaign planning | Identical answers (direct comparison); E6 within its own run-to-run variation |
| Patch validation | E7 identical |
| End-to-end workflow | Day 10 workflow tests pass in the full suite |
