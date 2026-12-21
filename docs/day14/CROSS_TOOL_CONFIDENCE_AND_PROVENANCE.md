# Confidence and provenance across tools

I did not add a confidence number. Each statement carries a strength (recorded, derived, inferred) and its basis:

- A result is backed by the hash of the raw file it was read from, and that file is re-hashed before it is read.
- Each record is assessed by VOE intake (`ava_evidence.trust`); results whose record is INVALID never count toward an objective.
- Correlations C4 and C6 are inferred and list supporting and contradicting results and their limits. C4's score is the share of the check's failing results that carry the signature; it is a description of the data, not a probability, and it is not stored on graph edges (schema rule).
- Every graph edge from Day 14 carries provenance: `record:<execution>@<digest>`, `derived:ava_graph.vcampaign.analyze@<campaign>` or `annotation:vcampaign-spec@<spec sha256>`.

Per-execution trust stays SUPPORTED on the real runs, not VERIFIED: VERIFIED needs a successful reproduction and an independent check by a different program, and the campaign does not attach either to the records. Agreement between Verilator and Icarus is reported as a correlation (C5), not as an independent check, because both run the same testbench and golden.
