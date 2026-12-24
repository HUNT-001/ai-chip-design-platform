# Verification invalidation policy

1. Evidence is invalidated only through a file it read. A change to `mc_rst_sync.sv` leaves the ALU and FIFO evidence fresh (scenario S18; real-tool test `test_real_coverage_then_an_rtl_change_makes_it_stale`, where a FIFO edit makes t_fifo_sim STALE and leaves t_rst_sim PASS).
2. A run stage reads only its driver; its RTL dependence is through its build. A test is STALE as soon as any of its stages is. Coverage observations take the module file's hash from the build in the run's lineage.
3. A stage recorded under another configuration than the catalog's (for example run without `coverage: true`) is STALE_CONFIG for this catalog, even if it passed.
4. A tool version change invalidates only under a policy that asks for the same versions (`require_same_tool_versions`, off in policy 1.0.0).
5. Stale evidence is kept and listed, never reused because it once passed. The closure planner turns each STALE_EVIDENCE gap into a re-run.

Granularity is the file, so a comment-only edit invalidates everything that read the file. Module-level invalidation (Day 15 `revdiff`) would be finer; it is not used for evidence because a module's behaviour can depend on lines outside its body (macros, includes).
