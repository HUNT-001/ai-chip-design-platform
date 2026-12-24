# Readiness assessment engine

`assess.assess(repo, catalog, requirements, policy, evidence, waivers, as_of, mutation, approvals)`:

1. validate requirements and policy against the catalog
2. target identity of the checkout
3. freshness of every execution in the evidence index
4. test states (stage evidence, configuration check, VOE validity)
5. objective states (strength against `needs`, mandatory verifying tests, contradictions)
6. property inventory and per-property results
7. coverage observations, freshness by file hash, availability
8. waivers in force; requirement states
9. gaps (with waivers marked, WAIVER_REQUIRED for waivers not in force)
10. artifact re-check for every execution used
11. gates, readiness, closure plan; digests

It reads and hashes files; it runs no tool and writes nothing (the service writes the outputs). Inputs come from `evidence.load(campaign_dirs)`, which uses a campaign's analysis only when its sha256 matches the campaign audit log, and a record only when it matches its digest.
