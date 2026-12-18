# Day 9 implementation backlog

Ordered by what unblocks the most. Times are for one person on the laptop.

| # | Item | Why | Size |
|---|---|---|---|
| 1 | Ibex campaign runner: wrap `run_ibex.sh` / `validation/ibex/*.sh`, record with `ava_evidence`, declare `external=True` so it needs `--allow-external` approval | The scheduler can only run the fixture today; this is the first step to real campaign results | half a day, plus the Ibex build |
| 2 | Record durations and source reads in every Ibex run (register T46) | Without them the planner has no measured costs (`estimated_s: null`) and rule F1 cannot fire on Ibex | 2 to 3 h |
| 3 | Run one real `changed_module` campaign on Ibex in WSL, approved by you, and ingest the records | First non-synthetic campaign; would replace fixture costs with measured ones | 1 to 2 h of laptop time |
| 4 | Sandbox runners (memory, CPU time, process count, no network) | Carried from Day 7 (S4, S5); needed before any external runner | 2 to 3 h |
| 5 | A fixture with shared includes, so dependency selection is not exact by construction | The benchmark currently flatters dependency selection | 2 h |
| 6 | Calibrate risk weights against real outcomes once round 3 data exists | Weights are hand-set today | open, needs T07 |
| 7 | API op to create a stored campaign from `plan_campaign` (still no run op) | Today only the CLI stores a campaign | 1 h |
| 8 | Anchor the campaign audit chain head outside the campaign directory, or sign it | Same weakness as Day 7 S6: someone with write access can rewrite the whole chain | 1 to 2 h |
| 9 | Forge campaign panel on `ava-triage-forge`, after M7 (Dec 21) | X7 | 1 day, Forge side |
| 10 | Read code coverage (line, branch, toggle) from Verilator into the graph | Effectiveness lists it as a gap | half a day |

Not to do: an API op that runs campaigns; running anything without a named approval; dropping a mandatory test for cost; any push or merge from the engine.
