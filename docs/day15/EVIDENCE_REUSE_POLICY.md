# Evidence reuse policy

A cached result is reused only if all of these hold, checked in this order:

1. An entry exists for the identity key (else MISS).
2. The entry's own digest verifies (else REJECT corrupt_entry).
3. The stored inputs equal the current inputs field by field (else REJECT inputs_differ, with the differing fields).
4. The current identity is complete: every read file exists and every tool has a version (else REJECT incomplete_entry).
5. Every stage has its record, and the record digest equals the one in the entry (else missing_record / record_invalid).
6. `ava_evidence.trust.assess` on the record, re-hashing the cached run directory and the current repository: integrity INTACT, completeness COMPLETE, overall SUPPORTED, VERIFIED or FAILED, and an observed verdict (else artifact_changed / record_invalid / no_verdict).
7. Recorded tool versions equal the probe (else tool_version_differs).

Never cached: runs without a verdict, tests missing a stage record, identities with missing files or tool versions.
Failing results are reused as failures.
Not reused: campaign assessments, objective status, conflicts. They are recomputed.
