# EDA toolchain research

"Ran here" means I ran it in this session (versions in `DAY_13_PROJECT_CONTEXT.md`). "Docs" means I read the official documentation; it was not run here.

| Tool | Interface AVA uses | Inputs | Outputs | Exit status | Licence | Here | Difficulty |
|---|---|---|---|---|---|---|---|
| Verilator | `verilator --binary --timing --top-module T -Mdir obj -D.. files -o Vtb`, then `./Vtb +verilator+seed+N` | SV/Verilog files, defines | binary, `%Error`/`%Warning` diagnostics on stderr, testbench stdout; coverage `.dat` and VCD/FST only if enabled | 0 build ok; non-zero on error; the binary exits non-zero on `$fatal` | LGPL-3.0 / Artistic-2.0 | ran here | low |
| Icarus Verilog | `iverilog -g2012 -s T -D.. -o tb.vvp files`, `vvp -n tb.vvp` | same | `.vvp`, `file:line: error:` / `syntax error` diagnostics | non-zero on error; `vvp` exit follows `$finish`/`$fatal` | GPL-2.0 | ran here | low |
| cocotb 1.9 | `cocotb.runner.get_runner(sim).build(...)` and `.test(..., results_xml=...)` | HDL sources, Python test module, seed, plusargs | JUnit XML (per-test name, time, sim_time_ns, failure message) | the runner returns normally on failing tests; the verdict is in the XML | BSD-3-Clause | ran here | medium (runner API is marked experimental; refuses `results_xml` when `PYTEST_CURRENT_TEST` is set) |
| FuseSoC 2.4 / Edalize 0.6 | `fusesoc --cores-root R run --setup --target T --tool V --build-root B VLNV` | CAPI2 `.core` | EDAM `.eda.yml` (files with types, toplevel, parameters, tool_options, vpi, hooks), exported copies under `src/<core>/` | non-zero on resolution error | BSD-2-Clause | ran here | medium |
| Yosys + yosys-smtbmc | `read_verilog -sv -formal; prep; ... write_smt2`, then `yosys-smtbmc [-i] -t D -s z3` | SV with assertions | `Status: PASSED/FAILED`, VCD counterexample (`--dump-vcd`) | non-zero on FAILED | ISC | ran here | medium |
| SymbiYosys | `sby -f job.sby`; `[options] mode/depth/timeout/expect` | `.sby` file | status PASS, FAIL, UNKNOWN, ERROR, TIMEOUT (the `expect` tokens); VCD traces when `vcd on` | "Unexpected results yield a nonzero return code" | ISC | docs ([sby reference](https://yosyshq.readthedocs.io/projects/sby/en/latest/reference.html)) | low once installed |
| Spike | `spike --isa=rv32imc -m.. --log-commits elf` | ELF | commit log on stderr | exit via `tohost` | BSD-3-Clause | docs + the repo's own parser tests; my laptop has 1.1.1-dev | medium |
| riscv-arch-test / RISCOF | target shell assembles, loads, runs and dumps a memory **signature**; compared with reference signatures from the Sail model | test suite, DUT plugin | signature files | per test | BSD-3-Clause / Apache-2.0 | docs ([arch-test README](https://github.com/riscv-non-isa/riscv-arch-test/blob/master/doc/README.adoc)) | high (toolchain + plugin) |
| Sail RISC-V | reference model, generates the arch-test reference signatures | ELF | signature, trace | | BSD-2-Clause | docs | high |
| SVA | immediate and concurrent assertions; in this flow checked by yosys-smtbmc (formal) | SV | assertion failures in the tool's log | via the tool | n/a | ran here (formal only) | depends on simulator support |
| UVM | a UVM test reports `UVM_ERROR`/`UVM_FATAL` counts in its report summary; no standard machine-readable result file | SV + UVM library | log, optional UCIS/vendor coverage | simulator-specific | Apache-2.0 (Accellera) | docs; BridgeProof (my separate repo) runs UVM on Verilator 5.054 | high; out of scope |
| Commercial simulators (Questa, VCS, Xcelium) | documented CLIs and UCIS coverage; licence-gated | | | | proprietary | not available | not attempted |

## What this means for AVA

- **The arch-test README is explicit**: passing "does not mean that the design complies with the RISC-V Architecture" and is "not a substitute for rigorous design verification". AVA reports arch-test results as signature matches, never as compliance.
- **EDAM** ([Edalize EDAM API](https://edalize.readthedocs.io/en/latest/edam/api.html)) distinguishes `vlogdefine` (compile-time define) from `vlogparam` (toplevel parameter). AVA's stages pass only `-D`, so the FuseSoC provider refuses `vlogparam` instead of turning it into a define.
- **Best next integration for AVA and the graph**: Spike commit-log comparison as a campaign stage, because the comparator (`AGENT_D`) and its tests already exist; it needs only Spike on the runner.
