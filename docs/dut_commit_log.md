# DUT commit log

This is what a DUT's commit log must contain for AVA to compare it against the
ISS. It also covers what each producer in the tree can and cannot report, and
how to check a log before you compare it.

The schema is `AGENT_A/commitlog.schema.json` (2.3.0). The validator is
`AGENT_A/commitlog_validator.py`.

## 1. Two formats

A DUT log reaches AVA in one of two forms.

**COMMIT text lines on the simulator's stdout.** The orchestrator's RTL run
(`ava_patched.py`, `SpikeISS._simulate_rtl`) reads these. The format is one line per
retired instruction:

```
COMMIT pc=0x80000010 instr=0x00c58533 rd=x10 val=0x00000001
```

`rd=… val=…` is optional. The line is matched by `_DUT_COMMIT_RE`
(`AGENT_F/coverage_pipeline.py`), or by `_parse_dut_log_fallback` in
`ava_patched.py` when `coverage_pipeline` is unavailable. Text outside the
match on a line is ignored, and so are lines that do not match. Each match
becomes an entry with `pc`, `instr`, `rd` and `rd_val`.

The format can carry nothing else: no stores, no CSRs, no privilege and no
trap. Each of those is absent from every entry. In comparator terms that means
"not reported" (section 3), not "none happened". COMMIT text is not JSONL, so it
cannot carry a header (section 4).

**Canonical JSONL.** One JSON object per line, one record per retired
instruction, in program order, as the schema defines it. AGENT_D's CLI
(`AGENT_D/compare_commitlogs.py`) reads this format. The Ibex validation
converters (`validation/ibex/trace_to_commitlog.py`,
`validation/ibex/spike_to_commitlog.py`) and the Spike parser
(`AGENT_C/spike_parser.py`) write it. Everything below is about this format.

## 2. Canonical JSONL fields

**Required on every record.** These seven fields are the record's identity, and
the schema's `required` lists exactly them:

| field | meaning |
|---|---|
| `schema_version` | `"2.2.0"`; `"2.3.0"` for a log with an interrupt record; `"2.1.0"` only in a headerless (legacy) log |
| `hart` | hart id, 0 for single-core |
| `seq` | retirement sequence number, from 0, +1 per record |
| `pc` | `0x` + 8 lowercase hex digits |
| `instr` | `0x` + 8 hex digits (or 4 for `instr_width` 2) |
| `instr_width` | 4, or 2 for a compressed parcel |
| `_src` | `rtl`, `iss`, `sail` or `manual` |

**Optional: a producer reports these or leaves them out.** These are every
other record property, and the only names a header may list:

| field | what it is | compared by |
|---|---|---|
| `regs` | register delta `{"x10": "0x…"}`, at most one entry, never `x0` (but see section 3: a non-zero x0 write is kept) | both comparators |
| `csrs` | CSR delta `{"mepc": "0x…"}`, keyed by CSR name or `0x` address | both comparators (see below) |
| `mem_writes` | stores `[{addr, size, data}]`, or null | both (as "stores") |
| `priv` | `M`/`S`/`U`/`D` | both (as "privilege", see below) |
| `trap` | `{cause, tval, tvec, epc, …}` or null | both (see below) |
| `mem_reads` | loads, off by default | no |
| `cycle`, `perf_counters`, `clk_domain`, `reset_event`, `power_state`, `mem_seq`, `mem_order_tag`, `fp_regs`, `disasm`, `_run_id` | annotations for other agents | no, ignored by design |

Both comparators compare `instr` once the PCs agree, as a hex number: case, the
`0x` prefix and a compressed parcel written with 4 or 8 digits are spelling, not
a difference. A different word is a finding (`INSTRMISMATCH` in AGENT_D,
`instr_mismatch` in the orchestrator), and the rest of that record is not
compared. `instr` is required, so no header can leave it out. A record that
gives no readable word anyway (a Spike interrupt record has `instr: ""`, section
6) is handled differently by the two. The orchestrator names it
`field_not_reported:instr:<side>`, so the run is incomplete, and counts a record
with no word on either side as not compared. AGENT_D cannot read the record, so
it drops it and reports the step gap that leaves.

**Privilege and traps (#159).** Both comparators apply one rule:

- `priv` is compared on every record where both sides give it. A different mode
  is a finding.
- A trap on one side only is a finding. `"trap": null` is a report of "no trap".
- When both sides trap, cause, tval, epc and tvec are compared as hex numbers.
  A value one side does not give is "not reported" (`trap_cause`, `trap_tval`,
  `trap_pc`, `trap_tvec`).
- Under a header, `priv` or `trap` reported by one side only is
  `field_not_reported:<privilege|trap>:<side>` (exit 3).
- Nothing is compared past the first interrupt (section 7), and the CSR writes a
  trap entry performs are not compared (#190).

**Where the two differ (#214).** Both cases need two headerless logs, and both
close when an undeclared log becomes incomplete (section 9):

- **(a)** one side gives `priv` and the other does not: the orchestrator says
  nothing, AGENT_D exits 3.
- **(b)** a record has no `trap` key: the orchestrator compares no trap field
  for that record, and names it in `fields_not_compared` as
  `trap: "undeclared (legacy)"`. The verdict does not change. AGENT_D reads the
  absent key as "no trap", so a trap on the other side is a finding.

Because of (b), **a core that misses a trap passes the orchestrator** when its
log is headerless and has no `trap` key. COMMIT text is such a log. To have
traps checked, write the key on every record (`"trap": null` when none is
taken) or declare `trap` in a header.

This changes one earlier behaviour: two headerless logs that do carry `trap` are
now compared, so a run that passed with a different cause, tval, epc or tvec, or
a trap on one side only, is now a finding. The same holds for a different `priv`.

**CSR writes (#159, #173).** Both comparators apply one rule:

- A CSR write is one entry of `csrs`. A CSR is its 12-bit address: a key is a
  standard CSR name (any case, `ava_shared/csr_names.py`) or `0x` and at most
  three hex digits, so `mscratch` and `0x340` are one CSR. Values are compared
  as numbers.
- When both sides report `csrs` on a record, they must write the same CSRs
  with the same values, in any order. A different value, a CSR written on one
  side only, or a different CSR with the same value is a CSR mismatch.
- `csrs` reported by one side only is "not reported" (section 3) in AGENT_D,
  and in the orchestrator when at least one side's log has a header. Between
  two headerless logs the orchestrator says nothing about it, as before #159.
- A key that names no CSR is never read as another one (before #173 AGENT_D
  read it as address 0). It is not compared, and it is reported as
  `csr_name_unknown:<name>:<side>`, so the run is incomplete (exit 3) unless
  something else is a mismatch.
- On a record where either side traps, the orchestrator does not compare
  `csrs` and counts the record as `csrs_on_trap` in `fields_not_compared`;
  AGENT_D compares them as on any record.
- **`csrs` is explicit writes only (#190).** It holds what an explicit CSR
  instruction (opcode SYSTEM, funct3 not 0) wrote on that record, with the value
  written. The writes a trap entry performs (`mepc`, `mcause`, `mtval`,
  `mstatus`) and the `mstatus`/`mstatush` writes of an `mret` are not in
  `csrs`, and **are not compared**. A trap's cause, tval, tvec and epc are
  compared through `trap`.

Before 2.2.0 the schema also required `regs`, `csrs` and `priv`. Both
comparators already treated an absent `regs`/`csrs` as not reported (#164,
#176), and a real Ibex log has no `csrs` or `priv`. In 2.2.0 those three are
optional, and a header (section 4) says whether a producer reports them.

## 3. Reported versus absent (#164, #176)

An empty value is a report. An absent key is not.

- `"mem_writes": []` and `"csrs": {}` mean "reported, none here". In a
  headerless log, a missing key (or null, for `regs`/`csrs`/`mem_writes`)
  means "this producer did not say".
- Under a header (section 4), null on a listed field is a report, never "did
  not say" (#192). `"mem_writes": null` is "no store", and `"trap": null` is
  "no trap".
- **Exactly one side reports a field:** AGENT_D exits 3 with
  `incomplete_reasons: ["field_not_reported:<field>:<side>"]`. This covers
  register write, `csrs`, privilege, store address/data/size and trap
  cause/tval/epc/tvec. The orchestrator does the same for stores and for trap
  cause/tval/epc/tvec, and under a header for register writes, `csrs`, privilege and
  `trap`. It puts the reason in `unobserved`. Exit 3 is never a pass.
- **Neither side reports it:** the field is counted per entry in `not_compared`
  (AGENT_D) or `fields_not_compared` (orchestrator). It is not treated as equal.
- `--skip-fields` (AGENT_D) records a deliberate gap in `config.skip_fields`.
  For example, `mem_size` against Spike, or `csr_writes` against Ibex.

**The gap this format closes is `trap` (#177).** The schema text said "null (or
omitted)" means no trap, and AGENT_D reads an absent `trap` as `False`
(`AGENT_D/compare_commitlogs.py`, `CommitEntry.from_dict`). So a producer that
cannot see traps looks like a core that never traps. A headerless log has no way
to say otherwise. A header can (section 4), and AGENT_D honours it: under a
header that does not list `trap`, the trap channel is not reported. The
orchestrator honours the header too, and between two headerless logs it does
not read an absent `trap` as `False` (section 2, (b)).

### x0 (#196)

x0 reads zero architecturally. Both comparators apply one rule to it, on each
side separately:

- **x0 written with zero** is no write. It is dropped before the register
  comparison, so `{"x0": "0x00000000"}` equals `{}`.
- **x0 written non-zero** is a finding, wherever it sits in `regs` (or in a
  legacy `rd`). It is one-sided: it is reported whatever the other side says,
  even when that side reports no register writes, and it outranks "could not
  compare" (exit 1, not 3). On the RTL side it is a DUT bug. On the ISS side it
  is a reference problem, reported as `[ISS] x0 written with …`, still a
  finding and never a pass.

Producers keep a non-zero x0 write in `regs` and drop a zero one
(`validation/ibex/trace_to_commitlog.py`, and `AGENT_F/coverage_pipeline.py`'s
Spike readers, which `validation/ibex/spike_to_commitlog.py` and so
`AGENT_C/run_iss.py` use). A refusal would turn the same
evidence into "could not check", and dropping it would hide the bug. Such a
record breaks the schema's "never `x0`" on purpose: the schema says what a
correct log holds, and this record is evidence that the log is not correct.

## 4. `fields_reported`: the log header (schema 2.2.0)

A log may open with one header record. It is the first non-blank line of the
JSONL:

```json
{"_header": {"schema_version": "2.2.0", "fields_reported": ["cycle", "priv", "trap", "regs", "csrs", "mem_writes"]}}
```

The header is a line of the log, not a sidecar file or a CLI argument. Copying,
cutting or attaching a log therefore keeps its declaration. The schema defines
the header as `$defs.log_header`. `_header` holds exactly `schema_version`
(`"2.2.0"` or `"2.3.0"`) and `fields_reported`, a list of distinct names from the optional
fields in section 2. Any other key, an unknown name, an identity field such as
`pc`, a comparator label such as `stores`, `privilege` or `csr_writes`, or a
duplicate is a malformed header. Only one header is allowed, and only as the
first line. Every record under a header has the header's version.

The four rules:

1. **The list is authoritative.** A listed field missing from any record makes
   the log malformed. A field the list leaves out is not reported. Under a
   header, null is a value and absence is not: null on a listed field means
   "reported, none", never "not reported" (#192). A producer that lists `trap`
   writes `"trap": null` on every record where no trap is taken. A record with
   no `trap` key is an error, not "no trap". A producer that lists
   `mem_writes` writes `"mem_writes": null` on every non-store, since the
   schema allows no empty list. A store on the other side against that null
   is a store mismatch, a finding, and null against null is compared and
   equal. A field whose schema has no null (`regs`, `csrs`, `priv`, `disasm`,
   `_run_id`) cannot say "none" that way: under a header, null there makes the
   log malformed. `regs` and `csrs` say it as `{}`.
2. **A field one side lists and the other does not** gives exit 3 with
   `field_not_reported:<field>:<side>`. This is the existing behaviour, and the
   header makes it cover `trap` too. AGENT_D does this (PR 2 of #177). The
   orchestrator does it for `regs`, `csrs`, privilege, stores and `trap`, the
   fields it compares (PR 3 of #177, #159), and puts the reason in
   `unobserved`.
3. **A field neither side lists** is recorded in the verdict as
   `fields_not_compared`. AGENT_D does this (PR 2 of #177), and so does the
   orchestrator (PR 3 of #177). The orchestrator's `fields_not_compared`
   counts the entries for each field.
4. **A record that carries a field the list does not name** makes the log
   malformed, even when its value is null. A producer may not claim less than
   it emits.

The validator (section 8) enforces the header's shape and rules 1 and 4. Rules
2 and 3 are comparator behaviour. AGENT_D reads the header and enforces all
four: a log that breaks its header is malformed and exits 2, as unreadable
input (`AGENT_D/README.md`, section 6). The orchestrator reads it in
`SpikeISS._compare_results` (`AGENT_A/commitlog_header.py`) and enforces the same
four rules. The exit code for a malformed log is the one difference: the
orchestrator exits **3**, incomplete, because its convention is that anything it
cannot verify is incomplete. The reason in `unobserved` names the side, the line
and the field, for example `malformed_log:rtl:line7:regs`. It is never a pass and
never a finding. Nothing is compared, so a mismatch earlier in the log is not
reported either. `tests/test_comparator_differential.py` holds the two tools to
the same outcome on every case and maps AGENT_D's 2 to the orchestrator's 3.

Under a header, a producer that cannot see traps leaves `trap` out of the list
and off every record. The trap channel is then named as not reported instead of
passing as "no traps".

### What each producer declares (PR 4 of #177)

| producer | `fields_reported` |
|---|---|
| `validation/ibex/trace_to_commitlog.py` (Ibex text trace) | `cycle`, `disasm`, `mem_writes`, `regs` |
| `validation/ibex/spike_to_commitlog.py` (Spike `--log-commits`) | `csrs`, `mem_writes`, `priv`, `regs`, `trap` |
| `validation/ibex/rvfi/rvfi_to_commitlog.py` (Ibex RVFI, section 7) | `csrs`, `mem_writes`, `priv`, `regs`, `trap` |

Each list is what the source log prints (sections 6 and 7), and the CLI writes
it as the log's first line. Every listed field is on every record. A record
with no register write has `"regs": {}`. A non-store has `"mem_writes": null`,
because the schema allows no empty list. A Spike record with no trap has
`"trap": null`. In Python, `convert`/`convert_file` return the records, and
`declared_log` puts the header in front of them.

Both comparators read a declared `mem_writes: null` as "no store" (#192), so
the non-store records of two declared logs are compared and `stores` is not in
`not_compared`. When only one side has a header, its null is "no store" but
the headerless side's null is still "not reported". That pair gives
`field_not_reported:stores:<headerless side>` (exit 3). A store on the
headerless side against the declared null is a finding.

`AGENT_C/spike_parser.py` does not write a header yet. That is a separate issue.

### Interrupt records (schema 2.3.0)

An interrupt taken before an instruction ran is a record of its own:

```json
{"schema_version": "2.3.0", "hart": 0, "seq": 7, "pc": "0x001000b0", "instr": "", "instr_width": 4, "priv": "M", "trap": {"cause": "0x80000007", "epc": "0x001000b0", "is_interrupt": true, "exception_code": 7}, "regs": {}, "csrs": {}, "mem_writes": null, "_src": "rtl"}
```

`instr` is empty, because no instruction ran. `trap` has `cause` with the
interrupt bit (bit 31) and `epc`, and no `tvec`: in vectored mode mtvec's BASE
is not where an interrupt goes. `tval` is optional, and `is_interrupt`, if
given, is true. `instr_width` is still required.

Nothing else may have an empty `instr` or leave out `tvec`. An exception record
needs `cause`, `tval`, `tvec`, `epc` and an instruction word, as before. What
2.2.0 accepted is still accepted.

A producer writes 2.2.0 unless its log holds an interrupt record. Then the
header and every record are 2.3.0. Today only the RVFI converter (section 7)
writes one.

## 5. The declared halt write (#178, #180, #181)

Spike keeps retiring the program's terminal self-loop (`j .`) until it next
polls `tohost`, so its log ends in thousands of copies of one commit. A
testbench that halts on a store, as Ibex's SimCtrl does, stops before it retires
that loop at all. The RTL log is then shorter than the ISS log, and an
undeclared early end is a finding: `instruction_count_mismatch` in the
orchestrator, `LENGTHMISMATCH` (exit 1) in AGENT_D. It has to be. A core that
stops a few instructions short of a short program would otherwise pass.

**A record on one side only after the common prefix is a finding (#159),
whether it is missing or extra.** This is the same rule AGENT_D applies the
moment one reader empties while the other still has entries. In the
orchestrator this is checked once, after `align_program_end` has done its
self-loop and declared-halt alignment: if that alignment already explains the
length gap (a short RTL log, a self-loop at the wrong index, a declaration the
log does not bear out), it has already raised `instruction_count_mismatch` and
nothing else is added. If the alignment leaves the two logs at unequal lengths
with no finding of its own — a self-loop that aligns correctly but the RTL log
runs past it, or no self-loop on either side to align to — `instruction_count_mismatch`
is raised there instead. There is no length tolerance: a single extra or
missing record is caught exactly the way AGENT_D catches it, not approximately.

The DUT side can declare why its log stopped:

```json
{"reason": "halt_write", "addr": "0x00020008"}
```

The orchestrator takes this as `rtl_results["rtl_ended"]`
(`ava_patched.align_program_end`, `declared_stop_problems`). AGENT_D takes it as
`--rtl-ended '<json>'` (`CompareConfig.rtl_ended`). It is checked, never
trusted:

- the last RTL entry must be a store to `addr`;
- the ISS's terminal self-loop must start exactly where the RTL log ends, with
  only the loop and its repeats after it.

A declaration that fails a check is a finding of its own. An accepted early end
is recorded in `program_end`. The address always comes from the declaration,
never from the comparator. For Ibex, `validation/ibex/compare.py` reads it from
the programs' link script.

In 2.2.0 the declaration still travels beside the log, not in the header. The
header defines no such key and rejects one.

## 6. What Spike cannot provide

From `spike --log-commits -l` as `AGENT_F/coverage_pipeline.parse_spike_commit_log`
reads it (recorded examples: `tests/fixtures/spike/`):

- **Store size.** Spike prints the address and data of a store but not its
  width. Compare with `--skip-fields mem_size`. The Ibex validation converter
  derives the size from funct3.
- **`tval`.** An exception that has one (an illegal instruction, for one) gets
  a second line, `core   0:           tval 0xc0001073`, XLEN/4 digits wide
  (riscv-isa-sim `riscv/processor.cc`, `take_trap`). The parser puts it in the
  trap of the exception line right before it; a tval line anywhere else is
  unrecognised. An `ecall` prints none, and there the converters write
  `0x00000000` (#209).
- **`tvec` at the trap.** `mtvec` is not printed at a trap, but every write to
  it is logged. The converters take the last `mtvec` logged before the
  exception line, mode bits cleared (`AGENT_F/coverage_pipeline.with_trap_vectors`).
  The orchestrator's own Spike run does not add it, so a DUT that gives `tvec`
  there is `field_not_reported:trap_tvec:iss`.
  With no `mtvec` write before the trap, `mtvec` is its reset value, which the
  log does not show. `validation/ibex/spike_to_commitlog.py` then refuses the
  log with a `ValueError` naming the epc. It does not invent a `tvec` or drop
  the trap (#184, #177).
- **Interrupts.** Spike prints an interrupt as
  `core   0: exception interrupt #<code>, epc <pc>`, with no commit line and no
  disassembly line, because the instruction at epc has not run. Recorded from
  Spike 1.1.1-dev: `exception interrupt #3, epc 0x80000028` on rv32im, and
  `epc 0x0000000080000028` on rv64im. In both runs the handler read mcause back
  as the interrupt bit OR'd with the code. The parser reads the line into a
  trap record: `cause` is `1 << (XLEN-1) | code`, `epc` is as printed, and
  `instr` is empty. XLEN comes from the epc width, which is 8 or 16 hex
  digits. An epc of any other width leaves the line unrecognised (#191).
- **`tvec` for an interrupt.** `with_trap_vectors` handles exceptions only. In
  vectored mode an interrupt goes to BASE + 4 × cause, not BASE, so an interrupt
  gets no `tvec`. The schema has a record for that since 2.3.0 (section 4), but
  `validation/ibex/spike_to_commitlog.py` does not write it: it refuses an
  interrupt with a `ValueError` naming the epc.
- **The privilege of a trapping instruction.** Spike prints an exception line
  instead of a commit line, and that line has no privilege digit. The digit on
  a commit line is the mode the instruction ran in, saved before it executes.
  So `validation/ibex/spike_to_commitlog.py` gives the trapping record the mode
  of the line before it, which is the mode the trap was taken from. If that
  line is an mret, sret, dret or mnret (each changes the mode), or is itself a
  trap, priv cannot be derived and the converter raises `ValueError` naming the
  epc. It never writes null. One case is derivable: an mret that logs mstatus
  with MPP = M. mret sets MPP to U where U exists, so M is then the only mode,
  and the trap was taken from it (#209).
- **Implicit CSR writes.** Spike logs no trap-entry write, but it does log an
  `mret`'s `c768_mstatus` and `c784_mstatush`.
  `validation/ibex/spike_to_commitlog.py` keeps `csrs` only on an explicit CSR
  instruction (section 2, #190), so those are dropped.
- **Trap lines need `-l`.** With `--log-commits` alone Spike prints no exception
  or interrupt line at all, so a pair with a trap must be recorded with `-l`.
- **Lines it does not recognise.** `validation/ibex/spike_to_commitlog.py` reads
  the log with `parse_spike_log` and refuses any line that log leaves
  unclassified, so nothing is dropped without notice. `parse_spike_commit_log`
  raises a `ValueError` naming the first such line. The orchestrator reads
  `parse_spike_log` and reports them as `iss_log:unclassified_lines_<n>`, so
  the run is incomplete (exit 3) (#158, #191).
- **`cycle` and perf counters.** An ISS has neither. It emits null, or omits
  them.
- Spike also retires the terminal self-loop until it polls `tohost` (section 5).

Spike does report register writes, CSR writes, privilege on every commit line,
stores, loads, and trap cause and epc, for exceptions and interrupts.

## 7. What Ibex's text trace cannot provide

From `ibex_tracer.sv`'s format strings, as `validation/ibex/trace_to_commitlog.py`
reads them:

- **CSR values.** The tracer prints the CSR name in the disassembly, never the
  value written. Records have no `csrs`.
- **Privilege.** No record has `priv`.
- **x0 written non-zero** is not a limit: the converter keeps it in `regs`
  (section 3), and x0 written with zero (as the tracer prints for `jalr x0`)
  is dropped.
- **Trap cause, tval, epc.** A trapped instruction is marked `-->` and an
  interrupt `==>`, with nothing else. The converter refuses such a line rather
  than guessing.
- **Perf counters.** No record has `perf_counters`.

It does report the register write, store address and data (sub-word data
appears masked, as `store:0x??????NN`), loads (not logged by default), cycle and
disassembly. Its header lists `cycle`, `disasm`, `mem_writes` and `regs`
(section 4), so CSRs, privilege and trap are named as not reported in every
comparison.

### Ibex over RVFI

`validation/ibex/run_ibex.sh --rvfi` binds a recorder onto `ibex_core`
(`validation/ibex/rvfi/ava_rvfi_tracer.sv`; no Ibex RTL is edited) and
`rvfi_to_commitlog.py` assembles the canonical log from what it records. It
reports pc, instr, register writes, stores (only when `wmask` is not 0), the
privilege mode, explicit CSR writes with the value the register then holds, and
traps. Cause, tval and epc are taken from the `cs_registers` save event, and
`tvec` is `mtvec` with the mode bits cleared. `rvfi_intr` and `rvfi_pc_wdata`
are not used. Not compared: the implicit trap-entry and `mret` CSR writes
(section 2).

**Interrupts.** An interrupt the DUT takes is an interrupt record (section 4),
so a log that holds one is 2.3.0 throughout and validates. Both comparators compare
only what comes before the first such RTL record and report
`interrupt_timing_not_modelled`: the run is incomplete, never a pass, because
the ISS is not interrupt-injected.

## 8. How to validate a DUT log

```bash
python3 AGENT_A/commitlog_validator.py dut.commitlog.jsonl          # summary + errors
python3 AGENT_A/commitlog_validator.py dut.commitlog.jsonl --json   # full report
```

| exit | meaning |
|---|---|
| 0 | valid |
| 1 | malformed: each error names its line |
| 3 | could not validate: the log is unreadable, or `jsonschema` is missing. This is not a pass |

From Python: `validate_file(path)`, `validate_lines(lines)` or
`validate_records(objs)` in `AGENT_A/commitlog_validator.py`. Each returns
`{"valid", "errors", "fields_reported", "records", "schema_version"}`.

The validator checks:

- every record against the record schema (Draft 2020-12, via `jsonschema`);
- the header's shape, and that it is the only header and comes first;
- that every record under a header has the header's version;
- rules 1 and 4.

A line that is not JSON is an error, and so is a log with no records. Blank
lines are skipped. The validator does not check `seq` continuity or compare
anything. That is the comparators' job.

These readers read the header (PR 2 and 3 of #177). They skip it, never count
it as an instruction or a record, and hold the records to it:

- AGENT_D (`AGENT_D/compare_commitlogs.py`): see section 4.
- the orchestrator (`ava_patched.SpikeISS._compare_results`): see section 4.
  The "RTL=n ISS=m" counts and the program-end alignment (section 5) see
  records only.
- `AGENT_C/run_iss.validate_commitlog`: `seq` is counted from the first
  record, records under a header must have its version, and only a 2.3.0
  interrupt record may have an empty `instr`.
- `AGENT_A.semantic_analyzer`: `validate_record` accepts a well-formed header
  as the first record, and `SemanticAnalyzer.analyze` holds the log to it.

All four share `AGENT_A/commitlog_header.py`, except AGENT_D, which keeps its
own copy of the field lists so that it runs from any directory.
`tests/test_orchestrator_fields_reported.py` holds the copy to the schema.

The AGENT_H, AGENT_I and AGENT_K verifiers read `rtl_commit.jsonl` and
`iss_commit.jsonl` from a run directory. They do not read the header yet. A
pipeline run never hands them a commit log at all (#161). Run on their own
against a headered log, they would read the header as a record.

## 9. Legacy logs and deprecation

A log with no header is a legacy log. It is valid in 2.3.0, with records at
2.1.0, 2.2.0 or 2.3.0. It is checked against the record schema only, and the report
says `fields_reported: "undeclared"`. Comparators keep today's per-field
inference for it (section 3). AGENT_D records `"fields_reported": {"rtl": …,
"iss": …}` in its result, with `"undeclared (legacy)"` for a headerless side.
The orchestrator records the same in its comparison and in the run's metadata.
Neither reader runs the strict validator on a legacy log (#184).

Both `validation/ibex` converters write declared 2.2.0 logs (section 4).
`AGENT_C/spike_parser.py` still writes headerless 2.1.0 logs.

**Deprecation (decided).** One release after headers are supported end to end,
an undeclared log will be treated as incomplete (exit 3) rather than inferred.
That cutoff is decided but not implemented yet. For `priv` and `trap` it is
#214, and it closes the two differences in section 2.
