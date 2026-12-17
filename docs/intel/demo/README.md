# Day 6 demo outputs

Regenerate every file here (byte for byte) with:

```
python -m ava_graph.intel.demos --out docs/intel/demo --sample sample_graph.json
```

`sample_graph.json` is the Day 4 real sample graph (see
`docs/graph/REPRODUCING.md`). Without `--sample`, only the `fixture` files are
written. Takes about 4 seconds.

`fixture` files come from the labelled **synthetic** scenario in
`ava_graph/intel/scenarios.py`. `real` files come from the Day 4 sample: real
comparator runs on real Ibex/Spike traces, each with one injected trace fault.

| Demo | Files |
|---|---|
| 1. Detect a regression between two executions | `demo1_fixture_compare_executions.json`, `demo1_fixture_compare_campaigns_n1_n2.json`, `demo1_fixture_regression_events.json`; real: `demo1_real_revision_series.json`, `demo1_real_compare_revisions_92a3775_a67861e.json` |
| 2. Trace a failure to RTL and evidence | `demo2_fixture_investigate_n2_t-add.json`, `demo2_fixture_explain_n2_t-add.md`, `demo2_fixture_explain_n3_t-csr.md`; real: `demo2_real_investigate.json`, `demo2_real_explain.md` |
| 3. Analyze an RTL change and recommend tests | `demo3_fixture_recommend_commit_c2.json`, `demo3_fixture_recommend_rtl_mul.json`; real: `demo3_real_recommend_ibex_load_store_unit.json` |

`fixture_commits.json` maps the fixture's commit names (c1 to c4) to their
hashes. No test was run to produce any recommendation.
