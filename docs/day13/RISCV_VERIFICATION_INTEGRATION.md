# RISC-V verification integration

**Not executed here.** Spike, a RISC-V GCC and Ibex are not in this environment, and building Spike from source was blocked in this session. Nothing below was run today.

## What exists (checked in source)

- `AGENT_C/run_iss.py`: runs Spike and writes `iss.commitlog.jsonl` through `validation/ibex/spike_to_commitlog.py`.
- `AGENT_D/compare_commitlogs.py`: commit-by-commit comparison with 11 error codes; parser and comparator tests on fixtures pass here.
- `validation/ibex/`: Ibex build and Spike scripts; `tests/test_ibex_rvfi_tracer.py` has a real-simulator test that fails here because Ibex is absent.
- My laptop (from the "AI chip design platform development" chat): Spike 1.1.1-dev, Verilator 5.020, riscv64-unknown-elf-gcc 13.2.0 with an rv32im multilib, an Ibex snapshot without .git; no fusesoc. The Ibex tracer gives no trap cause, CSR values or privilege mode.

## How it plugs into the contract

Two stage kinds, same runner:

| Kind | Command | Outputs | Verdict |
|---|---|---|---|
| `spike_run` | `spike --isa=rv32imc --priv=m -m0x20000:0x1000,0x100000:0x100000 --pc=0x100080 --log-commits prog.elf` | `iss.commitlog.jsonl` | none (reference) |
| `commitlog_compare` | `AGENT_D/compare_commitlogs.py dut.jsonl iss.jsonl` | report JSON | 0 match, 1 mismatch (error code, first PC) |

Mismatch class TEST_FAILURE with the AGENT_D error code and PC as evidence; the graph trace then runs Result → Execution → Test (program) → Revision → Commit.

Kept apart: a differential match on N programs is "differential testing", not compliance; arch-test signatures are "signature match", not compliance (its README says so); formal is its own kind.

## Setup on my laptop (WSL)

```
pip install fusesoc==2.4.7 cocotb==1.9.2
git switch feat/day13-eda-integration
bash run_tests.sh tests/test_day13_eda.py      # real-tool tests run where the tools are on PATH
bash research/day13/demo13.sh docs/day13/raw/laptop
```

The Spike stage kinds are Day 14 backlog item 1; they need one run on my laptop to check the commit-log format against AGENT_D's fixtures.
