# Explanation for run 20261216T162535Z-398d2944282743ab

_Generated from the evidence graph. Recorded and derived items can be checked against the refs given; inferred items rest on a design table; hypotheses are candidates graded by evidence tier, not verified causes._

Test `ibex-mut:arith_branch:store_dropped_declared` at commit `a67861e0fc41`; signatures `288be51048e2`, `0577c692336f`

## What failed

- [recorded] execution 20261216T162535Z-398d2944282743ab of test ibex-mut:arith_branch:store_dropped_declared has outcome fail (exit status 1); the Day 3 trust assessment is FAILED
- [recorded] MEMMISMATCH on mem_op at step 57, instruction sw (sw x6,0(x5))
- [recorded] LENGTHMISMATCH on eof at step 58, instruction jal (no disassembly)
- [recorded] the run did not observe: field_not_reported:csrs:rtl, field_not_reported:privilege:rtl, field_not_reported:trap:rtl

## What changed

- [recorded] previous verdict: 20261216T162518Z-4cfcfa6d45a14cd6 (fail, commit 92a377510ef3)
- [derived] commit differs: ['92a377510ef31fe5b9b83b4a209af7dc1d41810d', 'a67861e0fc41938721c002c5967ff56c4b5c301f']
- [derived] sources differs: ['AGENT_D/compare_commitlogs.py']

## What could be related

- [derived] 63 other failure(s) share the exact key 288be51048e2 (tests ibex-mut:arith_branch:store_dropped_declared, ibex-mut:arith_branch:store_missing_iss, ibex-mut:arith_branch:store_missing_rtl, ibex-mut:csr:store_dropped_declared)
- [inferred] 63 other failure(s) share the normalized key MEMMISMATCH|mem_op|ibex_load_store_unit (tests ibex-mut:arith_branch:store_dropped_declared, ibex-mut:arith_branch:store_missing_iss, ibex-mut:arith_branch:store_missing_rtl, ibex-mut:csr:store_dropped_declared)
- [inferred] 119 other failure(s) share the module key ['ibex_load_store_unit'] (tests ibex-mut:arith_branch:store_address, ibex-mut:arith_branch:store_data, ibex-mut:arith_branch:store_dropped_declared, ibex-mut:arith_branch:store_missing_iss)
- [inferred] 119 other failure(s) share the module_family key ['ibex_load_store_unit'] (tests ibex-mut:arith_branch:store_address, ibex-mut:arith_branch:store_data, ibex-mut:arith_branch:store_dropped_declared, ibex-mut:arith_branch:store_missing_iss)
- [derived] 114 other failure(s) share the conditions key ibex-trace-mutations @ a67861e0fc41 (tests ibex-mut:arith_branch:extra_write, ibex-mut:arith_branch:first_register_value, ibex-mut:arith_branch:instr_word, ibex-mut:arith_branch:later_register_write)
- [derived] the same signature failed this test in 20261216T162553Z-06696852d7274eb1
- [derived] the same signature failed this test in 20261216T162610Z-03e1671c52994b90
- [derived] the same signature failed this test in 20261216T162628Z-a689933a09d14c53

## Hypotheses

Conclusion tier: **strongly_supported**. the configuration records an injected trace fault (store_dropped_declared); the failure is the comparator detecting it, not a defect observed in RTL.

- H1 [strongly_supported] the configuration records an injected trace fault (store_dropped_declared); the failure is the comparator detecting it, not a defect observed in RTL
  - why this tier: the run's configuration records an injected fault, but that record is the expected answer, not a verification: no control run without the fault passed at the same setup; the failing run has not been reproduced, so the isolation rests on one run
  - for: config.mutation = store_dropped_declared
  - missing: the failing execution has not been reproduced
  - next: re-run with the configured fault removed; the failure should disappear
- H2 [weak] the failing instruction executes in ibex_load_store_unit (rtl/ibex_load_store_unit.sv) by the design annotation
  - why this tier: rests on the design annotation (an inferred link), not on a recorded dependency
  - for: annotation link
  - for: 119 other failure(s) are annotated to this module
  - missing: the failing execution has not been reproduced; no traced dependency from the failing instruction to this module's logic
  - next: run the module's own directed tests and compare against the reference model at the failing instruction; the annotation is a design table, not a traced dependency

## Affected modules

- [inferred] ibex_load_store_unit (rtl/ibex_load_store_unit.sv) is annotated to the failing instruction

## Next tests (not run)

- [derived] mandatory: ibex-mut:arith_branch:base (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:extra_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:first_register_value (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:instr_word (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:later_register_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:long_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:long_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:missing_write_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:missing_write_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:register_name (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:short_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:short_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:spurious_store_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:store_address (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:store_data (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:store_dropped_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:store_missing_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:store_missing_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:x0_nonzero_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:arith_branch:x0_nonzero_not_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:base (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:extra_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:first_register_value (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:instr_word (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:later_register_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:long_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:long_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:missing_write_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:missing_write_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:register_name (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:short_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:short_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:spurious_store_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:store_address (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:store_data (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:store_dropped_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:store_missing_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:store_missing_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:x0_nonzero_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:csr:x0_nonzero_not_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:base (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:extra_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:first_register_value (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:instr_word (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:later_register_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:long_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:long_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:missing_write_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:missing_write_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:register_name (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:short_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:short_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:spurious_store_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:store_address (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:store_data (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:store_dropped_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:store_missing_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:store_missing_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:x0_nonzero_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:loadstore:x0_nonzero_not_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:base (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:extra_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:first_register_value (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:instr_word (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:later_register_write (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:long_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:long_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:missing_write_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:missing_write_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:register_name (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:short_log_1 (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:short_log_20pct (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:spurious_store_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:store_address (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:store_data (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:store_dropped_declared (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:store_missing_iss (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:store_missing_rtl (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:x0_nonzero_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [derived] mandatory: ibex-mut:muldiv:x0_nonzero_not_first (R1 read_changed_file (AGENT_D/compare_commitlogs.py)); diagnostic value medium
- [inferred] optional: ibex-rtl:arith_branch (no path to the change; no recorded run, so a run restores a baseline); diagnostic value low
- [inferred] optional: ibex-rtl:csr (no path to the change; no recorded run, so a run restores a baseline); diagnostic value low
- [inferred] optional: ibex-rtl:loadstore (no path to the change; no recorded run, so a run restores a baseline); diagnostic value low
- [inferred] optional: ibex-rtl:muldiv (no path to the change; no recorded run, so a run restores a baseline); diagnostic value low
- [inferred] optional: ibex-rtl:trap (no path to the change; no recorded run, so a run restores a baseline); diagnostic value low

