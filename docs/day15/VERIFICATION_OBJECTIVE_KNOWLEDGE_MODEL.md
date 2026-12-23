# Verification objective knowledge model

Source: `ava_graph/planning/knowledge.py` (`build`, `validate_catalog`), catalog schema `ava-vplan-catalog/1.0`, model schema `ava-vplan-knowledge/1.0`.

## Entities

| Entity | Where it comes from |
|---|---|
| Verification objective | catalog `objectives[]`: id, category, criticality, claim, modules, needs (`any_strength` or `exhaustive`) |
| RTL module, source file, module dependency | the RTL text at the revision (`rtl.design_index`) |
| Test, test suite (tags), testbench configuration | catalog `tests[]`: stages (Day 14 stage specs), tools, tags, `dut_top`, `independence_group` |
| Assertion / formal property | catalog `tests[].properties` (names of the harness assertions) |
| Coverage point | only when a record reports coverage (`records[].coverage`); none do yet |
| Failure signature, historical execution, design revision | history lines `ava-vplan-history/1.0` written by each run |
| Tool configuration | stage args; tool versions are in the cache identity |
| Commit, campaign, evidence artifact | git and Day 14 records |

## Objective categories

functional_correctness, interface_protocol, arithmetic_correctness, state_machine, exception_interrupt, reset_initialization, memory_behavior, pipeline_behavior, concurrency_ordering, timing_properties, safety_error_handling, integration_correctness, formal_properties. A catalog with any other category is refused.

## Relationships

TEST_VERIFIES_OBJECTIVE, TEST_EXERCISES_MODULE, TEST_DEPENDS_ON_TEST, TEST_REQUIRES_TOOL, TEST_COVERS_PROPERTY, TEST_OBSERVED_FAILURE, TEST_EXECUTED_ON_REVISION, MODULE_DEPENDS_ON_MODULE, OBJECTIVE_CONCERNS_MODULE, OBJECTIVE_REQUIRED_BY_POLICY, FAILURE_ASSOCIATED_WITH_OBJECTIVE, EXECUTION_EXERCISES_MODULE. COMMIT_MODIFIES_MODULE comes from the revision diff (`graph.export_plan`).

In the graph (`ava_graph/schema.py`) the new kinds are VerificationObjective, Tool, Property, VerificationPolicy, VerificationPlan and 15 edge kinds; existing kinds (Test, Module, Commit, Execution, Campaign, MODULE_DEPENDS_ON_MODULE) are reused.

## Basis of every link

| Basis | Meaning | Graph strength |
|---|---|---|
| measured_coverage | the run's own output reported coverage of the target | recorded |
| declared | the catalog author states it | recorded (in the catalog file) |
| recorded_execution | a sealed record lists the module's file as a source the test read | derived |
| historical_failure | the test failed at a revision that changed the module | inferred |
| inferred | a named rule (I1: `dut_top` instantiates it; I2: a failure is attributed to the test's objectives) with its limitation | inferred |

Passing does not create a link. A test name or description is never read.

## Limits

- Declared links are claims. The minicore catalog declares one module per unit test; integration tests reach children only through I1 (inferred) or, once records are loaded, through recorded reads (derived).
- No objective is "covered" by measurement in this repository; reports say module-targeted.
