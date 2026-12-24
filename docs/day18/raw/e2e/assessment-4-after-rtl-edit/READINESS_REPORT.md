# Readiness dossier: minicore at dab4ad78df90

**State: INCOMPLETE** under policy minicore-readiness 1.0.0. a gate is incomplete or unknown.

This is an RTL verification readiness assessment. It is not tapeout or silicon signoff readiness, timing closure, DRC/LVS or physical verification, complete formal verification, design correctness.

Design files dirty: True. Dossier digest `2814f953794f313f`, inputs `936b284998b62594`.

## Gates

| Gate | Kind | Outcome | Why |
|---|---|---|---|
| G01-trace | traceability | PASS | every requirement in scope maps to objectives that have tests |
| G02-requirements | requirement_verification | INCOMPLETE | requirements in scope are not all verified |
| G03-mandatory-tests | mandatory_tests | INCOMPLETE | mandatory tests are protected from optimisation: each must be run on the target |
| G04-regression | regression | PASS | no test fails on the target |
| G05-evidence-complete | evidence_completeness | PASS | every verdict used has complete VOE evidence |
| G06-evidence-integrity | evidence_integrity | PASS | records and artifacts check out |
| G07-freshness | evidence_freshness | INCOMPLETE | stale evidence is not reused |
| G08-code-coverage | code_coverage | INCOMPLETE | required coverage was not measured (unknown) |
| G09-functional-coverage | functional_coverage | NOT_APPLICABLE | this policy sets no minimum for this coverage kind |
| G10-assertions | assertions | INCOMPLETE | assertions not evaluated or disabled |
| G11-formal | formal | INCOMPLETE | some properties do not reach the result the policy requires (bounded results are not counted as proofs) |
| G12-critical-defects | critical_defects | PASS | no open failure on a critical or high requirement |
| G13-gap-closure | gap_closure | INCOMPLETE | open verification gaps |
| G14-mutation | mutation | INCOMPLETE | the mutation run is not of this revision's design files |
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

- t_alu_cocotb: PASS
- t_alu_formal: PASS
- t_alu_sim: PASS
- t_ctrl_formal: STALE
- t_ctrl_sim: STALE
- t_fifo_formal: PASS
- t_fifo_sim: PASS
- t_regfile_sim: PASS
- t_rst_sim: PASS
- t_top_random_iv: STALE
- t_top_random_vl: STALE
- t_top_smoke: STALE

## Formal properties

- `phase15/formal/mc_alu_fv.sv:24`: PROVEN
- `phase15/formal/mc_ctrl_fv.sv:29`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:30`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:31`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:34`: NOT_RUN
- `phase15/formal/mc_ctrl_fv.sv:35`: NOT_RUN
- `phase15/formal/mc_fifo_fv.sv:29`: BOUNDED_PROVEN
- `phase15/formal/mc_fifo_fv.sv:30`: BOUNDED_PROVEN
- `phase15/formal/mc_fifo_fv.sv:31`: BOUNDED_PROVEN
- `phase15/formal/mc_fifo_fv.sv:34`: BOUNDED_PROVEN

## Coverage (each type separately; never averaged)

- mc_alu line: 10/10 (100.0%) verilator line points, VALID, from 3 run(s)
- mc_alu toggle: 100/100 (100.0%) verilator toggle points, VALID, from 3 run(s)
- mc_ctrl branch: 8/8 (100.0%) verilator branch points, STALE, from 3 run(s)
- mc_ctrl line: 9/10 (90.0%) verilator line points, STALE, from 3 run(s)
- mc_ctrl toggle: 312/312 (100.0%) verilator toggle points, STALE, from 3 run(s)
- mc_fifo branch: 8/8 (100.0%) verilator branch points, VALID, from 3 run(s)
- mc_fifo line: 2/2 (100.0%) verilator line points, VALID, from 3 run(s)
- mc_fifo toggle: 186/186 (100.0%) verilator toggle points, VALID, from 3 run(s)
- mc_regfile branch: 2/2 (100.0%) verilator branch points, VALID, from 3 run(s)
- mc_regfile line: 3/3 (100.0%) verilator line points, VALID, from 3 run(s)
- mc_regfile toggle: 367/399 (91.98%) verilator toggle points, VALID, from 3 run(s)
- mc_rst_sync branch: 2/2 (100.0%) verilator branch points, VALID, from 3 run(s)
- mc_rst_sync line: 1/1 (100.0%) verilator line points, VALID, from 3 run(s)
- mc_rst_sync toggle: 5/5 (100.0%) verilator toggle points, VALID, from 3 run(s)
- mc_top toggle: 310/310 (100.0%) verilator toggle points, VALID, from 2 run(s)
- tb_mc_alu branch: 2/6 (33.33%) verilator branch points, VALID, from 1 run(s)
- tb_mc_alu line: 19/19 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_alu toggle: 132/132 (100.0%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_ctrl branch: 6/10 (60.0%) verilator branch points, VALID, from 1 run(s)
- tb_mc_ctrl line: 26/26 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_ctrl toggle: 465/753 (61.75%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_fifo branch: 8/12 (66.67%) verilator branch points, VALID, from 1 run(s)
- tb_mc_fifo line: 11/11 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_fifo toggle: 67/67 (100.0%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_regfile branch: 4/8 (50.0%) verilator branch points, VALID, from 1 run(s)
- tb_mc_regfile line: 18/18 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_regfile toggle: 143/399 (35.84%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_rst_sync branch: 2/6 (33.33%) verilator branch points, VALID, from 1 run(s)
- tb_mc_rst_sync line: 10/10 (100.0%) verilator line points, VALID, from 1 run(s)
- tb_mc_rst_sync toggle: 3/3 (100.0%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_top_random branch: 7/12 (58.33%) verilator branch points, VALID, from 1 run(s)
- tb_mc_top_random line: 26/28 (92.86%) verilator line points, VALID, from 1 run(s)
- tb_mc_top_random toggle: 129/386 (33.42%) verilator toggle points, VALID, from 1 run(s)
- tb_mc_top_smoke branch: 4/10 (40.0%) verilator branch points, VALID, from 1 run(s)
- tb_mc_top_smoke line: 16/17 (94.12%) verilator line points, VALID, from 1 run(s)
- tb_mc_top_smoke toggle: 58/70 (82.86%) verilator toggle points, VALID, from 1 run(s)

## Open gaps (13)

- GAP-66f77cecb4f0 STALE_EVIDENCE [critical, mandatory] t_ctrl_formal: t_ctrl_formal has results only from changed inputs
- GAP-f8fa59011c03 STALE_EVIDENCE [critical, mandatory] t_ctrl_sim: t_ctrl_sim has results only from changed inputs
- GAP-45f534ea5985 STALE_EVIDENCE [critical, mandatory] t_top_random_iv: t_top_random_iv has results only from changed inputs
- GAP-635c1c8531b3 STALE_EVIDENCE [critical, mandatory] t_top_random_vl: t_top_random_vl has results only from changed inputs
- GAP-18cf22f249d4 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:29: no fresh, valid result of the stage that checks this harness
- GAP-9c1cf3925564 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:30: no fresh, valid result of the stage that checks this harness
- GAP-fab11532bfcb ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:31: no fresh, valid result of the stage that checks this harness
- GAP-177e3a05d0fe ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:34: no fresh, valid result of the stage that checks this harness
- GAP-3f504ae69873 ASSERTION_NOT_EVALUATED [critical] phase15/formal/mc_ctrl_fv.sv:35: no fresh, valid result of the stage that checks this harness
- GAP-169730e861fd COVERAGE_UNMEASURED [critical] mc_ctrl:branch: policy asks for branch coverage >= 80.0% of mc_ctrl; no valid fresh measurement (NOT_MEASURED)
- GAP-49d837b6173a COVERAGE_UNMEASURED [critical] mc_ctrl:line: policy asks for line coverage >= 90.0% of mc_ctrl; no valid fresh measurement (NOT_MEASURED)
- GAP-c029e0f1413a STALE_EVIDENCE [high, mandatory] t_top_smoke: t_top_smoke has results only from changed inputs
- GAP-5a8419368933 REQUIREMENT_UNMAPPED [normal] REQ-TOP-02: no catalog objective

## Waived gaps (0), not verified


## Closure plan

Runnable tests: t_ctrl_formal, t_ctrl_sim, t_top_random_iv, t_top_random_vl, t_top_smoke (about 50.0 s). Protected actions: 6. Manual actions: 1.

## Limitations

- Not claimed: tapeout or silicon signoff readiness, timing closure, DRC/LVS or physical verification, complete formal verification, design correctness.
- Coverage types not measured for at least one module: branch, condition, fsm_state, fsm_transition, functional, line, toggle.
- Formal: vacuity detection, assumption consistency analysis, cover-property reachability are not implemented.
- Waiver names are recorded claims; no identity provider authenticates them.
- Requirements and objectives are what the requirement file and catalog state; the engine cannot tell whether they are the right ones for the design.

## Reproduce

    python -m ava_graph.readiness assess --repo . --catalog phase18/catalog.json --requirements phase18/requirements.json --policy phase18/policy.json --campaigns <dir> --as-of 2026-12-24 --mutation <mutation.json>
    python -m ava_graph.readiness verify --dossier <dossier.json> (same inputs)
