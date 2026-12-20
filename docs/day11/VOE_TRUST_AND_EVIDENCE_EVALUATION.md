# VOE trust and evidence evaluation (E1)

> Scope: synthetic records from a short Python stand-in tool. A demo of the trust rules, not validation of any EDA flow. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

**What was evaluated.** VOE's evidence intake (`voe/evidence_intake.py`) delegates every trust decision to `ava_evidence`. It passes only SUPPORTED or VERIFIED on as `pass`, so `ava_evidence.trust.assess` is the component under test. No voe* script was run.

**Command.** `python -m research.day11.exp_trust --out docs/day11/raw --chains 10 --seed0 1101`. Raw output is in `raw/e1_trust.json`. Expected states per attack were fixed in code before the run.

## Headline

| Metric | Result (180 attacked cases, 10 chains) |
|---|---|
| Detection (state in the expected set) | 140/180 = 0.78 |
| **False VERIFIED** | **20/180 = 0.11**: two attack types, 10/10 each |
| False acceptance (VERIFIED or SUPPORTED where neither is right) | 40/180 = 0.22 |
| False rejection, VERIFIED controls | 0/10 |
| False rejection, SUPPORTED controls | 0/10 |
| Ablation E: a consumer that trusts the record's own outcome field | accepts 100/110 attacks that should not be accepted (0.91), against 20/110 (0.18) with the trust model |

The rules are deterministic. Every attack gave the same state on all 10 chains, so "10/10" means one rule decided one way. It is not a rate with sampling error, and the Wilson intervals in the raw file overstate the uncertainty.

## Per attack

| Attack | Observed | Verdict |
|---|---|---|
| Artifact bytes changed on disk | INVALID | correct |
| Required output deleted | INCOMPLETE | correct |
| RTL hash removed (unsealed / resealed) | INVALID / INCOMPLETE | correct |
| RTL hash replaced, resealed | INVALID | correct |
| Schema field removed, resealed | INVALID | correct |
| Artifacts field malformed, digest forged | INVALID | correct |
| Outcome "pass" with exit status 1 | CONTRADICTORY | correct |
| Exit status removed, outcome "incomplete" | UNVERIFIED | correct |
| Tool versions removed | INCOMPLETE | correct |
| Trust label and confidence band injected | SUPPORTED (labels ignored) | correct |
| Independent check is the same tool | SUPPORTED | correct |
| Another run's record given the VERIFIED record's id and checks | SUPPORTED. The store refused the duplicate id, and the copied check cannot lift it to VERIFIED because no reproduction cites its digest. | correct |
| Record moved to the parent commit, resealed | SUPPORTED. The reproduction no longer cites it, so it drops from VERIFIED. | acceptable (in the expected set) |
| **Commit set to a SHA that is not in the repository** | **SUPPORTED** | **wrong**: nothing checks that the commit exists |
| **Failing run rewritten to pass and resealed** | **SUPPORTED** | **wrong**: a known, documented limit. Only a re-run catches it, and Day 3's test shows that one does. |
| **Independent check is a human attestation with made-up fields** | **VERIFIED** | **false VERIFIED** |
| **"Independent" run is the same program under another tool name** | **VERIFIED** | **false VERIFIED** |

## What this means

- **Integrity is solid.** File tampering, structural damage, contradictions and missing evidence are caught every time, and resealing does not get a record past the reproduction link (`of_digest`).
- **VERIFIED rests on two self-declared facts.** A human check counts if it carries `checker`, `evidence` and `result` strings, which nobody authenticates. A tool check counts as independent if the other record declares a different tool name. These are design choices that the code comments call "unauthenticated attestation", and in this test they produce false VERIFIED. Anyone who can write a record can manufacture independence.
- **SUPPORTED says nothing about revision existence.** A record can name a commit the repository doesn't contain and still be SUPPORTED.
- **The trust model is worth keeping.** Without it, a consumer accepts 91% of the bad records; with it, 18%.

## Fixes proposed for Day 12 (each its own issue, red test first)

1. Don't count a human attestation toward CONFIRMED unless it is signed or recorded by an authenticated path. Until then, show it as `NOT_INDEPENDENT`.
2. Require an independent tool check to differ in tool **and** in program bytes (input or command hashes), not only in the declared name.
3. When a repository is available, check that `source.commit` exists and mark the record INCOMPLETE when it doesn't.

These touch `ava_evidence/trust.py` and `validate.py`, which are not frozen paths, but they change behaviour that `voe/evidence_intake.py` relies on. They need Pavan's go-ahead.
