# Provenance: tests/fixtures/rvfi/

Each `*.events.jsonl` is `rvfi_events.jsonl` exactly as the recorder `validation/ibex/rvfi/ava_rvfi_tracer.sv` wrote it: nothing is edited or trimmed. Never edit one by hand; re-record it.

Recorded 2026-12-05 under WSL (Ubuntu) on lowRISC Ibex 041098fe, simple_system, CHERIoT-capable build with CHERIoT disabled at runtime (cheriot_enable_i = off), built by `validation/ibex/build_ibex.sh` and then `validation/ibex/rvfi/build_rvfi.sh`. Tools as in `validation/ibex/PROVENANCE.md`.

```bash
bash validation/ibex/rvfi/build_rvfi.sh
riscv64-unknown-elf-gcc -march=rv32im_zicsr -mabi=ilp32 -nostdlib -static -I validation/ibex/programs -T validation/ibex/programs/link.ld <source>.S -o <name>.elf
Vibex_simple_system --term-after-cycles=100000 --meminit=ram,<name>.elf
```

Sources: `arith_branch`, `muldiv`, `loadstore` and `csr` are `validation/ibex/programs/`; `trap` and `irq` are `validation/ibex/rvfi/`. For the first four, the same run's `trace_core_00000000.log` was byte-identical to the committed `validation/ibex/fixtures/<name>.ibex.log`.

| file | sha256 |
|---|---|
| `arith_branch.events.jsonl` | `1140d44f6d51f69947b7b66ccee39a8cc3cab1d861c8f57211adcd0067cc0142` |
| `muldiv.events.jsonl` | `cf9e94200535d02bfb05b04ce2355b6efa126a87c7ef7012e0a44058eae6027a` |
| `loadstore.events.jsonl` | `4ea1df37fd01d37755c8178ded5b9d92e3b5afc327c9724978ba3655c0dbd34b` |
| `csr.events.jsonl` | `869e6a6dc510b25ec3cd2ce43e17a940cc28ce8cf05e97d1d07f8fa96a68f4d2` |
| `trap.events.jsonl` | `95ff447b53769fea0fc5756f99211b638d35899961f384a8147b63e13350c96a` |
| `irq.events.jsonl` | `10ed02a56f68cece647fd120bb1e9aedd24bf81801b1ff45cf2bee8b69d934a5` |

## trap.spike.log

The ISS side of `validation/ibex/rvfi/trap.S`, recorded 2026-12-06 with Spike 1.1.1-dev (`/usr/local/bin/spike`, sha256 `e2c2f472585620acae0915a1925e8daa8f68470edba71c0de544efb43b45c478`). Stdout was empty and Spike exited 0. `-l` is needed: without it Spike prints no exception line.

```bash
riscv64-unknown-elf-gcc -march=rv32im_zicsr -mabi=ilp32 -nostdlib -static -I validation/ibex/programs -T validation/ibex/programs/link.ld validation/ibex/rvfi/trap.S -o trap.elf
spike --isa=rv32imc --priv=m -m0x20000:0x1000,0x30000:0x1000,0x100000:0x100000 --pc=0x100080 --log-commits -l trap.elf 2> trap.spike.log
```

| file | sha256 | size |
|---|---|---|
| `trap.elf` | `ee4a6e5bde81fa6a68eb73c09594e502e91fe737bad594767be740794131f9a6` | 4976 bytes |
| loadable image of it | `82266c3c0e51a9781a19c65e368f93d46a34c23e98bdf24f8be73327084e2b30` | 208 bytes |
| `trap.spike.log` | `8789bcfbd1929897d2c21692527ab2fafa5a6ff93397801e04d6f340e5028e37` | 5049 lines, 182642 bytes |

`trap.elf`'s hash differs on a rebuild (see `tests/fixtures/spike/PROVENANCE.md`); the loadable image is the reproducible check.
