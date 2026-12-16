# Reproducing Day 4

Everything here needs only Python 3.10 or later and git. Node is optional
(the live Forge check). No package is installed.

Commands are for WSL or Git Bash on your laptop. Where Windows needs
something different, it says so. Times are what I measured in the cloud
container (4 CPUs); your i9 should be similar or faster.

## 1. Run the tests (about 15 s)

```
python -m pytest -q -p no:cacheprovider --import-mode=importlib tests/test_graph_*.py
```

Expected: 133 passed, 1 skipped (the live Forge test, which needs Node and a
Forge checkout).

With the live Forge check:

```
AVA_FORGE_DIR=../ava-triage-forge python -m pytest -q --import-mode=importlib tests/test_graph_forge_contract.py
```

PowerShell: `$env:AVA_FORGE_DIR="..\ava-triage-forge"` first.

## 2. Use the saved sample graph (seconds)

`sample_graph.json.gz` is in the Day 4 project files. Unzip it next to the
repository, then:

```
python -m ava_graph audit --graph sample_graph.json
echo '{"execution_id": "20261216T162507Z-a9a98a56759a42d4", "index": 0, "baseline_outcomes": ["pass", "incomplete"]}' > args.json
python -m ava_graph query --graph sample_graph.json root_cause_report --args @args.json
```

`docs/graph/sample/make_sample_outputs.py` regenerates every JSON file in
`docs/graph/sample/`; the output should match byte for byte.

## 3. Rebuild the sample campaign (about 3 minutes, 556 MB)

This runs the real AGENT_D comparator on fault-injected Ibex traces at six
revisions of this repository, each in its own `git worktree`. It needs a full
clone (not shallow) so the old revisions exist.

```
python -m ava_graph.sample.ibex_campaign --out ../day4_campaign
```

The default revisions are c344dd40, 92a37751, a67861e0, da660a4f, 670b827b
and HEAD. HEAD was 0f4fab9 when I ran it; pass `--revisions` with all six to
get the same set later. Record ids and timestamps will differ from mine;
outcomes and failures should match `docs/graph/sample/campaign.json`.

On Windows, run this one in WSL: it uses `git worktree` and POSIX paths.

## 4. Build the graph (about 4 s)

To use my exact records instead of step 3, unpack `campaign_records.tar.gz`
from the Day 4 project files (it unpacks to `campaign/`) and pass that
directory as `--records`.

```
git clone https://github.com/lowRISC/ibex ../ibex
git -C ../ibex checkout 041098fe2380124dea536a0985cb85469fb206c4
python -m ava_graph build --records ../day4_campaign --ibex ../ibex --out sample_graph.json
```

With my campaign records, this gives a graph identical to the saved one
(checked). With a fresh campaign, the counts should match
`docs/graph/sample/build_report.json`; ids built from record ids will differ.

Add records later without re-reading the repository:

```
python -m ava_graph update --graph sample_graph.json --records ../more_records
```

## 5. Benchmark (about 3 minutes)

```
python -m ava_graph.bench.run --out docs/graph/bench/raw --sample sample_graph.json --label laptop
python -m ava_graph.bench.report docs/graph/bench/raw/bench_laptop_<time>.json
```

Close other heavy programs first. The run writes one raw JSON file; the
report prints the tables in GRAPH_VS_SQL_BENCHMARK.md. If you want laptop
numbers in the doc, paste the new tables there and keep the raw file next to
the old one.

## 6. Serve the API locally

```
echo -n "a-long-random-token-of-your-own" | python -m ava_graph token-hash
```

Put the hash in `tokens.json` as `{"<hash>": "reader"}`, then:

```
python -m ava_graph serve --graph sample_graph.json --tokens tokens.json --audit-log audit.jsonl
curl -s -X POST http://127.0.0.1:8765/ -H "Authorization: Bearer a-long-random-token-of-your-own" -d '{"op": "stats"}'
```

PowerShell: use `curl.exe` and put the body in a file (`-d "@body.json"`).

## 7. Regenerate the Forge golden file (needs Node 18+)

```
AVA_FORGE_DIR=../ava-triage-forge node tests/fixtures/forge_contract/make_golden.mjs tests/fixtures/forge_contract/golden.json
```

If Forge changes its grouping, the contract test will fail until this is
regenerated, which is the point.
