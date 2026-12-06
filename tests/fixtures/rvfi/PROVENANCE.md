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
