# Security review — evidence engine (Day 3)

Scope: `ava_evidence/`, `voe/evidence_intake.py`, the AVA hook. Reviewed by reading
the code and by the tests named below; no external audit.

## Trust assumptions (read these first)

1. **A hash shows integrity, not authorship.** SHA-256 over a record or file says
   "these bytes are the bytes the reference names". It says nothing about who
   produced them. There are no signatures and no keys, and nothing here claims
   cryptographic authenticity.
2. **The reference must be trusted on its own.** A record checked against itself
   only proves internal consistency. Someone who can rewrite a record and its files
   can reseal a consistent forgery; `test_resealed_forgery_is_a_documented_limit`
   shows this is undetected by hashing and caught only by an independent re-run.
   To rely on a record, keep its digest somewhere the producer cannot change
   (a signed git tag, a PR comment, a pre-registration in `voe/preregistration.py`).
3. **`producer`, `checker` and human attestations are unauthenticated labels.**
4. **`observed_by: tool_report` trusts the tool's own result file.** AVA records
   use it, so an AVA record is only as honest as AVA's status. `process_exit`
   (the engine ran the command itself) is stronger.
5. **The machine running the engine is trusted.** Nothing here defends against a
   compromised Python, git or filesystem.

## Findings

| Area | Risk | What the code does | Residual |
|---|---|---|---|
| Path traversal | artifact paths, bundle members or `{repo}/` placeholders escaping their base | `safe_relpath` refuses absolute, drive-letter, `..`, backslash and `./` paths; `resolve_inside` resolves symlinks and refuses anything outside the base; bundle members must match `records/<id>.json` or `artifacts/<sha256>` exactly; execution ids are pattern-checked before use as file names | a symlink swapped in after the check (see races) |
| Zip handling | zip-slip, links, bombs | only the two member patterns; symlink members refused; per-member (512 MiB), total (4 GiB) and count (100,000) limits; content checked against its hash name | limits are generous for RTL logs; lower them if bundles come from strangers |
| Deserialisation | code execution | JSON only, no pickle, no YAML; deep nesting is caught (`RecursionError`) and treated as unreadable; non-object JSON refused | none known |
| Untrusted metadata | records imported from elsewhere driving actions | records are data; nothing in a record runs unless `reproduce --yes` is given; imported records keep an origin sidecar | `reproduce --yes` runs the recorded command: **a package is code**. Read `package.json` first |
| Command execution | shell injection | commands are lists, run with no shell, `{python}` / `{repo}/` expanded only to the interpreter or a checked repo file | the command itself can do anything the user can |
| Races (TOCTOU) | file changed between hashing and use | the store writes atomically and never overwrites (temp file + `os.link`, exclusive-create fallback); reproduce re-verifies package inputs right before copying | a file can still change between the integrity check and a later read; hashes are checked at the time of the check only |
| Hash misuse | weak or truncated hashes | full SHA-256 everywhere in records | VOE's existing witness stamp keeps only 64 bits (`#sha256:<16 hex>`), which is not collision-resistant against a determined attacker; the intake still compares full hashes before it issues a witness |
| Secrets | credentials leaking into records | git remote URLs have user-info stripped; no environment variables are captured; environment is limited to OS, release, machine, Python | stdout/stderr logs are captured verbatim, so a tool that prints a secret puts it in the record's log artifact; `dirty_paths` lists local file names |
| Trust boundaries | an AI or the producer vouching for itself | AI checks are AI_ONLY, self-checks NOT_INDEPENDENT, tool checks must cite a separate stored record with different tools | human attestations are not authenticated |
| Duplicate identity | replacing a stored record under the same id | `put` refuses a different digest for an existing id | first writer wins; a store is not a ledger |
| Error handling | crashes changing results | the AVA hook catches and logs; it cannot change AVA's status or exit code; CLI errors print ASCII-escaped to stderr and exit 1 | – |
| Dependencies | supply chain | standard library only; no new packages | – |

## Tests that cover this

`tests/test_evidence_provenance.py` (path rules, symlink escape, zip members, links,
size limits, deep nesting, duplicate ids, credential stripping, atomic writes),
`tests/test_trust_model.py` (forgeries, AI and self checks, transitions),
`tests/test_reproducibility.py` (refusals, `--yes`, changed package inputs, placeholder
escapes), `tests/test_ava_voe_integration.py` (quarantine, witnesses only for intact files).

## Recommendations not done here

- Sign record digests (for example with `ssh-keygen -Y sign` or a git-signed tag) if
  records will be accepted from other people.
- Move VOE's witness stamp to the full 64-hex digest when VOE's format is next versioned.
- Add an optional log redaction pass before records leave the machine.
