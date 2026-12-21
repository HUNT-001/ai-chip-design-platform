"""Day 12: analysis ops must not rescan the whole history on every request.

Day 11's E9 measured plan_campaign at 8.6 s and recommend_tests at 3.3 s on a
32k-execution graph, growing faster than the data, because every request
recomputed every execution's facts, the intermittency map and every
regression event.  These tests pin the fix: derived history is computed once
per graph revision, answers are unchanged, and any write is seen at once.
"""
import copy
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ava_graph import api  # noqa: E402
from ava_graph.bench import generator as G  # noqa: E402
from ava_graph.bench import perf9  # noqa: E402
from ava_graph.intel import history as H  # noqa: E402
from ava_graph.intel import recommend as R  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402


def _count_facts(monkeypatch):
    calls = {"n": 0}
    real = H._facts

    def counting(g, xid):
        calls["n"] += 1
        return real(g, xid)
    monkeypatch.setattr(H, "_facts", counting)
    return calls


def _fresh(g: GraphStore, tmp_path) -> GraphStore:
    p = tmp_path / "g.json"
    g.save(p)
    return GraphStore.load(p)


def test_second_request_recomputes_no_execution_facts(monkeypatch):
    g = G.make(300)
    files = perf9.graph_args(g)["recommend_tests"]["files"]
    calls = _count_facts(monkeypatch)
    R.recommend_tests(g, files=files)
    first = calls["n"]
    assert first > 0
    R.recommend_tests(g, files=files)
    assert calls["n"] == first, "the second request recomputed facts on an unchanged graph"


def test_answers_match_a_freshly_loaded_graph(tmp_path):
    g = G.make(300)
    args = perf9.graph_args(g)
    warm = [H.regression_events(g), H.intermittency(g), R.recommend_tests(g, **args["recommend_tests"])]
    warm = [H.regression_events(g), H.intermittency(g), R.recommend_tests(g, **args["recommend_tests"])]
    g2 = _fresh(g, tmp_path)
    cold = [H.regression_events(g2), H.intermittency(g2), R.recommend_tests(g2, **args["recommend_tests"])]
    assert warm == cold


def test_a_write_is_seen_by_the_next_request():
    g = G.make(300)
    before = H.regression_events(g)
    # flip a pass that follows a pass in the same test's history: a new regression step
    xid = None
    for t in sorted({f["test"] for f in H.executions_of(g)}):
        seq = [f for f in H.executions_of(g, test=t) if f["outcome"] in H.VERDICT]
        pair = next((b for a, b in zip(seq, seq[1:]) if a["outcome"] == b["outcome"] == "pass"), None)
        if pair:
            xid = pair["node"]
            break
    assert xid is not None
    props = copy.deepcopy(g.nodes[xid]["props"])
    key = {"id": props["id"]}
    g.upsert_node("Execution", key, {**props, "outcome": "fail"})
    after = H.regression_events(g)
    assert after != before
    assert H.facts(g, xid)["outcome"] == "fail"


def test_callers_cannot_corrupt_the_cached_answer():
    g = G.make(300)
    evs = H.regression_events(g)
    flaky = H.intermittency(g)
    if evs:
        evs[0]["test"] = "mutated"
    evs.append({"test": "added"})
    flaky["added"] = []
    assert all(e["test"] != "mutated" for e in H.regression_events(g))
    assert "added" not in H.intermittency(g)


def test_intermittency_for_some_tests_equals_the_filtered_full_map():
    g = G.make(300)
    full = H.intermittency(g)
    some = sorted(full)[:3] or sorted({f["test"] for f in H.executions_of(g)})[:3]
    assert H.intermittency(g, some) == {t: v for t, v in full.items() if t in some}


def test_recommend_tests_at_8k_executions_stays_under_a_bound():
    # Day 11 (E9): 639 ms median per warm request at 8k executions.  The bound is
    # loose so a slow CI runner passes; a rescan per request does not.
    g = G.make(8000)
    svc = api.GraphService(g, perf9.TOK, rate_per_minute=10 ** 9)
    args = perf9.graph_args(g)["recommend_tests"]
    assert svc.handle("r", {"op": "recommend_tests", "args": args})["ok"]
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        svc.handle("r", {"op": "recommend_tests", "args": args})
        times.append(time.perf_counter() - t0)
    assert sorted(times)[2] < 0.25, f"median warm request {sorted(times)[2]:.3f}s"
