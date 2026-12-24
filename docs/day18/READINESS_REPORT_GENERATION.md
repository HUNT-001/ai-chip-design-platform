# Readiness report generation

```
python -m ava_graph.readiness assess --repo . --catalog phase18/catalog.json \
    --requirements phase18/requirements.json --policy phase18/policy.json \
    --campaigns <campaign root> [--waivers waivers.jsonl] [--mutation mutation.json] \
    --as-of YYYY-MM-DD --out <dir>
```

Writes `assessment.json`, `dossier.json` and `READINESS_REPORT.md` and prints their sha256. The API op `readiness_assess` (admin) does the same over the service's campaign root and stores the result as `readiness/RA-<dossier digest>`; `readiness_dossier`, `readiness_trace`, `readiness_gaps`, `readiness_coverage`, `readiness_closure_plan` read it back.

The report is generated, never edited: a hand edit changes `dossier_digest` and `verify` refuses it.
