# Cross-tool result normalization

`ava_graph/vcampaign/normalize.py`. One record can give several results (a cocotb run gives one per testcase). Every result keeps `tool_specific` (the tool's own fields), `raw` (path and sha256 of the file it was read from, from the record) and the exit status, so the normalized form can be checked against the original. A raw file is read only if its bytes still match the record.

Fields: result id, campaign id, execution id, stage, kind, check, item, objectives, tools and versions, adapter version, design and design digest, revision (commit, dirty), config hash, seed, exit status, start/end, runtime, record digest, classification, strength, reason, raw, tool_specific, failure signatures.

Classifications: PASS, FAIL, ERROR, TIMEOUT, CANCELLED, SKIPPED, NOT_RUN, INCONCLUSIVE, UNPROVEN, INVALID, INCOMPLETE. None is folded into another.

Strength says what a PASS is worth: `build`, `sampled` (random vectors), `directed` (fixed vectors), `bounded` (BMC to a depth), `exhaustive` (base case and induction).

The design digest is the design's own RTL bytes plus its parameters, without testbenches, so a simulation and a formal check of the same RTL are compared. A run stage takes the digest of the build it ran (through `lineage`).

Check against raw output: on both real campaigns every normalized verdict matched an independent re-read of the raw file (`DAY_14_BENCHMARKS.md`, "normalization vs raw").
