# EDA coverage adapter matrix

Tool versions on the Day 18 machine: Verilator 5.020 (Debian 5.020-1), Icarus Verilog 12.0, Yosys 0.33, z3 4.8.12, cocotb 1.9.2. The table is `coverage.ADAPTERS`.

| Adapter | Tool | Measured | Not measured | Output, parsing | Revision identity |
|---|---|---|---|---|---|
| verilator_coverage_dat | Verilator 5.020 | line (v_line), branch (v_branch), toggle (v_toggle), functional (v_user, if a testbench has cover statements) | condition (v_expr is not emitted by 5.020), FSM state and transition | `coverage.dat`, text, one point per `C '…' N` line | build record's sha256 of the module file |
| icarus | iverilog 12 | none | all | none: Icarus writes no coverage database | n/a |
| cocotb_verilator | cocotb 1.9.2 | none here | all | the cocotb build does not pass `--coverage` | n/a |
| yosys_smtbmc | yosys 0.33 + z3 | property results (see FORMAL_EVIDENCE_SEMANTICS.md) | all code coverage | `formal_result.json`, `bmc.log` | harness and RTL sha256 in the record |

Functional coverage: no testbench or harness in phase15 has a `cover` statement, so no v_user point exists and the policy sets no functional minimum (gate G09 is NOT_APPLICABLE, said so in the dossier).

Reproduce: `python scripts/day18_end_to_end.py --repo <worktree> --out <dir>` (see READINESS_REPORT_REPRODUCIBILITY.md).
