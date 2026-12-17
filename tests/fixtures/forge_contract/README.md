# Forge contract fixtures

`golden.json` is what AVA Triage for Jira (HUNT-001/ava-triage-forge) computes
for each report in `reports/`: its status, test key, and findings (signature,
type, field, mnemonic, occurrences, labels) and the `ci` object it keeps, or
the error it raises. It was
written by running Forge's own `src/core/triage.js` with `make_golden.mjs`;
the Forge commit is recorded in the file. `tests/test_graph_forge_contract.py`
checks that `ava_graph.forge` gives the same answers.

Sources of the reports:

* `bug_report_{reg,mem,trap,reg_pass}.json`: copied unchanged from the Forge
  repository's `fixtures/` at the commit in `golden.json`.
* `campaign_arith_branch_*.json`: comparator output from the Day 4 Ibex
  campaign at revision da660a4f, test group `arith_branch`. The `base` report
  compares the real Ibex trace with the Spike trace; every other one compares
  a trace with an injected fault (named by the file) and is not an RTL bug.
  The two `long_log_*` reports are left out for size.
* `ci_*.json` and `bad_ci_*.json`: `bug_report_reg.json` with a `ci` object
  added by hand, to check Forge's CI provenance rules (`src/core/ci.js`):
  kept fields, dropped unknown keys, empty values, and four rejections.
* `bad_*.json` (the others): four small malformed bodies written by hand to
  check the rejection rules.

Each entry also records the `ci` object Forge keeps (`null` when none).

To regenerate after a Forge change:

    AVA_FORGE_DIR=../ava-triage-forge node tests/fixtures/forge_contract/make_golden.mjs
