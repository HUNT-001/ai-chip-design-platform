# Day 3 test report

Everything below ran on the cloud development machine (Linux, Python 3.13.18,
git available). **No Verilator, Spike, Yosys, SymbiYosys or Icarus is installed
there, so no simulator, ISS or formal tool ran.** Every "tool" in the new tests is a
small Python command standing in for one, and the AVA run directories in the
integration tests are synthetic files in AVA's formats, labelled as such.

## Command

```
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider \
  --continue-on-collection-errors -o addopts="--tb=short --import-mode=importlib" <paths>
```

Plugin autoload is off because `pytest-asyncio` and `httpx` are not installed on
that machine; CI installs both.

## New tests: 113, all pass

| Group | File | Tests | Covers |
|---|---|---|---|
| A provenance | `tests/test_evidence_provenance.py` | 39 | capture, deterministic serialisation, missing vs invalid, changed sources, bad hashes, sealing, duplicate ids, 16 concurrent writers, path escapes, symlinks, credential stripping, dirty trees, environment capture, bundle transfer, hostile bundles, deep JSON |
| B evidence | `tests/test_evidence_validation.py` | 23 | the five states, per-activity profiles, contradictions, unsupported claims, evidence references, directed tests |
| C trust | `tests/test_trust_model.py` | 20 | each rule, VERIFIED only with the full chain, refused transitions, AI and self checks, forged reproductions, resealed forgery (documented limit), missing files |
| D integration | `tests/test_ava_voe_integration.py` | 13 | AVA records (synthetic run dirs), status and bug mapping, confidence band ignored, real replay migration, VOE ingest, witnesses checked by VOE's own `verify_witness`, quarantine, the AVA hook never raising |
| E reproducibility | `tests/test_reproducibility.py` | 18 | packages, bash/PowerShell launchers, READY → SUCCEEDED, metadata alone never succeeds, refusals, nondeterministic outputs, mismatches, CLI end to end, ASCII console, repo inputs, placeholder escapes |

Result on the final commit: `284 passed` for the five files plus the two repository
guards they touch (`tests/test_text_io_encoding.py`, `tests/test_cli_encoding_invariant.py`).

## Full suite

Same command with no paths and `-rs`, on the final commit of the branch:

```
1 failed, 3468 passed, 10 skipped, 8 xfailed, 14 warnings, 1 error in 324.03s
```

- 3,468 passed. On `main` after #218 the same command gave 3,355 passed; the
  difference, 113, is exactly the new tests.
- The 1 failure (`tests/test_agents.py::TestAVAOrchestrator::test_ava_generate_suite_smoke`)
  and the 1 error (collecting `tests/test_llm_handler_narrow.py`: no module named
  `httpx`) are the same two seen on `main` on that machine. Both need `httpx` /
  `pytest-asyncio`, which CI installs.
- The 10 skips are all missing tools or the Ibex clone (Verilator, fusesoc, Spike,
  riscv-gcc).

One real problem was found and fixed on the way: the repository's text-encoding guard
(`tests/test_text_io_encoding.py`) caught 7 reads and writes in the new tests with no
`encoding=`. It only sees committed files, which is why it showed up after the commit.

## Real runs on that machine (not tests)

`examples/summary.json`:

| Case | Overall | Why |
|---|---|---|
| Ibex replay recorded as it ran (14 fixtures in, `evidence.json` out), re-run once from its package | SUPPORTED, reproducibility SUCCEEDED | observed pass, complete, intact; no independent check |
| A "VERIFIED" label with no execution | UNVERIFIED (R4) | no observed exit |
| Replay output edited after the run | INVALID (R1) | hash mismatch |
| Exit 1 relabelled pass and resealed | CONTRADICTORY (R2) | outcome disagrees with exit |
| AI report as the independent check | SUPPORTED, independent AI_ONLY | AI is not independent |
| Replay `evidence.json` migrated | INCOMPLETE (R5) | no timestamps by design |
| Bundle with one artifact altered, imported elsewhere | artifact refused; record INCOMPLETE | the altered file never entered the store |
| Synthetic AVA run dir | INCOMPLETE (R5) | no tool versions in AVA's output |

## Not run

- Any Verilator, Spike or formal run, and the AVA hook inside a real AVA run.
- The Windows CI leg runs on push; its result is in the PR checks, not here.
