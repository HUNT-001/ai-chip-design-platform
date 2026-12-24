# Readiness dossier schema (`ava-readiness-dossier/1.0`)

Built by `dossier.build(assessment)` only; it cannot hold anything the assessment does not.

| Section | Contents |
|---|---|
| identity | commit, dirty design files and paths, design file sha256, policy (id, version, sha256), toolchain (tool versions seen in the records, Python) |
| plan | requirements (mapping, mandatory, objectives, criticality), mandatory tests, tests, properties, campaigns |
| results | per test state; executed, failed, incomplete, not executed; per property result; coverage observations (type, module, numerator/denominator, unit, integrity, freshness, runs, tool version); coverage availability; mutation summary |
| evidence | per execution used: record digest, freshness, stage, campaign, revision, tools, VOE overall; stale executions with what changed; problems; reproduction commands |
| closure | open gaps, waived gaps, blocked objectives, waiver states, closure plan |
| assessment | readiness (state, rationale, gate outcomes, meaning, not claimed), gates, policy, approvals, property findings, formal features not implemented, limitations |
| digests | `assessment_digest`, `inputs_digest`, `dossier_digest` (hash of everything else) |

`READINESS_REPORT.md` is `dossier.markdown(dossier)`: gates, requirements, test states, formal results, coverage per type (never averaged), open and waived gaps, closure plan, limitations, reproduction commands.
