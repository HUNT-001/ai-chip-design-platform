# AVA → VOE integration

## Shape

```
AVA run ──► execution_record.json ──► voe/evidence_intake.py ──► store + assessment ──► VOE Evidence
 (ava_patched.py hook,                (validate, quarantine,                          (channel, status,
  or `migrate` for old runs)            assess, witnesses)                              path#sha256 witness)
```

The contract between them is the record schema (`ava-evidence/1.x`), nothing else.
AVA does not import VOE and VOE does not import AVA. VOE reads any 1.x record and
quarantines anything else.

## AVA side

- `ava_patched.py` calls `_write_execution_record()` after `_save_results()`.
  It records Verilator's version, notes that Spike has no version flag, and writes
  `execution_record.json` into the run directory. Errors are logged; AVA's status
  and exit code never change.
- `python -m ava_evidence migrate <run dir>` does the same for runs made before this
  change, and `migrate <evidence.json>` for the Ibex replay.
- RTL sources and the ELF are copied into `inputs/` of the run directory (names
  prefixed with their hash so two `core.sv` files cannot collide) and hashed there.
- The outcome comes from AVA's own status (`observed_by: tool_report`). Bugs found
  and the confidence verdict are kept as observations; if they disagree with the
  status, the record is CONTRADICTORY. The confidence band is advisory only.

## VOE side — `EvidenceIntake(store_root)`

| Method | Does |
|---|---|
| `ingest(record_or_path, base_dir)` | parses, checks the contract, validates, stores the record and its files, assesses; quarantines unreadable or unsupported input to `quarantine/<sha>.json` + `.reason.txt` |
| `lookup(execution_id)` | the stored record, unchanged |
| `assessment(execution_id, base_dir)` | recomputed every time; from the stored copies if no directory is given |
| `evidence(execution_id)` | each artifact with its stored copy path |
| `report(execution_id)` | assessment, evidence, import origin, migration lineage |
| `witnesses(record, base_dir, roles)` | `path#sha256:<16 hex>` only for files that still match |
| `to_voe_evidence(execution_id, base_dir)` | fields for `evidence_channels.Evidence` |

Mapping to VOE status: `pass` only for SUPPORTED or VERIFIED with an intact output
witness; `fail` for FAILED; everything else `unsupported` with an empty witness.
Failed and incomplete records are stored and stay inspectable; they are never dropped.

## Checked here (real, not synthetic)

From `examples/summary.json`, produced on this machine:

- The real Ibex replay (`validation/ibex/replay_evidence.py`, no simulator) recorded
  with 14 fixtures as inputs: COMPLETE, INTACT, SUPPORTED.
- VOE intake turned it into `Evidence(channel="sim", status="pass", witness=".../evidence.json#sha256:dd19c4de46b1b4c8")`,
  and VOE's own `verify_witness()` returned `(True, "verified")`.
- An unreadable file was quarantined with reason "not JSON".

The AVA run directories in the tests are **synthetic** (hand-written files in AVA's
formats, marked as such in every file). No real AVA run with Verilator and Spike has
gone through this path yet. That is the first laptop step.

## What was not changed

No AVA agent, VOE kernel module or existing manifest code was replaced or removed.
`run_manifest.json` stays as it is; the execution record sits beside it and cites it.
