# Formal verification integration

Kind `formal` (Day 14): `drivers/formal_drive.py` runs Yosys (`read_verilog -sv -formal`, `prep`, `write_smt2`) and yosys-smtbmc with Z3, BMC or k-induction.

| Outcome | formal_result.json | Lifecycle / result / class | Objective strength |
|---|---|---|---|
| induction closes | PROVEN | COMPLETED / PASS / NONE | exhaustive |
| BMC passes to depth | PASS | COMPLETED / PASS / NONE | bounded only (Day 14 rule: never meets an exhaustive objective) |
| counterexample | FAIL (+ cex.vcd) | COMPLETED / FAIL / PROPERTY_VIOLATION | |
| induction does not close | UNPROVEN | COMPLETED / INCONCLUSIVE / PROOF_INCONCLUSIVE | none |
| timeout | none | TIMED_OUT / NONE / TIMEOUT | none |
| read or elaboration error | ERROR | FAILED / NONE / COMPILE_ERROR or ELABORATION_ERROR | none |

So a proof failure is PROPERTY_VIOLATION, never TEST_FAILURE; a timeout is never a proof; INCONCLUSIVE never meets an objective, and no campaign state is VERIFIED (Day 14). The counterexample is a hashed output of the formal execution and Day 13 links it: `Result -RESULT_HAS_COUNTEREXAMPLE-> Evidence(cex.vcd)`. The failing result links to the design's top module (`RESULT_AFFECTS_MODULE`, inferred: it locates the failure no finer than the design).

Ran here: the buggy ALU's `fv-prove` gives PROPERTY_VIOLATION with a counterexample at a = 0xDEADBEEF (`test_real_buggy_alu_traces_and_reproduces`).

**SymbiYosys: contract only.** sby is not packaged here. Per its docs, its status tokens are pass, fail, unknown, error and timeout, and unexpected results give a non-zero exit. A future `sby` kind maps them to the rows above (UNKNOWN to INCONCLUSIVE). Assertions are named only by source line today; linking an assertion node to its module is in the Day 14 backlog.
