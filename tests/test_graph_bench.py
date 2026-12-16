"""Graph-vs-SQL benchmark: both sides must give the same answer to every question.

Timing is not tested here (it belongs to the benchmark run); these tests check
that the two implementations are equivalent, so the timings compare like with
like, and that the generated data is labelled synthetic.
"""
import json
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from ava_graph.bench import generator, graphq, relational, run  # noqa: E402


def _same(a, b):
    return run._canon(a) == run._canon(b)


@pytest.fixture(scope="module")
def pair():
    g = generator.make(300, seed=11)
    conn = relational.connect()
    relational.load(conn, relational.rows(g))
    return g, conn


def test_generated_data_is_labelled_synthetic(pair):
    g, _ = pair
    repos = {g.nodes[r]["props"]["url"] for r in g.of_kind("Repository")}
    assert repos == {generator.REPO}
    assert all(g.nodes[x]["props"].get("synthetic") is True for x in g.of_kind("Execution"))


def test_the_generator_is_deterministic():
    assert generator.make(50, seed=3).to_dict() == generator.make(50, seed=3).to_dict()


def test_every_failure_gives_the_same_answers_on_both_sides(pair):
    g, conn = pair
    fails = sorted(g.of_kind("Failure"))
    assert len(fails) > 20
    for f in fails:
        k = (g.nodes[f]["props"]["execution"], g.nodes[f]["props"]["index"])
        for q in ("b2_failure_to_rtl", "b5_regression"):
            assert _same(graphq.QUERIES[q](g, *k), relational.QUERIES[q](conn, *k)), (q, k)


def test_lookups_traces_and_impacts_agree(pair):
    g, conn = pair
    sigs = sorted({g.nodes[f]["props"]["signature"] for f in g.of_kind("Failure")})
    for s in sigs:
        assert _same(graphq.b1_lookup(g, s), relational.b1_lookup(conn, s))
    for x in sorted(g.nodes[x]["props"]["id"] for x in g.of_kind("Execution"))[:60]:
        assert _same(graphq.b6_evidence_trace(g, x), relational.b6_evidence_trace(conn, x))
    for c in sorted(g.of_kind("Commit")):
        sha = g.nodes[c]["props"]["sha"]
        assert _same(graphq.b4_commit_impact(g, sha), relational.b4_commit_impact(conn, sha)), sha


def test_correlation_agrees_on_random_groups(pair):
    g, conn = pair
    keys = sorted((g.nodes[f]["props"]["execution"], g.nodes[f]["props"]["index"])
                  for f in g.of_kind("Failure"))
    rnd = random.Random(5)
    for _ in range(20):
        ks = rnd.sample(keys, 15)
        assert _same(graphq.b3_correlate(g, ks), relational.b3_correlate(conn, ks))


def test_some_regressions_have_a_baseline_so_the_question_does_work(pair):
    g, _ = pair
    p = run.pick_params(g, random.Random(1))
    with_base, total = p["_regression_with_baseline"]
    assert 0 < with_base <= total


def test_complexity_counts_recursive_queries():
    c = run.complexity()
    assert c["b5_regression"]["sql_recursive_ctes"] >= 2
    assert c["b1_lookup"]["sql_recursive_ctes"] == 0


def test_a_tiny_benchmark_run_writes_raw_results(tmp_path):
    out = tmp_path / "raw"
    assert run.main(["--out", str(out), "--label", "test", "--sizes", "60", "--reps", "2"]) == 0
    files = list(out.glob("bench_test_*.json"))
    assert len(files) == 1
    d = json.loads(files[0].read_text(encoding="utf-8"))
    assert d["datasets"][0]["answers_identical"] is True
    assert d["datasets"][0]["dataset"].startswith("synthetic")
    from ava_graph.bench import report
    md = report.render(d, files[0].name)
    assert "| b1_lookup |" in md and "Answers identical" in md
    assert md.isascii()  # tests/test_cli_encoding_invariant.py EXCLUDED relies on this
