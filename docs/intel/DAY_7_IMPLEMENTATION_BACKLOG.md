# Day 7 implementation backlog

Ordered by what unblocks the most. Each item says why it matters and what
"done" means. Nothing here is started.

## Needs real data first

1. **Get real pass/fail history.** Every real execution in the sample graph
   failed or was incomplete, so the regression engine has never seen a real
   regression. Round 3 on the laptop (Verilator and Spike, about 8 builds per
   run) gives passing and failing runs of the seven Ibex RTL bugs at known
   commits. Done when `regression_events` on the round 3 graph names each
   injected bug's commit, and the result is saved with its raw output.
2. **Record which source files each Ibex run reads.** Only 6 of 480 sample
   executions record source evidence, so direct impact (rule R1) and the
   `source_change` classification barely apply to Ibex. Have the campaign
   runner seal the RTL files it compiles as `source` evidence. Done when a
   change to `ibex_alu.sv` gives direct, not inferred, impact on Ibex tests.
3. **Score clustering and root-cause tiers on real labelled failures.** The
   precision and recall in `FAILURE_CLUSTERING_DESIGN.md` come from a small
   synthetic fixture and claim nothing about real accuracy. Label the round 3
   failures by hand (which bug caused each), then rerun
   `python -m ava_graph.intel.evaluate` against them.

## Engine work

4. **Undeclared inputs.** A run that reads a file it does not declare looks
   identical to one that does not. The classifier then says "unexplained"
   when the cause is an unrecorded input. Add a check in the evidence layer
   that flags reads outside the declared set (needs tracing on the laptop).
5. **Module family from the design, not names.** `module_family` clustering
   groups by the parent module in the instantiation tree; on the fixture it
   has 9 false-positive pairs. Try grouping by the pipeline stage the design
   table names, and compare on the real labels from item 3.
6. **Learned similarity, only if it beats the baseline.** Try an embedding of
   the failure context against the `normalized` and `module` levels, on the
   real labels from item 3. Keep it only if it improves F1 there; record the
   comparison either way.
7. **Bisection plan.** When a regression has several candidate commits,
   produce an ordered list of commits to test (halving the range), as a
   recommendation only. Running it needs the maintainer's yes and the laptop.
8. **Index executions by test.** Investigation and recommendation scan every
   execution of the graph, about 4 s each at 20,000 synthetic executions
   (DAY_6_VALIDATION_REPORT.md). An index from test to its executions, built
   at load, should make them depend on one test's history only. Done when the
   20,000-execution case is under 0.5 s with identical output.
9. **Coverage-aware recommendations.** Rank tests by which changed lines they
   reach once coverage is recorded. Today ranking uses dependency rules and
   history only.

## Integration

10. **Forge explanation panel**, after the Codegeist submission. The AVA side
   (`explain_signature` with `format: markdown`) is ready. Forge needs a
   read-only panel, a reader token as a secret, and an egress allow-list
   entry for wherever the graph service runs.
11. **Where the graph service runs.** Today it runs on the laptop or in CI. Forge
    needs an HTTPS address. Decide between a small always-on host and CI
    publishing explanations as artifacts.
12. **A real Forge issue that shows the commit.** The contract test passes;
    one end-to-end run through Forge's demo site is still manual.

## Housekeeping

13. Add `docs/intel/` to the docs index once the branch is merged.
14. If the explanation payload changes, bump `ava-intel-explanation/1.0` and
    update the contract test in the same change.
