# Day 14 end-to-end validation

## Minimal reproducible campaign

From a clean checkout of `feat/day14-campaign-orchestration`, with Verilator, Icarus, Yosys (with yosys-smtbmc) and Z3 on PATH and `pip install cocotb==1.9.2`:

```
python -m ava_graph.vcampaign validate phase3/campaigns/alu_good.json
python -m ava_graph.vcampaign plan phase3/campaigns/alu_good.json --root /tmp/camps     # prints CP-...
python -m ava_graph.vcampaign approve /tmp/camps/CP-... --engineer "<name>"
python -m ava_graph.vcampaign run /tmp/camps/CP-... --repo .                         # exit 0: OBJECTIVES_MET
python -m ava_graph.vcampaign status /tmp/camps/CP-...
python -m ava_graph.vcampaign ingest /tmp/camps/CP-... --repo . --graph /tmp/g.json
python -m ava_graph.vcampaign query --graph /tmp/g.json assessment_support --campaign CP-...
python -m ava_graph.vcampaign reproduce /tmp/camps/CP-... <execution_id> --repo . --out /tmp/r --confirm
```

Both campaigns in one go: `python -m ava_graph.vcampaign demo --root /tmp/camps --repo . --engineer "<name>" --graph /tmp/g.json` (about 30 s here).

## What ran (bench, `878a309`, clean tree)

| Stage | Tool | Clean ALU | `INJECT_BUG=1` |
|---|---|---|---|
| vl-build | Verilator 5.020 | PASS (build) | PASS (build) |
| vl-sim | Verilator binary, seed 1, 20,000 vectors | PASS (sampled) | PASS (sampled) |
| iv-build | Icarus 12.0 | PASS (build) | PASS (build) |
| iv-sim | vvp, 20,000 vectors | PASS (sampled) | PASS (sampled) |
| cc-build | cocotb 1.9.2 on Verilator | PASS (build) | PASS (build) |
| cc-test random_vectors | cocotb, seed 7, 5,000 vectors | PASS (sampled) | PASS (sampled) |
| cc-test corner_vectors | cocotb, 648 vectors | PASS (directed) | FAIL, `a = deadbeef` |
| fv-prove | yosys-smtbmc + Z3, base case depth 2 + induction | PASS (exhaustive) | FAIL, counterexample `a = deadbeef, b = 50119e00, op = 0` |

Evidence for each: `docs/day14/raw/campaigns/<CP-id>/records/*.json` (sealed records: command, tools, commit, hashes, exit status), `outputs/<execution>/` (the raw tool output files) and `OUTPUT_HASHES.json`, `analysis.json` (normalized results, VOE assessments, conflicts, correlations, assessment), `audit.jsonl` (states, hash chain). Build binaries are not kept (size); their hashes are in the records.

Traceability: `assessment_support` returned `traceable: true` for both demo campaigns, each of the 5 counted results linked to its execution, record digest, trust, commit, evidence files and (for runs) the build it used (`raw/queries/*.assessment_support.json`).

The corner list includes 0xDEADBEEF because I know where the injected defect is; that test is a fixture, not a discovery. The random simulations never reaching it (1 value in 2^32) and the proof finding it at once is the point of the comparison.
