# Technical differentiation update

> Scope: synthetic evidence only. Nothing here is a claim about real RTL bugs.

**What got stronger.** The evidence-gated trust model now holds against the two attacks that reached VERIFIED on Day 11, and against a commit that isn't in the repository. "VERIFIED means reproduced and independently confirmed by a different program" is now true on the E1 attack set. The integration point matters: one fix in `ava_evidence` changed what VOE, the graph ingest and the CLI accept, with no changes in those components.

**What got cheaper, not stronger.** The history cache makes the analysis ops usable at larger histories, but it adds no capability.

**What is still not shown.** That the combination (execution, provenance, trust, graph, root cause, selection, debugging) beats isolated tools on real bugs. On the synthetic fixtures a trust-aware script nearly ties the engine, and the combined planner ties dependency-only selection. The integration's benefit there is the trust gate, which a script can copy once it has the labels.

**Simplification candidates.** Risk weighting and the combined planner (no measured benefit), failure clustering and adaptive rules (never measured). I'm not removing them on Day 12: they cost little at run time, and Day 11's "unproven" means untested where it could matter. They should stop being presented as differentiators.

Claim-by-claim status: `SUPPORTED_CLAIMS_AND_UNPROVEN_CLAIMS.md`.
