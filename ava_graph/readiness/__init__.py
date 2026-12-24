"""Day 18: verification closure and evidence-backed RTL readiness assessment.

requirements  the requirement file (ava-requirements/1.0): requirement -> catalog objectives
evidence      Day 14 campaign directories read back into one hash-checked evidence index
coverage      coverage adapters (Verilator coverage.dat; formal and assertion results) and the
              normalized coverage observation (ava-coverage-observation/1.0)
formal        property inventory from the formal harnesses and per-property result semantics
freshness     evidence identity against the checkout being assessed; selective invalidation
trace         requirement -> objective -> test/property -> evidence states
gaps          verification gaps, classified, with the closure action each one needs
closure       a closure plan over the Day 15 catalog (mandatory work first), expected vs achieved
mutation      controlled RTL mutants on isolated copies, run through Day 14 campaigns
policy        versioned verification policy, the gate engine and the readiness state machine
waivers       hash-chained waiver log: request, approve, reject, revoke; expiry at assessment time
dossier       the revision-specific readiness dossier, its digest, its re-verification and report
graph         readiness facts in the verification graph
service       one call from a checkout and campaign directories to a dossier; the Forge panel

Nothing here runs a tool except ``mutation`` (through the Day 14 orchestrator) and the
end-to-end scripts.  Nothing here claims tapeout, signoff or design correctness.
"""
