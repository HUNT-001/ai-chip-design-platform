# Forge debugging and repair workflow

The Forge UI lives outside this repository. What this repository provides is the backend: `repair.service.forge_panel(case)` and the API ops `repair_case`, `repair_candidate` (reader) and `repair_decision` (admin). I did not change the Forge repository and did not build a visual demo.

| Step | Backed by |
|---|---|
| 1 inspect a failed campaign | `vcampaign_status` / `vcampaign_results` (Day 14) |
| 2 open the normalized failure | panel `failures` (triage record ids, category, uncertainty) |
| 3 inspect raw evidence | panel `failures[].raw` (paths and sha256 in the campaign); `repair_candidate` |
| 4 correlated failures | panel `groups` |
| 5 root-cause hypotheses | panel `diagnoses[].hypotheses` |
| 6 supporting and contradicting evidence | `diagnoses[].hypotheses[].supporting/contradicting` |
| 7 launch a diagnostic experiment | CLI on the runner: `python -m ava_graph.repair experiments` (the API has no run op: Day 8 rule) |
| 8 source localization | `localization.json` in the case; region on each hypothesis |
| 9 request a candidate repair | CLI: `python -m ava_graph.repair repair --group ... --approved-by NAME` |
| 10 patch diff | panel `candidates[].diff`, `repair_candidate.diff` |
| 11 repair rationale | `repair_candidate.candidate.rationale`, `request` |
| 12 launch isolated validation | part of step 9, approved by the named engineer |
| 13 regression expansion | `repair_candidate.validation.steps.plan` (rounds, expansion decisions) |
| 14 original vs candidate | `validation.steps.comparison` |
| 15 repair assessment | `repair_candidate.assessment` |
| 16 approve or reject | `repair_decision` |

States shown: the candidate states of `CANDIDATE_PATCH_LIFECYCLE.md` and the group statuses of `EVIDENCE_DRIVEN_ROOT_CAUSE_ENGINE.md`. Every value in the payload comes from a stored case file, a campaign record or the candidate's audit log.
