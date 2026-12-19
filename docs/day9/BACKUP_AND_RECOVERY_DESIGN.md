# Backup, recovery and reproducibility

## What gets backed up
`ops.backup(out, snapshot=..., campaign_root=..., repo=...)` copies the graph snapshot and journal and every campaign file (records, plan, audit log, results; lock and temp files left out) into `out/data/`, and writes `manifest.json` (`ava-backup/1.0`): package id, time, **source revision** (git commit and dirty flag), configuration, and the SHA-256 and size of every file, plus `manifest.sha256`. Run directories with artifacts are not copied today (see gaps).

## Verify
`ops.verify_package(pkg)` re-hashes every file and reports `missing`, `changed` and `unexpected` files and whether the manifest matches its checksum.

## Restore
`ops.restore(pkg, dest, actor)` refuses a package whose manifest checksum fails, refuses a damaged package unless `allow_partial` (then restores only intact files and lists the rest), never writes into a non-empty directory, and appends a `restore` audit entry to every campaign whose chain verifies. A restored campaign therefore says it is a restored copy; it is never presented as the original run. Campaigns whose chain is broken are listed, not marked.

## Recovery procedures
| Failure | Procedure | Tested |
|---|---|---|
| Crash during a graph journal append | load skips the torn tail and warns; `ops reconcile --ingest` re-adds what was lost | yes |
| Graph lost or corrupt | rebuild from records: `ops reconcile --ingest` into an empty graph (artifacts re-hashed where run dirs remain) | yes (empty graph) |
| Interrupted campaign | `ops recover --dir <campaign>` → BLOCKED → re-approve → run reuses verified verdicts | yes |
| Torn campaign audit tail | `recover` sets the torn bytes aside in `audit.torn.<time>` and repairs the chain | yes |
| Damaged backup | `verify-backup` names the file; `restore --allow-partial` keeps the rest | yes |

## Reproducibility package
The backup manifest plus each record's own provenance (commit, dirty flag, tool versions, seed, input digests, command) is the reproducibility package. A run is reproduced by checking out the recorded commit, restoring the inputs whose digests match, and rerunning the recorded command; the evidence kernel's `repro` checks the new record against the old.

## Gaps
- Run directories (artifacts) are not in the package yet, so a restored record can be re-ingested but its artifacts not re-hashed (lower trust, shown by the assessment).
- No off-machine copy or schedule; packages are local directories.
- Checksums show the bytes are unchanged; they do not prove who wrote them.
