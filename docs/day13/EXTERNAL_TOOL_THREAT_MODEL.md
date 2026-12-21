# External tool threat model

Assets: the checkout, the evidence store, the runner's credentials, the integrity of verdicts.

| Threat | Entry | Control | Left open |
|---|---|---|---|
| Command injection | spec or core values | argv lists, no shell | none known |
| Option injection | top module, test module, define/plusarg keys starting with `-` | identifiers only; paths may not start with `-` | values of defines are integers; plusarg values plain tokens |
| Path traversal | `sources`, `test_dir`, artifact paths | relative, no `..`, resolved inside the repo | a tool can still open any path it is given inside its own source text (`` `include "/etc/..." ``) |
| Symlink escape | a repo source that links out | resolved before use, refused | symlinks created by a tool at run time inside its work dir |
| Malicious manifest | `.core` hooks, VPI, unusual file types | refused by the FuseSoC provider | FuseSoC itself parses the core (runs with isolation) |
| Environment leakage | tokens in the caller's env | allow-list | the allow-listed variables themselves |
| Secret exposure in logs | tool output | logs are artifacts of the run only | logs are not scanned for secrets |
| Resource exhaustion | runaway sim, huge logs | timeout + process-group kill, CPU/memory/file limits | disk usage of the work dir beyond the file-size limit per file |
| Orphan processes | driver killed, simulator not | process group (Day 13) | a tool that calls `setsid` itself escapes the group |
| Untrusted output | forged result files | verdict from the exit status; results re-read only if hashes match; contradictions become INVALID | a tool that both prints and exits "pass" falsely |
| Record forgery | editing records | digest check; tampered → INCOMPLETE | re-sealing (no signatures) |
| Network | tool or testbench calls out | none | not restricted |
