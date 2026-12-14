# Provenance: validation/ibex/

Every `.log` in `fixtures/` is tool output exactly as it was written, untrimmed:

- `*.ibex.log` is Ibex's `trace_core_00000000.log`.
- `*.spike.log` is Spike's stderr.

Nothing here is hand-written except the programs, the scripts and this note. To re-record, use the commands below; never edit a log by hand. `tests/test_ibex_comparator_validation.py` checks every fixture against the sha256 values on this page.

Recorded 2026-11-22 under WSL (Ubuntu), from the repo root, at repo commit `a7fe0b0`. Criteria: #175.

## Tools

| tool | version | path |
|---|---|---|
| Ibex | lowRISC Ibex 041098fe, simple_system, CHERIoT-capable build with CHERIoT disabled at runtime (cheriot_enable_i = off). `lowRISC/ibex` commit `041098fe2380124dea536a0985cb85469fb206c4` (2026-11-20, master), cloned into `work/ibex` (gitignored) | |
| Verilator | `Verilator 5.020 2024-01-01 rev (Debian 5.020-1)` (Ibex requires >= 4.210) | `/usr/bin/verilator` |
| fusesoc / edalize | `2.4.3` / `0.6.8`, in a venv at `~/.cache/ava-ibex-venv` (outside the repo, because `tests/test_atomic_publish.py` scans every `.py` under the tree) | |
| gcc | `riscv64-unknown-elf-gcc (13.2.0-11ubuntu1+12) 13.2.0` | `/usr/bin/riscv64-unknown-elf-gcc` |
| binutils | `GNU assembler (2.42-1ubuntu1+6) 2.42` | |
| Spike | `Spike RISC-V ISA Simulator 1.1.1-dev` (first line of `spike --help`; this build has no `--version`) | `/usr/local/bin/spike` |

## Build and run

```bash
bash validation/ibex/build_ibex.sh     # clone at the pinned commit into work/ibex, fusesoc venv, Verilator build
bash validation/ibex/build_programs.sh # work/ibex_val/<name>.elf
bash validation/ibex/run_ibex.sh       # work/ibex_val/<name>.ibex.log
bash validation/ibex/run_spike.sh      # work/ibex_val/<name>.spike.log
```

**Ibex.** `build_ibex.sh` runs `fusesoc --cores-root=. run --target=sim --setup --build lowrisc:ibex:ibex_simple_system $(util/ibex_config.py small fusesoc_opts)`.

- The core is lowRISC Ibex 041098fe, simple_system, CHERIoT-capable build with CHERIoT disabled at runtime (cheriot_enable_i = off). The `small` config asks for `BaseIsaRV32I` and `-DBaseIsa=…RV32I` is passed, but `ibex_simple_system.sv:29-30` reads `` `BASE_ISA ``, which defaults to `BaseIsaRV32IorCHERIoT`, so the CHERIoT logic is in the model (`g_cheriot_ex`). `cheriot_enable_i` is tied to `IbexMuBiOff` (#207).
- The build took 7m09s wall time on `/mnt/e`.
- Ibex's pre-build check runs a bare `python3` and imports `edalize` and `packaging`, so the venv has to come first on `PATH`.
- Each program runs as `Vibex_simple_system --term-after-cycles=100000 --meminit=ram,<elf>` in its own directory.
- Every run printed `Terminating simulation by software request.` and exited 0.

**Programs.** Each is built with `riscv64-unknown-elf-gcc -march=rv32im_zicsr -mabi=ilp32 -nostdlib -static -T validation/ibex/programs/link.ld`.

- There are no compressed instructions (`.option norvc`).
- The entry is `0x00100080`.
- Every program halts by writing 1 to `0x00020008`: SimCtrl on Ibex, `tohost` on Spike.

**Spike.** `spike --isa=rv32imc --priv=m -m0x20000:0x1000,0x100000:0x100000 --pc=0x100080 --log-commits <elf>`.

- These are the flags #175 fixed.
- Upstream's own `examples/simple_system/spike-simple-system.sh` uses `--isa=rv32imc --log-commits -l -m0x10000:0x30000,0x100000:0x100000`, with no `--pc` and no `--priv`. The `--pc` here equals the ELF entry. None of these programs touches the timer at `0x30000`.
- Spike exited 0 every time, and its stdout was empty every time.
- With `--pc`, the log has **no** boot-ROM commits; it starts at `0x00100080`.
- Each log is exactly 5000 commit lines. Most of them repeat the terminal `j .`, which Spike keeps retiring until it polls `tohost`.

| program | Ibex cycles | Ibex instructions retired (core's own counter) | trace records |
|---|---|---|---|
| arith_branch | 87 | 58 | 58 |
| muldiv | 270 | 25 | 25 |
| loadstore | 55 | 29 | 29 |
| csr | 25 | 16 | 16 |

Each Ibex trace ends at the halt store. SimCtrl calls `$finish` on it, so the `j .` after it never retires. That is #178.

**Reproducibility.** I re-recorded everything the same day from a second, independent build of the simulator, with the venv deleted and recreated, which took 4m31s. Every `.ibex.log` and `.spike.log` came out byte-identical to the fixtures, and so did every loadable image.

Rebuilding an ELF does not give the same file hash, because gcc's temporary object name lands in a `FILE` symbol. The loadable image (`objcopy -O binary`) is the reproducible check; the ELF sha256 identifies the committed file.

## Sources

| file | sha256 |
|---|---|
| programs/arith_branch.S | `2a2cb8bd83b2b1da887c971e4c20dedc6ef86c547f5ed590af2952da86fa681a` |
| programs/muldiv.S | `5c81378d0fe7519bccfe47d2721369ac55c51878baf87eadc2de1c43d5133540` |
| programs/loadstore.S | `5c2688b4df620fd7182b8b56b578bc36fdd6a3e240dd6f8a64c6ecc58df13748` |
| programs/csr.S | `53517de1bbbab44c55623e8044eea0fcd5bc997a9bb787188849268475366be4` |
| programs/common.inc | `110a55e61492dde248fb6982f7d7233f72ec4344e0400a35ff0c5c6885d6d700` |
| programs/link.ld | `670ca18d72b29f879dfefb5c51b19031650e0fab6637107d5321063669cf8518` |

## Fixtures

| file | sha256 | size |
|---|---|---|
| `arith_branch.elf` | `45ed2c9450bf05ba01c550ab1e2e8c565fb6bc0d32eab663b69da275893fe18e` | 5112 bytes |
| `muldiv.elf` | `e36b02b91f1589b59ca49c299cdb53ee2b37d14e53646094f8b34c7656a7a9b4` | 4952 bytes |
| `loadstore.elf` | `5b149677091f60e364425087ad1a5b9173c30c95ba0e56d99833695689421c80` | 8912 bytes |
| `csr.elf` | `e7657ab29f8244aa79fcd807f26c26e3b76492353c41c44217e56e8faf5af25f` | 4920 bytes |
| `arith_branch.ibex.log` | `eb1bcbedf58b597d858614c95e0a201c36760e69fd111ba6c41245571483726e` | 59 lines, 5589 bytes |
| `muldiv.ibex.log` | `882a024864fe7bf99bbaa9a078b4183d716bd0e9fd2da11974e59c6db5190024` | 26 lines, 2583 bytes |
| `loadstore.ibex.log` | `cdf40b0b10a3502b1245e497c913efb229ce4c96701b63021340d186c0dc3933` | 30 lines, 3159 bytes |
| `csr.ibex.log` | `0b658fc38f689e0ab217695ce49fdbc30d6bc8f1c5a2acbc617084f964e30fce` | 17 lines, 1517 bytes |
| `arith_branch.spike.log` | `ab4a7a850b7615f9fb24db534df7752472eec0fe085adf40ceeb08aad32c8917` | 5000 lines, 180686 bytes |
| `muldiv.spike.log` | `5488181f7696dd8d714aec6ce94d16c822ee73f1f88a68448d22e96d8aae87c2` | 5000 lines, 180386 bytes |
| `loadstore.spike.log` | `b75385f742fa8a77861dde2afe29ce87dde15b8c6d68077dc44444a3c1b5a728` | 5000 lines, 180633 bytes |
| `csr.spike.log` | `b9c76094c0985bccf52ffd2ba5f1ff659563e17222471b25c70616cccf266566` | 5000 lines, 180386 bytes |

The `.ibex.log` line counts include the tracer's header line.

| loadable image | sha256 | size |
|---|---|---|
| image of `arith_branch.elf` | `bb5e168a6bae9e80feae97cb1029b9db7dfbb77448c5e4a92b66b618e26078a9` | 332 bytes |
| image of `muldiv.elf` | `b60bc6a340aded13665661b3479271e5e29ccae42d8c11ed9a0004c0c5031867` | 232 bytes |
| image of `loadstore.elf` | `0ee55aca7bc12fce0480ec631d8a2f91922be8ccb2a772e95ed198cda3d54139` | 65552 bytes (`.text` and `.data` at `0x110000`, zero-filled between) |
| image of `csr.elf` | `bde4039095668eb0205fe1cdd999c8f76067a381b077fc6800a8e92443e77a1e` | 196 bytes |

## Trace-format notes found on the real logs

- **`auipc` capability form.** `auipc` is printed in the CHERIoT capability form, `x8=0x00110080+0x000000000`, even with CHERIoT off. `decode_cheriot_auipcc_insn` sets `CD` unconditionally. The converter reads the integer half and refuses a non-zero capability half.
- **Store data.** The tracer prints store data by `rvfi_mem_wmask`, and Ibex sets that mask by access type, not shifted by the byte offset: `sb` prints `0x??????NN` and `sh` prints `0x????NNNN`. `PA:` is the unaligned byte address. The converter takes the size from funct3 and keeps only those bytes.

## RVFI channel

`bash validation/ibex/run_ibex.sh --rvfi` is a second way to record the same programs. It does not touch the text-trace build or its outputs, so the fixtures above and #203's commands are unchanged.

- `rvfi/build_rvfi.sh` copies the fusesoc-generated sources of the build above to `work/ibex_rvfi`, appends `rvfi/ava_rvfi_tracer.sv` to the file list and runs `make`. The recorder is bound onto `ibex_core`; no Ibex RTL is edited.
- The recorder writes `rvfi_events.jsonl`; `rvfi/rvfi_to_commitlog.py` turns it into `<name>.rvfi.jsonl` (field rules: `docs/dut_commit_log.md` section 7).
- `PROGRAMS` names the programs. The default is the four above plus `rvfi/trap.S` (ecall, illegal instruction, mret) and `rvfi/irq.S` (a timer interrupt); `build_programs.sh` builds all six.
- A pair with a trap needs Spike run with `-l` as well as `--log-commits`. `run_spike_rvfi.sh` does that; `run_spike.sh` does not.
- Recorded event streams and their hashes: `tests/fixtures/rvfi/PROVENANCE.md`.

### Commands

From the repo root, into a fresh `OUT`, so that no log from an earlier run can stand in for one that failed:

```bash
export OUT=work/ibex_rvfi_val SPIKE=/usr/local/bin/spike
bash validation/ibex/build_ibex.sh
bash validation/ibex/build_programs.sh   # six ELFs
bash validation/ibex/run_ibex.sh --rvfi  # <name>.rvfi.jsonl
bash validation/ibex/run_spike_rvfi.sh   # <name>.spike_rvfi.log
for p in arith_branch muldiv loadstore csr trap irq; do
  python3 validation/ibex/spike_to_commitlog.py "$OUT/$p.spike_rvfi.log" "$OUT/$p.elf" -o "$OUT/$p.spike_rvfi.jsonl"
done
for p in arith_branch muldiv loadstore csr trap; do
  python3 validation/ibex/compare.py "$OUT/$p.rvfi.jsonl" "$OUT/$p.spike_rvfi.jsonl" -o "$OUT/$p.rvfi.verdict.json"
done
python3 validation/ibex/run_mutations.py arith_branch muldiv loadstore csr trap --channel rvfi \
  --dir "$OUT" --spike "$SPIKE" -o "$OUT/mutations_rvfi.json"
```

- `run_spike_rvfi.sh` runs `spike --isa=rv32imc --priv=m -m0x20000:0x1000,0x30000:0x1000,0x100000:0x100000 --pc=0x100080 -l --log-commits <elf>`. It checks the same sha256 pin as `run_spike.sh` (below), takes the same `--spike-sha`, records `$OUT/spike_rvfi.sha256`, and exits 1 if Spike fails on any program.
- `irq` has no Spike pair today: Spike takes its own CLINT interrupt, and `spike_to_commitlog.py` exits non-zero on it and writes nothing. That is why the last two commands list five programs. Naming `irq` there is a pair that cannot be run (`run_mutations.py` exits 3).
- No `--allowed-misses` is given here. Which misses a run may have is for that run's issue to fix beforehand.

## C2 mutation runner (round 2, #203)

`run_mutations.py` applies every row of the mutation table (`ROWS` in `tests/test_comparator_mutation_table.py`, with the length rows from `_length_rows` and the `INEXPRESSIBLE` list in `tests/test_ibex_comparator_validation.py`) to each real pair. It runs every mutant through `compare.py`'s `orchestrator` and `agent_d`, with `IBEX_RTL_ENDED` and no `--skip-fields`. It imports the rows; it does not copy them.

It reads `<program>.ibex.jsonl` and `<program>.spike.jsonl` from `--dir`, as the converters write them. Run it after the per-program loop in #203, from the repo root:

```bash
python3 validation/ibex/run_mutations.py arith_branch csr loadstore muldiv \
  --dir "$OUT" --spike "$SPIKE" -o "$OUT/mutations.json" \
  --allowed-misses privilege:orchestrator trap_cause:orchestrator trap_missing_rtl:orchestrator long_log_1:orchestrator
```

The `--allowed-misses` are exactly the `KNOWN_GAPS` entries, as `ROW:COMPARATOR`. A name that is not a table row or a comparator is refused.

- **Classes**, per (program, row, comparator):
  - `detected`: exit 1, and only exit 1.
  - `missed`: exit 0 or 3.
  - `inexpressible`: the row is in `INEXPRESSIBLE`. It is not run, and it is never counted as detected.
  - `error`: the comparator gave no verdict, or a row that `INEXPRESSIBLE` does not name could not be expressed on the pair. A row cannot be expressed if its mutant fails, changes nothing, or changes a field the Ibex header does not list.
  - The orchestrator's verdict maps `pass` → 0, `mismatch` → 1 and `incomplete` → 3.
- **The unmutated pair** is recorded as `base`, with each comparator's exit and reasons (C1).
- **Exit codes:**
  - 0: every row is detected, inexpressible, or an allowed miss.
  - 1: any other miss.
  - 3: a pair could not be run (a missing or unreadable log), or any row is `error`. A pair that cannot be run is recorded with its error, and is never counted as a miss or a detection. 3 outranks 1.
- **Output:** the JSON records the setup SHA (`git rev-parse HEAD`), the Spike binary's sha256, the program list, each input's sha256, and the exit, reasons and class for every (pair, row, comparator).
  - Keys are sorted. There are no timestamps and no paths.
  - Two runs on the same inputs are therefore byte-identical, even from different directories (C6): `cmp work/ibex_r2/run1/mutations.json work/ibex_r2/run2/mutations.json`.

### The runner on the RVFI channel

`--channel rvfi` reads `<program>.rvfi.jsonl` and `<program>.spike_rvfi.jsonl`. The classes and exit codes are as above, with two differences:

- `INEXPRESSIBLE` is the text trace's list and is not consulted: the RVFI header lists `csrs`, `priv` and `trap`, so those rows run.
- `not_applicable`: neither log of the pair holds a record of the kind the row changes (a register write, a store, a CSR write, a write to `mscratch`, a trap; `RECORD_KINDS` in the runner). The mutant is not built or run, and it does not fail the run. If either header does not list the field, if only one side holds such a record, or if the row cannot be expressed for any other reason, it is `error` (exit 3).

The JSON adds `channel`, `not_applicable` (each program/row/comparator) and `not_applicable_counts` per program. The default text channel writes the same bytes as in round 2.

## Spike binary pin

`/usr/local/bin/spike` (the Spike this page already names above, `1.1.1-dev`, no `--version`), recorded 2026-12-05:

| file | sha256 |
|---|---|
| `/usr/local/bin/spike` | `e2c2f472585620acae0915a1925e8daa8f68470edba71c0de544efb43b45c478` |

`run_spike.sh` and `run_spike_rvfi.sh` hardcode this value as `PINNED_SPIKE_SHA256` and hashes `$SPIKE` before running anything. A binary whose sha256 doesn't match is refused: a clear message to stderr naming both hashes, non-zero exit, nothing written, nothing run. To run a different, verified build (an upgrade, a second host), pass `--spike-sha <that binary's own sha256>` — the run then checks against the override instead of the pin. Either way the actual hash, the pin and any override used are recorded in `$OUT/spike.sha256` so the run can be audited afterwards. `tests/test_ibex_run_spike_sha_pin.py` covers refusal, a matching override, and a mismatched override, all against a fake stand-in binary — no Spike needed to run the test.

`run_mutations.py` never executes Spike — `--spike` there only names a path whose sha256 is read and recorded in the output JSON (see above); the binary itself is never run through it, so there's no second call site needing this check.

## Offline replay (no simulators)

`replay_evidence.py` replays the recordings above without Spike, Verilator or an Ibex build, so anyone with Python can check what the comparators conclude from them:

```bash
python3 validation/ibex/replay_evidence.py -o work/evidence
```

It first checks every fixture against the sha256 table on this page and replays nothing if one is missing or differs (exit 3). It then converts the logs with the two converters, runs the base pair and every mutation-table row through both comparators with `run_mutations.run_pair`, and writes `evidence.json` (sorted keys, no timestamps, no absolute paths, byte-identical across runs) and a static `evidence.html`. Exit codes are `run_mutations.py`'s: 0 if no row is missed, 1 if any is, 3 if the evidence cannot be read or a comparator gives no verdict. It records `simulators_run: false` and `spike_sha256: null`, because it shows what the comparators make of these logs, not that the logs are current.

## Real RTL bugs (RVFI channel)

The mutation rows edit commit logs. `rtl_bugs/` holds one-line bugs in Ibex's own RTL at the pinned commit, one patch each, and `run_rtl_bugs.sh` builds Ibex once per bug, plus once unpatched as the control. Each build is the RVFI build (`rvfi/build_rvfi.sh`'s copy of the fusesoc sources, the recorder bound in), with the patch applied to the copy of the file that the build's file list names. Ibex's own tree and build are never touched.

| bug | file | program that reaches it |
|---|---|---|
| `alu_shift_arith_on_srl` | `rtl/ibex_alu.sv` | `arith_branch` (`srli s4, a1, 3` on a1 = -7) |
| `alu_sltu_compares_signed` | `rtl/ibex_alu.sv` | `arith_branch` (`sltu s2, a1, a0`) |
| `lsu_lb_byte3_zero_extends` | `rtl/ibex_load_store_unit.sv` | `loadstore` (`lb s1, 11(s0)` loads 0xca) |
| `lsu_sb_offset1_wrong_lane` | `rtl/ibex_load_store_unit.sv` | `loadstore` (`sb a1, 1(s0)`, then `lw t0, 0(s0)`) |
| `div_by_zero_returns_zero` | `rtl/ibex_multdiv_fast.sv` | `muldiv` (`div s8, a0, zero`) |
| `csr_clear_sets_bits` | `rtl/ibex_cs_registers.sv` | `csr` (`csrrc s2, mscratch, a0`) |
| `trap_mepc_saves_next_pc` | `rtl/ibex_cs_registers.sv` | `trap` (`ecall`, then `csrr t4, mepc`) |

Run, from the repo root in WSL, after the RVFI channel's Spike side above (`<program>.spike_rvfi.jsonl` in `$OUT` for the five programs):

```bash
export OUT=work/ibex_val BUGS_OUT=work/ibex_bugs
bash validation/ibex/run_rtl_bugs.sh       # writes $BUGS_OUT/rtl_bugs.json
```

- **Judging** (`rtl_bugs.py`): a bug is caught by a comparator only if it gives exit 1 on one of the bug's target programs; exit 0 or 3 there is a miss. The unpatched control must give no exit 1 on any program. A patch that does not apply, a failed build, or a program with no verdict is an error.
- **Exit:** 0 when both comparators catch all seven bugs and the control raises nothing; 1 on any miss or false alarm; 3 on any error (3 outranks 1).
- **Cost:** eight full Verilator builds. `JOBS` (default: one job per 2 GB of free RAM, at most one per core) sets `make -j`. Builds are deleted after their programs run unless `KEEP_BUILDS=1`, so disk use stays at one build.
- **Output:** `rtl_bugs.json` records the Ibex commit, each patch's sha256, each Spike log's sha256, and every (variant, program, comparator) exit. Keys are sorted, with no timestamps and no paths.
