# Test-to-objective mapping architecture

1. The catalog states `verifies` (objectives) and `exercises` (modules) per test, each with a basis (default `declared`). `validate_catalog` refuses unknown objectives, categories, criticalities, bases, test prerequisites and duplicate stage ids.
2. `knowledge.build` adds derived and inferred links: I1 from `dut_top` and the RTL instantiation graph; recorded reads from Day 14 records (`artifacts[]` with `base: repo, role: source`); historical failures from history lines; measured coverage from records that carry it.
3. Queries used by the planner: `test_modules(model, test, min_basis)`, `module_tests`, `objective_tests`, `objective_modules`, `history_stats`.
4. Strength ordering: measured_coverage < declared < recorded_execution < historical_failure < inferred (lower is stronger). Mandatory rule M5 uses only measured or declared links; ranking uses all of them with weights.
5. Independence: tests that share a testbench share an `independence_group`. For a critical objective the planner takes one strongest test per group (Day 14 finding: two simulators on one testbench only correlate).

Unit tests: `test_every_relation_names_its_basis_and_inferred_links_carry_their_rule`, `test_catalog_validation_lists_every_problem`, `test_history_failure_is_an_association_not_proof`, `test_tests_sharing_a_testbench_count_once_for_a_critical_objective`.
