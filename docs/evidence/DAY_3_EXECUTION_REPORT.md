# Day 3 execution report

## Outcome

Built and tested an evidence provenance and trust engine (`ava_evidence/`), wired AVA
to write execution records and VOE to ingest them, and added reproducibility packages.
113 new tests pass. A real Ibex replay was recorded, re-run from its package and
matched. No simulator ran, because none is installed on the development machine.

Day 2 deliverables do not exist, so nothing here follows a Day 2 design.

## Branch and commits

Branch `feat/evidence-provenance-engine`, from `main` at `a7759be` (after #218).
Not merged; opened as a draft pull request. `main` was not touched.

## Files

New:

- `ava_evidence/__init__.py`, `manifest.py`, `validate.py`, `trust.py`, `store.py`,
  `repro.py`, `ava_adapter.py`, `__main__.py`
- `voe/evidence_intake.py`
- `tests/evidence_helpers.py`, `tests/test_evidence_provenance.py`,
  `tests/test_evidence_validation.py`, `tests/test_trust_model.py`,
  `tests/test_ava_voe_integration.py`, `tests/test_reproducibility.py`
- `docs/evidence/` — the eight Day 3 documents

Modified:

- `ava_patched.py` (+27): `_write_execution_record()` after `_save_results()`;
  observe-only, never changes status or exit code
- `tests/test_cli_encoding_invariant.py` (+1): lists the new package CLI

Deleted: none. No dependency added.

## Rules kept

Nothing was pushed to `main`, no file was deleted, nothing was deployed, and no
simulator, FPGA or formal result is claimed. The branch was pushed on your go-ahead
("Please push it once it completes").

## What needs the laptop (WSL)

| Step | Why it can't run here | Estimate |
|---|---|---|
| Record one directed Ibex program with the engine and re-run it (`REPRODUCIBILITY_GUIDE.md`) | needs the Verilator model of Ibex | 10–15 min if Ibex is built; +20–40 min to build it |
| Run AVA once and check that `execution_record.json` appears and validates INCOMPLETE with only the Spike version and command missing | needs AVA's toolchain | 15–30 min |
| Record the Spike build commit (`git -C <spike src> rev-parse HEAD`) | Spike has no version flag | 2 min |
| `validation/ibex/run_rtl_bugs.sh` from #217, still never run on a simulator | needs Verilator and the RISC-V toolchain | 30–60 min |

Copy results back with `python3 -m ava_evidence export` and `import`; the import
re-checks every hash.

## Known limits

- Hashes show integrity, not authorship; a resealed forgery needs a re-run to catch
  (`SECURITY_REVIEW.md`).
- AVA records use AVA's own status (`tool_report`), so they are only as honest as AVA.
- VOE's witness stamp keeps 64 bits of the hash; full hashes are compared first.
- A record of `run_ibex.sh` itself would not reproduce in a fresh directory; record
  the simulator call instead (the guide shows how).
