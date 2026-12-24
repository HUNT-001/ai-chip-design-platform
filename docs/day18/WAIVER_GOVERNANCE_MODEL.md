# Waiver governance model

Code: `ava_graph/readiness/waivers.py`. Log: hash-chained JSONL (the Day 7 `intel.patch` audit log format); one entry per request, approve, reject or revoke.

Fields: waiver_id (`WV-` + hash of the request), scope (gap ids and/or objective ids), justification, risk, evidence, requested_by, policy_version, review_by (expiry date). Approval adds approved_by and approved_at from its log entry.

States: REQUESTED, APPROVED, REJECTED, REVOKED, and EXPIRED (computed when `as_of` ≥ review_by). In force means APPROVED, approver different from requester, every field present, same policy version, chain intact. A broken chain puts no waiver in force and refuses new entries.

Effects: waived gaps stay in the dossier with their waiver ids; a requirement whose unverified objectives are all waived is WAIVED, listed apart from VERIFIED_WITH_EVIDENCE; a gate whose only violations are waived is WAIVED, so readiness is at best CONDITIONALLY_READY. A waiver that names a gap but is not in force adds a WAIVER_REQUIRED gap.

Identity: names are recorded claims; there is no identity provider. The API restricts waiver actions to the admin token, the only access control actually enforced (`test_api_assesses_traces_and_records_waivers`). Separation of duties is enforced by name only.
