# Final platform status matrix

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

One status per major component. There is no overall "ready". **READY_FOR_DEMONSTRATION means demo-ready only**: the component can be shown working on the synthetic demo data or the Ibex sample. It does not mean validated, production-ready or safe for untrusted input. Statuses: READY_FOR_DEMONSTRATION, FUNCTIONAL_BUT_LIMITED, EXPERIMENTAL, PARTIALLY_IMPLEMENTED, BLOCKED, NOT_IMPLEMENTED.

| Component | Status | Why | What would move it up |
|---|---|---|---|
| End-to-end workflow (`workflow.py`) | READY_FOR_DEMONSTRATION | all 16 stages run on the synthetic project; failures block visibly; tested | a real runner (Verilator/Spike) behind the execute stage |
| Engineering workspace (`workspace.py`, `web/`) | FUNCTIONAL_BUT_LIMITED | seven panels from live data; read-only; local HTTP | identity per person, then write actions; TLS |
| Demo environment (`demo10.py`, scripts) | READY_FOR_DEMONSTRATION | fresh setup, tour and clean reproduce the recorded statuses | — |
| Evidence provenance (`ava_evidence`) | READY_FOR_DEMONSTRATION | records, seals, validation; real runs here | signing (authenticity) |
| Trust assessment | READY_FOR_DEMONSTRATION | states, rules and reasons on every record | independent checks in real campaigns |
| Verification graph | READY_FOR_DEMONSTRATION | ingest, queries, reconcile; real Ibex sample loads and answers | — |
| Regression intelligence | FUNCTIONAL_BUT_LIMITED | correct on synthetic history; refuses to call failures regressions without a baseline | a passing Ibex baseline (round 3) |
| Root-cause analysis | FUNCTIONAL_BUT_LIMITED | graded hypotheses with supporting and contradicting evidence; synthetic only | real failures with reproductions |
| Test recommendations and risk | FUNCTIONAL_BUT_LIMITED | evidence paths per recommendation | real campaign history |
| Campaign planning and scheduling | FUNCTIONAL_BUT_LIMITED | plans, approvals, budgets, adaptive rules, recovery; fixture runner only | Ibex campaign runner (laptop) |
| Patch generation | EXPERIMENTAL | revert of a suspect commit's hunks only | other strategies, real defects |
| Patch validation | FUNCTIONAL_BUT_LIMITED | isolated worktrees, control comparison, refs unchanged; fixture runner only | a real runner; Ibex patch check |
| AVA orchestrator and agents | EXPERIMENTAL | pure-Python suites and CI smoke pass; no simulator run in Days 1–10 | tandem runs on the laptop |
| Comparator | FUNCTIONAL_BUT_LIMITED | offline replay 76/76 on its fault set | #159, #160 |
| Ibex RTL bug harness (#217) | BLOCKED | needs Verilator and Spike | pre-registered run on the laptop |
| VOE research kernel | EXPERIMENTAL | on hold (#149); not wired into the workflow | your decision on the VOE hold |
| Reliability (failure classes, recovery, backup) | FUNCTIONAL_BUT_LIMITED | failure-injection tests pass | container worker; default timeouts |
| Security controls | FUNCTIONAL_BUT_LIMITED | auth, roles, limits, CSP; untrusted RTL not isolated | F1–F3 in the security assessment |
| Performance | FUNCTIONAL_BUT_LIMITED | measured to 8,000 executions; single lock | reader/writer lock, history index |
| Atlassian Forge app | BLOCKED (here) | separate repository; X7 until 22 Dec | H5 after the submission |
| Teamwork Graph | NOT_IMPLEMENTED | discussed only | — |
| Hardware validation (FPGA, Vivado) | NOT_IMPLEMENTED | never run | a board and a flow |
