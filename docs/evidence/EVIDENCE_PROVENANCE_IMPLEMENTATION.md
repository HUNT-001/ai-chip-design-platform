# Evidence provenance: what was built and why

Day 3 of the platform plan. This adds `ava_evidence/`, a small standard-library
package that records what a verification run actually did, checks those records,
and says in categories (never percentages) what the evidence supports.

## Readiness check before building (Phase 0)

| Question | Finding |
|---|---|
| Day 1 deliverables | Present: six audit reports and an evidence folder from the Day 1 audit. |
| Day 2 deliverables | **None exist.** No Day 2 design documents were found in the repository or in the project files. Nothing here follows or claims a Day 2 design. |
| Existing provenance | `run_manifest.json` (schema 2.1.0, `AGENT_A/run_manifest.schema.json`), locked atomic manifest updates (`ava_shared/manifest_io.py`), manifest merging and contract checks (`AGENT_H/manifest_merge.py`, `AGENT_F/manifest_contract.py`), hash-committed pre-registration (`voe/preregistration.py`), and the Ibex replay's `evidence.json` + `PROVENANCE.md`. |
| Existing evidence format in VOE | `phase3/evidence_channels.py` already uses witnesses of the form `path#sha256:<16 hex>` and `verify_witness()`. The new intake produces exactly that form instead of inventing a second one. |
| Gaps | AVA records did not capture tool versions, the command line, the working-tree state or input hashes. Nothing stopped a result label from standing in for evidence. |
| Conflicts | None blocking. Issue #161 is not a prerequisite. The confidence fix (#218, merged) is complementary: it judges a run's internal consistency; this judges the evidence behind it. |

Decision: build one new package next to AVA, reuse VOE's witness format, and hook
AVA with an observe-only call. Nothing existing is replaced or deleted.

## Layout

| File | Role |
|---|---|
| `ava_evidence/manifest.py` | Record schema `ava-evidence/1.0`, canonical JSON, SHA-256 digests, path safety, git/tool/environment capture, `run_and_record()` |
| `ava_evidence/validate.py` | Five validation states, per-activity required fields, artifact re-hashing |
| `ava_evidence/trust.py` | Categorical assessment and ordered rules R1–R7, guarded transitions |
| `ava_evidence/store.py` | Local store, content-addressed artifacts, zip bundles with checked import |
| `ava_evidence/repro.py` | Readiness, reproduction packages, re-runs as linked records |
| `ava_evidence/ava_adapter.py` | Builds records from AVA run directories and from replay `evidence.json` (migration) |
| `ava_evidence/__main__.py` | CLI: `python -m ava_evidence ...` |
| `voe/evidence_intake.py` | VOE side: ingest, quarantine, assess, emit VOE witnesses |
| `ava_patched.py` | +27 lines: writes `execution_record.json` at the end of a run |

No new dependencies. Python 3.8+ syntax, tested on 3.13 here and on CI's matrix.

## What a record captures (Phase 1)

Execution, campaign and test identity; the test config and its hash; seed; repository
URL (credentials stripped), commit, and whether the working tree was dirty (with the
dirty paths); each tool's name and the first line of its `--version` output (or why
it is missing); OS, release, machine and Python version; every input, output, source,
config and log file with its SHA-256 and size; the command as recorded; start and end
times in UTC; the exit status, how it was observed, and the outcome it maps to;
claims, evidence references, independent checks, reproduction links and migration
lineage. See `EVIDENCE_MANIFEST_SPEC.md` for every field.

Properties:

- **Deterministic.** Canonical JSON (sorted keys, compact, UTF-8, no NaN, no
  `default=str`) so the same record always serialises to the same bytes; artifacts and
  tools are sorted before sealing.
- **Sealed.** `record_digest` is SHA-256 over the record without that field. Any edit
  that is not resealed is caught as `invalid:record_digest`.
- **Changed files are caught.** Validation re-hashes every artifact it can reach; a
  changed file is `invalid:artifact_modified`, a missing one is `missing:...`.
- **Missing is not invalid.** A field that was never captured is a `missing` finding
  (INCOMPLETE). A field that is present and wrong is `invalid` (INVALID).
- **Labels are not evidence.** The outcome is read only from an observed exit status.
  A `claims` entry without an observed execution makes the record UNVERIFIED.
- **Survives transfer.** Bundles carry records verbatim; import re-checks every hash
  and keeps a sidecar saying where the record came from.

## How AVA uses it

At the end of `AVA.run()`, after `_save_results`, AVA now calls
`_write_execution_record()`. It records Verilator's version and notes that Spike has
no version flag. Any error is logged and ignored: the hook never changes AVA's status
or exit code. Until the AVA command line and Spike's build commit are recorded,
these records are honestly **INCOMPLETE**, never SUPPORTED. That is the intended
result, not a bug.

## What this does not do

It does not make the design correct, close coverage, or judge test quality. It does
not prove who produced a record (see `SECURITY_REVIEW.md`). It has not been run
against a real Verilator or Spike run; that needs the laptop (see
`DAY_3_EXECUTION_REPORT.md`).
