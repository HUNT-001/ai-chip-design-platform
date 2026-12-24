# Readiness dossier: minicore at dab4ad78df90

**State: INCOMPLETE** under policy minicore-readiness 1.0.0. a gate is incomplete or unknown.

This is an RTL verification readiness assessment. It is not tapeout or silicon signoff readiness, timing closure, DRC/LVS or physical verification, complete formal verification, design correctness.

Design files dirty: False. Dossier digest `f27454dab231193e`, inputs `28490f068a7c4973`.

## Gates

| Gate | Kind | Outcome | Why |
|---|---|---|---|
| G01-trace | traceability | PASS | every requirement in scope maps to objectives that have tests |
| G02-requirements | requirement_verification | INCOMPLETE | requirements in scope are not all verified |
| G03-mandatory-tests | mandatory_tests | INCOMPLETE | mandatory tests are protected from optimisation: each must be run on the target |
| G04-regression | regression | PASS | no test fails on the target |
| G05-evidence-complete | evidence_completeness | PASS | every verdict used has complete VOE evidence |
| G06-evidence-integrity | evidence_integrity | PASS | records and artifacts check out |
| G07-freshness | evidence_freshness | PASS | no mandatory test rests only on stale evidence |
| G08-code-coverage | code_coverage | PASS | every required metric meets its minimum |
| G09-functional-coverage | functional_coverage | NOT_APPLICABLE | this policy sets no minimum for this coverage kind |
| G10-assertions | assertions | INCOMPLETE | assertions not evaluated or disabled |
| G11-formal | formal | INCOMPLETE | some properties do not reach the result the policy requires (bounded results are not counted as proofs) |
| G12-critical-defects | critical_defects | PASS | no open failure on a critical or high requirement |
| G13-gap-closure | gap_closure | INCOMPLETE | open verification gaps |
| G14-mutation | mutation | INCOMPLETE | no mutation run was supplied |
| G15-reproducibility | reproducibility | NOT_APPLICABLE | reproduction is not part of this policy version |
| G16-human-review | human_review | NOT_APPLICABLE | engineering review comes after this assessment |

## Requirements

| Requirement | Mandatory | Mapping | Objectives |
|---|---|---|---|
| REQ-ALU-01 | True | MAPPED | mc.alu.arith, mc.alu.formal |
| REQ-CTRL-01 | True | MAPPED | mc.ctrl.fsm |
| REQ-CTRL-02 | True | MAPPED | mc.ctrl.illegal |
| REQ-FIFO-01 | True | MAPPED | mc.fifo.order, mc.fifo.protocol |
| REQ-RF-01 | True | MAPPED | mc.rf.storage |
| REQ-RF-02 | False | MAPPED | mc.rf.reset |
| REQ-RST-01 | True | MAPPED | mc.rst.sync |
| REQ-TOP-01 | True | MAPPED | mc.top.integration, mc.top.dataflow |
| REQ-TOP-02 | False | UNMAPPED |  |

## Tests on this revision

- t_alu_cocotb: NOT_EXECUTED
- t_alu_formal: NOT_EXECUTED
- t_alu_sim: PASS
- t_ctrl_formal: NOT_EXECUTED
- t_ctrl_sim: NOT_EXECUTED
- t_fifo_formal: NOT_EXECUTED
- t_fifo_sim: PASS
- t_regfile_sim: NOT_EXECUTED
- t_rst_sim: PASS
- t_top_random_iv: NOT_EXECUTED
- t_top_random_vl: NOT_EXECUTED
- t_top_smoke: PASS

## Formal properties

- `phase15/formal/mc_alu_fv.sv:24`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:29`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:30`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:31`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:34`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:35`: NOT_RUN
- `phase15/formal/mc_fifo_fv.sv:29`: NOT_RUN
- `phase15/formal/mc_fifo_fv.sv:30`: NOT_RUN
- `phase15/formal/mc_fifo_fv.sv:31`: NOT_RUN
- `phase15/formal/mc_fifo_fv.sv:34`: NOT_RUN

## Coverage (each type separately; never averaged)

- mc_alu line: 10/10 (100.0%) verilator line points, VALID, from 2 run(s)
- mc_alu toggle: 100/100 (100.0%) verilator toggle points, VALID, from 2 run(s)
- mc_ctrl branch: 8/8 (100.0%) verilator branch points, VALID, from 1 run(s)
- mc_ctrl line: 9/10 (90.0%) verilator line points, VALID, from 1 run(s)
- mc_ctrl toggle: 168/312 (53.85%) verilator toggle points, VALID, from 1 run(s)
- mc_fifo branch: 8/8 (100.0%) verilator branch points, VALID, from 2 run(s)
- mc_fifo line: 2/2 (100.0%) verilator line points, VALID, from 2 run(s)
- mc_fifo toggle: 186/186 (100.0%) verilator toggle points, VALID, from 2 run(s)
- mc_regfile branch: 2/2 (100.0%) verilator branch points, VALID, from 1 run(s)
- mc_regfile line: 3/3 (100.0%) verilator line points, VALID, from 1 run(s)
- mc_regfile toggle: 126/399 (31.58%) verilator toggle points, VALID, from 1 run(s)
- mc_rst_sync branch: 2/2 (100.0%) verilator branch points, VALID, from 2 run(s)
- mc_rst_sync line: 1/1 (100.0%) verilator line points, VALID, from 2 run(s)
- mc_rst_sync toggle: 5/5 (100.0%) verilator toggle points, VALID, from 2 run(s)
- mc_top toggle: 167/310 (53.87%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_alu branch: 2/6 (33.33%) verilator branch points, VALID, from 1 run(s)
- tb_mc_alu line: 19/19 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_alu toggle: 132/132 (100.0%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_fifo branch: 8/12 (66.67%) verilator branch points, VALID, from 1 run(s)
- tb_mc_fifo line: 11/11 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_fifo toggle: 67/67 (100.0%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_rst_sync branch: 2/6 (33.33%) verilator branch points, VALID, from 1 run(s)
- tb_mc_rst_sync line: 10/10 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_rst_sync toggle: 3/3 (100.0%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_top_smoke branch: 4/10 (40.0%) verilator branch points, VALID, from 1 run(s)
- tb_mc_top_smoke line: 16/17 (94.12%) verilator line points, VALID, from 1 run(s)
- tb_mc_top_smoke toggle: 58/70 (82.86%) verilator toggle points, VALID, from 1 run(s)

## Open gaps (22)

- GAP-756b7b66225d TEST_NOT_EXECUTED [critical, mandatory] mc.fifo.protocol:mandatory: mandatory verifying tests without a fresh pass: ['t_fifo_formal']
- GAP-b8f658be9429 TEST_NOT_EXECUTED [critical, mandatory] t_ctrl_formal: t_ctrl_formal has no result on any revision
- GAP-dbe7b7351f65 TEST_NOT_EXECUTED [critical, mandatory] t_ctrl_sim: t_ctrl_sim has no result on any revision
- GAP-4a6e9ee03382 TEST_NOT_EXECUTED [critical, mandatory] t_fifo_formal: t_fifo_formal has no result on any revision
- GAP-47c214d783fd TEST_NOT_EXECUTED [critical, mandatory] t_top_random_iv: t_top_random_iv has no result on any revision
- GAP-e9b0cbe4141f TEST_NOT_EXECUTED [critical, mandatory] t_top_random_vl: t_top_random_vl has no result on any revision
- GAP-18cf22f249d4 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:29: no fresh, valid result of the stage that checks this harness
- GAP-9c1cf3925564 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:30: no fresh, valid result of the stage that checks this harness
- GAP-fab11532bfcb ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:31: no fresh, valid result of the stage that checks this harness
- GAP-177e3a05d0fe ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:34: no fresh, valid result of the stage that checks this harness
- GAP-3f504ae69873 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:35: no fresh, valid result of the stage that checks this harness
- GAP-eefff5a1ddd6 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_fifo_fv.sv:29: no fresh, valid result of the stage that checks this harness
- GAP-f9a1b9914ff4 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_fifo_fv.sv:30: no fresh, valid result of the stage that checks this harness
- GAP-d67a64eb869b ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_fifo_fv.sv:31: no fresh, valid result of the stage that checks this harness
- GAP-0cde4105217d ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_fifo_fv.sv:34: no fresh, valid result of the stage that checks this harness
- GAP-e1dc6e2bc76d TEST_NOT_EXECUTED [high, mandatory] mc.alu.arith:mandatory: mandatory verifying tests without a fresh pass: ['t_alu_formal']
- GAP-455c7c97bf8c TEST_NOT_EXECUTED [high, mandatory] mc.ctrl.illegal:mandatory: mandatory verifying tests without a fresh pass: ['t_ctrl_formal']
- GAP-96fd4c35242b TEST_NOT_EXECUTED [high, mandatory] t_alu_cocotb: t_alu_cocotb has no result on any revision
- GAP-3e88de7634de TEST_NOT_EXECUTED [high, mandatory] t_alu_formal: t_alu_formal has no result on any revision
- GAP-21fd17fa7029 ASSERTION_NOT_EVALUATED [high] phase15/formal/mc_alu_fv.sv:24: no fresh, valid result of the stage that checks this harness
- GAP-5a8419368933 REQUIREMENT_UNMAPPED [normal] REQ-TOP-02: no catalog objective
- GAP-7264f1798279 TEST_NOT_EXECUTED [normal] t_regfile_sim: t_regfile_sim has no result on any revision

## Waived gaps (0), not verified


## Closure plan

Runnable tests: t_alu_cocotb, t_alu_formal, t_ctrl_formal, t_ctrl_sim, t_fifo_formal, t_regfile_sim, t_top_random_iv, t_top_random_vl (about 76.0 s). Protected actions: 10. Manual actions: 1.

## Limitations

- Not claimed: tapeout or silicon signoff readiness, timing closure, DRC/LVS or physical verification, complete formal verification, design correctness.
- Coverage types not measured for at least one module: condition, fsm_state, fsm_transition, functional.
- Formal: vacuity detection, assumption consistency analysis, cover-property reachability are not implemented.
- Waiver names are recorded claims; no identity provider authenticates them.
- Requirements and objectives are what the requirement file and catalog state; the engine cannot tell whether they are the right ones for the design.

## Reproduce

    python -m ava_graph.readiness assess --repo . --catalog phase18/catalog.json --requirements phase18/requirements.json --policy phase18/policy.json --campaigns <dir> --as-of 2026-12-24
    python -m ava_graph.readiness verify --dossier <dossier.json> (same inputs)
