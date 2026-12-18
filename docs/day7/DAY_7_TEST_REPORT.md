# Day 7 test report

Environment: Linux container, Python 3.13.18, branch `feat/day7-debugging`
(stacked on `fix/intel-baseline-overclaims`, PR #225). No Verilator, Spike,
Vivado or FPGA is installed here; nothing below used them.

## Executed today

| Suite | Command | Result | Raw |
|---|---|---|---|
| Day 7 and intel tests | `python -m pytest tests/test_day7.py tests/test_intel.py -v` | **67 passed** (18 new, 49 intel) in 10 s | `raw/pytest_day7_intel.txt` |
| Full suite, Day 6 command | `python -m pytest tests/ AGENT_C AGENT_D AGENT_E --ignore=tests/test_agents.py --ignore=tests/test_llm_handler_narrow.py -q -p no:cacheprovider` | **3231 passed, 0 failed**, 11 skipped, 8 xfailed, 5 min 53 s | `raw/pytest_full_tail.txt` |
| The excluded agents file | `python -m pytest tests/test_agents.py -q` | 499 passed, **1 failed**, 1 skipped | `raw/pytest_test_agents_tail.txt` |

The one failure, `test_ava_generate_suite_smoke`, also fails on unmodified
`main` (4bbaf028) in this container; it is environmental and not caused by
Day 7. `tests/test_llm_handler_narrow.py` is still excluded (it needs `httpx`,
which is not installed and which I did not install).

Main at 4bbaf028 gave 3209 passed with the same command; the 22 extra tests are
the 18 in `test_day7.py` plus 4 added to `test_intel.py` (in #225 and today).

## New tests (`tests/test_day7.py`)

| Test | What it checks |
|---|---|
| `test_engine_does_not_import_the_fixture_or_the_scorer` | AST check: no engine module imports the generator, scorer or demos |
| `test_saved_graph_carries_no_ground_truth` | leakage check is empty on a real graph and fires on a planted marker |
| `test_score_counts_each_cell` | TP/FP/TN/FN and confirmed precision on a hand-made case |
| `test_separated_failure_episodes` | `_separated`: a clean pass splits episodes; a dirty pass does not |
| `test_debug_report_has_every_step_and_an_audit_trail` | steps 1 to 8, audit trail, diagnostic tests not executed, correct commit |
| `test_missing_provenance_is_never_decisive` | dirty run gives insufficient evidence |
| `test_unreproduced_cause_is_not_confirmed` | confirmed only with a reproduction |
| `test_proposal_record_and_isolation` | required fields; isolation leaves every ref unchanged; audit chain ok |
| `test_state_machine_needs_a_named_engineer` | no approval by `system`; no accept before validation; no manual validate |
| `test_unsafe_diffs_are_flagged` | `..`, `.git`, new files, test scripts and `.py` files are rejected |
| `test_validation_of_a_good_patch` | refused before approval; then VALIDATED, targeted fail to pass, no new failure, refs unchanged, branches removed, accept recorded |
| `test_tampered_and_stale_patches_are_rejected` | digest mismatch and non-applying diff give PATCH_REJECTED |
| `test_log_tampering_is_detected` | an edited audit entry breaks the chain and `load` refuses |
| `test_no_runner_gives_not_tested_and_a_handoff` | PATCH_NOT_TESTED, state stays approved, accept refused, script has no push or merge |
| `test_configuration_conclusion_gives_no_source_patch` | no patch from a configuration conclusion |
| `test_api_ops_roles` | reader can read; reader cannot decide; admin decision returns pushed/merged false; double approval refused; bad patch id refused |
| `test_forge_debug_panel_is_read_only_and_bounded` | schema, label, size cap, patch listed, tampered patch shown UNTRUSTED |
| `test_repository_hooks_never_run` | a planted `post-checkout` hook does not run during isolation |

## Executed programs other than tests

| Program | Result | Raw |
|---|---|---|
| validation, Day 7 engine, dev and holdout | holdout root cause 79/0/10/0, regression 56/0/934/0 | `raw/validation_day7_engine.*` |
| validation, Day 6 engine (`main`), dev and holdout | holdout root cause 42/0/10/37 | `raw/validation_day6_engine.*` |
| selection, seeds 101 to 105 | 25 events; dependency and Day 6 detect@1 = 1.0 | `raw/selection_seeds_101_105.*` |
| `python -m ava_graph.intel.demos7 --out docs/day7/demo --sample sample_graph.json` | all demo files | `demo/` |
| `python -m ava_graph.intel.demos --out docs/intel/demo --sample sample_graph.json` | Day 6 demos regenerated; the real sample's tier changes from confirmed to strongly supported | `docs/intel/demo/` |
| CLI smoke: `ava debug`, `patch propose`, `validate` before and after approval, `decide`, `status` | each worked; accept after PATCH_NOT_TESTED refused with exit 2 | not saved |

## Generated, not executed

* `demo/demo3_handoff_validate.sh` and every handoff the engine writes: Verilator
  lint and the Ibex build and run scripts. Not run: no Verilator here.
* Diagnostic tests in every debug report are recommendations (`executed: false`).

## Synthetic data

Every validation, selection and patch-validation number comes from the
synthetic tinysoc design and its Python reference simulator. The runs are real
processes; the design and faults are synthetic. The only real-design data used
today is the Day 4 Ibex sample graph (`sample_graph.json.gz`, SHA-256
`1c389cd4...ec74`, checked against `SHA256SUMS`), read but not re-run.
