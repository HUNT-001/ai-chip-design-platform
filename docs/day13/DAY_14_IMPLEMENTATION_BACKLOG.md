# Day 14 implementation backlog (after Day 13)

Day 14 already ran, so this is the follow-on list for the next round. Same rules: one issue per PR, red test first, "Refs #N", my go-ahead for each PR. It merges with `docs/day14/DAY_15_IMPLEMENTATION_BACKLOG.md`; items 1 and 2 there are done here.

| # | Item | Why | Red test first | Needs |
|---|---|---|---|---|
| 1 | `spike_run` and `commitlog_compare` stage kinds | the comparator exists; Spike is the most useful next tool | a mismatch fixture gives TEST_FAILURE with AGENT_D's error code | my laptop for the first real run |
| 2 | Cancel a running stage (kill its process group) | cancel waits for running stages today | a cancel during a 60 s stage ends it within 5 s | - |
| 3 | `sby` stage kind | sby status tokens map onto the formal rows | UNKNOWN becomes INCONCLUSIVE | sby on the runner |
| 4 | Verilator coverage (`--coverage`, `verilator_coverage`) | `supports.coverage` is false everywhere | a coverage stage records a hashed `.dat` and a Coverage node | - |
| 5 | Include directories (`+incdir+`) for Verilator and Icarus | FuseSoC cores with include files are refused today | an EDAM with an include file builds | - |
| 6 | Assertion nodes linked to modules | formal results name assertions by line only | a failing assertion links to its module | - |
| 7 | Signed records or a trusted runner | re-sealed records can be forged | `forged_outcome_resealed` is caught | design |
| 8 | Run the runner inside a container for untrusted cores | no sandbox today | - | design |
| 9 | Round 3 (Ibex RVFI) and the #217 round as campaigns | pre-registered | - | my laptop |

Still open from Day 12's list: holdout generator with dependency edges, deterministic E6 budgets, the overfitting-patch case, the checkout path at VOE intake, deterministic E2 order, removing `make push`.
