# Repair assessment and trust policy

Code: `ava_graph/repair/assess.py` (`assess`, `verify`, `ready_for_review`, `decide`).

The assessment (`assessment.json`, schema `ava-repair-assessment/1.0`) keeps each dimension separate. `single_score` is always `null`: there is no combined confidence number.

| Dimension | What it reports |
|---|---|
| diagnostic_evidence | tier of the addressed hypothesis, group status, supporting and contradicting evidence kinds |
| source_localization | localization level, region, file hash |
| patch_scope | changed files and lines, strategy, static problems |
| compile_and_static | lint and synthesis: executed, ok, tool |
| functional | original failing tests fixed, per test, reproduced on the control |
| regression | newly failing, still failing, tests compared, mandatory tests, expansion additions, plan stop |
| formal | applicable, ran, results |
| evidence_completeness | VOE state and findings |
| reproducibility | revision, diff digest, candidate commit, tool versions, reproduce command, whether the failure reproduced before repair |
| remaining_uncertainty | what is still not established |

It also answers the twelve review questions (`answers`): failure, diagnosed cause, diagnostic strength, files and modules changed, why proposed, validation performed, original failure gone, regressions, mandatory objectives met, evidence complete and reproducible, remaining risks, the human action required.

Trust rules:

1. A candidate reaches REQUIRES_HUMAN_REVIEW only when validation is PATCH_VALIDATED_FOR_REVIEW and VOE is VALIDATED.
2. Approval re-runs VOE; any finding refuses it.
3. A passing validation is evidence for review: the tested checks passed on the candidate. It is not a proof that the design is correct (`design_correctness: NOT_CLAIMED`).
