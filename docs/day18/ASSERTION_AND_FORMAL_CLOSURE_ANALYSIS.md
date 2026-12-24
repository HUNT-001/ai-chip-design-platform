# Assertion and formal closure analysis

Gate G10 (assertions) passes only when every active assert of every harness was evaluated; a DISABLED or NOT_RUN assert is an ASSERTION_NOT_EVALUATED gap (scenario S12). Gate G11 (formal) compares each assert's result with the policy: policy 1.0.0 requires PROVEN for t_alu_formal and accepts BOUNDED_PROVEN for t_fifo_formal (depth ≥ 12) and t_ctrl_formal (depth ≥ 10), because those harnesses are bmc in the catalog. The dossier labels them `BOUNDED_PROVEN@12` / `@10`, never proven. Policy 1.1.0 (scenario S24) requires PROVEN everywhere and the same evidence becomes INCOMPLETE.

Formal properties are linked to requirements through the stage's objectives (PROPERTY_VERIFIES_OBJECTIVE), to executions (EXECUTION_EVALUATES_PROPERTY) and to counterexamples through the Day 14 RESULT_HAS_COUNTEREXAMPLE edge.

Not implemented, and never claimed: vacuity detection, assumption consistency, cover reachability. `AGENT_H/formal_analysis.py` has a `detect_vacuity` for its own expression model; it does not read SystemVerilog harnesses and was not wired in.
