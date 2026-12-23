# Test history and execution knowledge

- History lines (`ava-vplan-history/1.0`, one JSON object per line in `history.jsonl` next to the plans): test, revision, outcome, duration_s, execution, campaign, changed_modules, signature. `engine.history_entries` writes them after a run; reused results are not re-added.
- What history feeds: costs (median measured duration per test, else catalog hint marked estimated, else unmeasured and the estimate is a lower bound), risk factors H1-H3 (failures, failures at revisions that changed the module, intermittency), and historical_failure links.
- What history cannot do: a failure after a change to a module is a temporal association; it raises priority and never stands as proof of cause. Missing history adds risk (M3), never removes it.
- Provenance: every history line names the Day 14 execution id; the record and its VOE assessment are in that campaign's directory.
