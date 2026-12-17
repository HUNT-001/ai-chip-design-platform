"""Render the results tables of GRAPH_VS_SQL_BENCHMARK.md from a raw run file.

    python -m ava_graph.bench.report docs/graph/bench/raw/bench_<label>_<time>.json

Prints Markdown to stdout. Every number comes from the raw file; nothing is
typed in, rounded beyond display precision, or averaged across datasets.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

QUESTIONS = {
    "b1_lookup": "failures with one bug signature",
    "b2_failure_to_rtl": "one failure to its revision, changed files and modules",
    "b3_correlate": "what a set of failures shares, with common containing modules",
    "b4_commit_impact": "files, modules, dependents and tests a commit touched",
    "b5_regression": "nearest earlier baseline run and the commits between",
    "b6_evidence_trace": "an execution's evidence and the other runs sharing it",
}


def _mb(n: int) -> str:
    return f"{n / 1e6:.1f} MB"


def _us(x: float) -> str:
    return f"{x:,.1f}" if x < 1000 else f"{x:,.0f}"


def render(doc: Dict[str, Any], name: str) -> str:
    env = doc["environment"]
    out: List[str] = []
    w = out.append
    w(f"Raw file: `{name}`  ")
    w(f"Machine: {env['platform']}, {env['cpus']} CPUs, {env['implementation']} "
      f"{env['python']}, SQLite {env['sqlite']}  ")
    w(f"Run: {env['started_utc']} to {env['finished_utc']}, {doc['reps']} rounds x "
      f"{doc['params_per_query']} parameter sets per question per side")
    w("")
    w("### Datasets")
    w("")
    w("| Dataset | Kind | Nodes | Edges | Answers identical |")
    w("|---|---|---:|---:|---|")
    for d in doc["datasets"]:
        kind = "real (Ibex campaign)" if d["dataset"] == "real-sample" else "SYNTHETIC"
        w(f"| {d['dataset']} | {kind} | {d['stats']['nodes']:,} | {d['stats']['edges']:,} | "
          f"{'yes, all ' + str(sum(len(v) for v in d['params'].values())) + ' parameter sets' if d['answers_identical'] else 'NO'} |")
    w("")
    w("### Median latency per question (microseconds, lower is faster)")
    w("")
    ds = doc["datasets"]
    w("| Question | " + " | ".join(f"{d['dataset']} graph | {d['dataset']} SQL" for d in ds) + " |")
    w("|---|" + "---:|" * (2 * len(ds)))
    for q in QUESTIONS:
        cells = []
        for d in ds:
            lat = d["latency"][q]
            cells += [_us(lat["graph"]["median_us"]), _us(lat["sql"]["median_us"])]
        w(f"| {q} | " + " | ".join(cells) + " |")
    w("")
    w("### Spread (p10 / p90, microseconds)")
    w("")
    w("| Question | " + " | ".join(f"{d['dataset']} graph | {d['dataset']} SQL" for d in ds) + " |")
    w("|---|" + "---:|" * (2 * len(ds)))
    for q in QUESTIONS:
        cells = []
        for d in ds:
            lat = d["latency"][q]
            cells += [f"{_us(lat[s]['p10_us'])} / {_us(lat[s]['p90_us'])}" for s in ("graph", "sql")]
        w(f"| {q} | " + " | ".join(cells) + " |")
    w("")
    w("### Ingestion, storage and memory")
    w("")
    w("| Dataset | Graph load (validated) | SQL insert + index | Snapshot JSON | SQLite file | "
      "Graph Python heap | SQLite pages |")
    w("|---|---:|---:|---:|---:|---:|---:|")
    for d in ds:
        i, s, m = d["ingest_s"], d["storage_bytes"], d["memory_bytes"]
        w(f"| {d['dataset']} | {i['graph_from_snapshot_validated']:.2f} s | "
          f"{i['sql_insert_and_index']:.2f} s | {_mb(s['graph_snapshot_json'])} | "
          f"{_mb(s['sqlite_file'])} | {_mb(m['graph_python_heap_tracemalloc'])} | "
          f"{_mb(m['sqlite_in_memory_pages'])} |")
    w("")
    w("### Query code size")
    w("")
    w("| Question | Graph lines | SQL lines | SQL statements | Recursive CTEs |")
    w("|---|---:|---:|---:|---:|")
    for q, c in doc["complexity"].items():
        w(f"| {q} | {c['graph_lines']} | {c['sql_lines']} | {c['sql_statements']} | "
          f"{c['sql_recursive_ctes']} |")
    w("")
    w("### Regression parameters")
    w("")
    for d in ds:
        a, b = d["regression_failures_with_baseline"]
        w(f"- {d['dataset']}: {a} of {b} failures have a baseline; b5 parameters are drawn from those")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    p = Path(argv[0])
    sys.stdout.write(render(json.loads(p.read_text(encoding="utf-8")), p.name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
