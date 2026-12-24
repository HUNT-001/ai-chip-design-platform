# Requirements traceability architecture

Code: `ava_graph/readiness/requirements.py`, `trace.py`, `graph.py`. Inputs: `phase18/requirements.json`, `phase18/catalog.json`.

```
requirement file ──objectives──▶ catalog objective ◀──verifies── catalog test ──stages──▶ Day 14 stage
                                        │                                               │
                                        └── modules                     sealed record + normalized result
                                                                                        │
                                                         freshness (file sha256) + VOE assessment
```

- A requirement names objectives, never tests. Tests reach a requirement only through the catalog's `verifies` links (Day 15). A test with a similar name counts for nothing.
- No new requirement-management system: requirements are one JSON file beside the catalog; objectives, tests and policy stay where Day 15 put them.
- No second graph: `graph.export` writes Requirement, SpecSection, CoverageObservation, VerificationGap, Waiver, ReadinessAssessment and GateResult nodes into the existing `GraphStore` (schema `ava-graph/1.0`, extended in `ava_graph/schema.py`).
- Revision context: every state is computed for one checkout (`freshness.target_identity`: commit, dirty design files, design file sha256). Evidence from another revision of a file the execution read is STALE and never counted.

Limitation: the engine checks that requirements map to objectives and objectives to evidence. It cannot tell whether the objectives are the right ones for the requirement; that is the requirement author's claim.
