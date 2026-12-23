# Day 14 test strategy

`tests/test_day14_vcampaign.py`, 22 tests.

- **Fixture runs (21 tests, no EDA tool needed).** Each stage's tool command is swapped for a small Python script that writes what the tool writes (`sim.log`, `results.xml`, `formal_result.json`, `cex.vcd`) and exits as the driver would. Everything else is real: the runner, its work directories and copy checks, `run_and_record`, the scheduler, VOE intake, analysis, the graph and the API. These are the labeled fixtures; they test behaviour (states, classifications, conflicts, objective statuses), not that something raised.
- **Real tools (1 test).** `test_real_tools_clean_and_buggy_alu` runs Verilator, Icarus, cocotb and yosys-smtbmc on the clean and the bug-injected ALU. It is skipped where the tools are missing, which is the case on CI today, so CI's count does not include it.
- **False success.** Every fixture run asserts the campaign is never VERIFIED and design correctness is NOT_CLAIMED; scenarios where the right answer is not OBJECTIVES_MET assert it is not given.
- **Regression.** The full suite runs on the branch and on its base (`DAY_14_EVALUATION_AND_LIMITATIONS.md`).

Synthetic fixtures are written by me, so passing them shows the rules do what I meant, not that they are right on real designs. Real-tool results are reported separately.
