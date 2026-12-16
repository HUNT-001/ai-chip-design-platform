"""Verification graph service: access control, validation, limits, pagination, audit log."""
import io
import json
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from evidence_helpers import HAVE_GIT  # noqa: E402

from ava_evidence import manifest as m  # noqa: E402
from ava_graph import api  # noqa: E402
from ava_graph.bench import generator  # noqa: E402

TOKENS = {api.hash_token("reader-token"): "reader", api.hash_token("ingest-token"): "ingester",
          api.hash_token("admin-token"): "admin"}


@pytest.fixture
def syn(tmp_path):
    g = generator.make(200, seed=2)
    return api.GraphService(g, TOKENS, audit_log=tmp_path / "audit.jsonl",
                            snapshot=tmp_path / "g.json")


def _call(svc, op, token="reader-token", **args):
    return svc.handle(token, {"op": op, "args": args})


def _code(res):
    return None if res["ok"] else res["error"]["code"]


@pytest.mark.parametrize("token", [None, "", "wrong", "x" * 600])
def test_a_missing_or_unknown_token_is_unauthorized(syn, token):
    assert _code(_call(syn, "stats", token)) == "unauthorized"


def test_roles_limit_what_a_token_may_do(syn):
    assert _call(syn, "stats")["ok"]
    assert _code(_call(syn, "save")) == "forbidden"
    assert _code(_call(syn, "ingest_execution", record={})) == "forbidden"
    assert _call(syn, "save", "admin-token")["ok"]


def test_unknown_operations_and_malformed_requests_are_refused(syn):
    assert _code(_call(syn, "drop_everything")) == "bad_request"
    assert _code(syn.handle("reader-token", ["not", "an", "object"])) == "bad_request"
    assert _code(syn.handle("reader-token", {"op": "stats", "args": "x"})) == "bad_request"


@pytest.mark.parametrize("op,args", [
    ("failures", {"signature": "NOT-HEX"}),
    ("trace_failure", {"failure": "Failure:zz"}),
    ("trace_failure", {"execution_id": "x" * 300}),
    ("module_impact", {"module": "alu", "depth": 99}),
    ("correlate_failures", {"failures": ["Failure:" + "0" * 20]}),
    ("investigate_regression", {"execution_id": "x", "baseline_outcomes": ["anything"]}),
    ("commit_impact", {"commit": "'; DROP TABLE x; --"}),
    ("failures", {"page_size": 1000}),
])
def test_arguments_are_validated(syn, op, args):
    assert _code(_call(syn, op, **args)) == "bad_request"


def test_unknown_subjects_are_not_found(syn):
    assert _code(_call(syn, "trace_failure", failure="Failure:" + "0" * 20)) == "not_found"
    assert _code(_call(syn, "execution_relationships", execution_id="nope")) == "not_found"
    assert _code(_call(syn, "commit_impact", commit="deadbeef")) == "not_found"
    assert _code(_call(syn, "module_impact", module="no_such_module")) == "not_found"


def test_lists_are_paginated(syn):
    g = syn.g
    sigs = {}
    for f in g.of_kind("Failure"):
        s = g.nodes[f]["props"]["signature"]
        sigs[s] = sigs.get(s, 0) + 1
    sig, n = max(sigs.items(), key=lambda kv: kv[1])
    assert n >= 3
    first = _call(syn, "failures", signature=sig, page_size=2)
    assert first["ok"] and len(first["result"]["failures"]) == 2
    assert first["meta"]["total"] == n and first["meta"]["next_page"] == 2
    last = _call(syn, "failures", signature=sig, page_size=2, page=(n + 1) // 2)
    assert last["meta"]["next_page"] is None
    seen = []
    for p in range(1, (n + 1) // 2 + 1):
        seen += _call(syn, "failures", signature=sig, page_size=2, page=p)["result"]["failures"]
    assert len(seen) == n


def test_a_question_over_its_budget_is_stopped(tmp_path):
    svc = api.GraphService(generator.make(200, seed=2), TOKENS,
                           budget={"max_nodes": 5, "max_depth": 8, "max_results": 50})
    f = sorted(svc.g.of_kind("Failure"))[0]
    assert _code(_call(svc, "root_cause_report", failure=f)) == "limit"


def test_a_token_is_rate_limited(tmp_path):
    svc = api.GraphService(generator.make(20, seed=2), TOKENS, rate_per_minute=3)
    assert [_call(svc, "stats")["ok"] for _ in range(3)] == [True] * 3
    assert _code(_call(svc, "stats")) == "rate_limited"
    assert _call(svc, "stats", "admin-token")["ok"]          # per token


def test_an_oversized_request_is_refused(syn):
    assert _code(syn.handle("reader-token", {"op": "stats"}, size=api.MAX_REQUEST_BYTES + 1)) \
        == "too_large"


def test_an_internal_error_does_not_leak_details(syn, monkeypatch):
    def boom(svc, a, b):
        raise RuntimeError("secret path /home/x")
    monkeypatch.setitem(api.OPS, "stats", ("reader", boom, None))
    res = _call(syn, "stats")
    assert _code(res) == "internal" and "secret" not in json.dumps(res)


def test_the_audit_log_records_who_did_what_but_no_secrets(syn, tmp_path):
    _call(syn, "stats")
    _call(syn, "save")
    _call(syn, "stats", "wrong-token")
    lines = [json.loads(x) for x in (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(x["op"], x["outcome"]) for x in lines] == \
        [("stats", "ok"), ("save", "forbidden"), ("-", "unauthorized")]
    assert lines[0]["token"] == api.hash_token("reader-token")[:12]
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "reader-token" not in text and "wrong-token" not in text


def test_the_wsgi_app_needs_post_and_a_bearer_token(syn):
    app = api.wsgi_app(syn)

    def call(method, body=b"", auth=None):
        status = []
        env = {"REQUEST_METHOD": method, "CONTENT_LENGTH": str(len(body)),
               "wsgi.input": io.BytesIO(body)}
        if auth:
            env["HTTP_AUTHORIZATION"] = auth
        out = b"".join(app(env, lambda s, h: status.append(s)))
        return status[0], json.loads(out)

    assert call("GET")[0].startswith("405")
    s, body = call("POST", b'{"op": "stats"}', "Bearer reader-token")
    assert s.startswith("200") and body["ok"]
    s, body = call("POST", b'{"op": "stats"}')
    assert s.startswith("401")
    s, body = call("POST", b"{not json", "Bearer reader-token")
    assert s.startswith("400")


# ── ingestion through the service ───────────────────────────────────────
@pytest.mark.skipif(not HAVE_GIT, reason="git not installed")
def test_ingest_is_confined_to_the_ingest_root_and_reports_conflicts(tmp_path):
    import graph_helpers as H
    from ava_graph.store import GraphStore
    repo = H.make_repo(tmp_path)
    root = tmp_path / "incoming"
    root.mkdir()
    rec, work = H.run(root, repo, name="run1")
    svc = api.GraphService(GraphStore(), TOKENS, ingest_root=root, repo=repo, repo_url=H.REPO_URL,
                           snapshot=tmp_path / "g.json", audit_log=tmp_path / "audit.jsonl")
    ing = lambda **a: _call(svc, "ingest_execution", "ingest-token", **a)  # noqa: E731
    assert _code(ing(record=rec, run_dir="../repo")) == "bad_request"
    assert _code(ing(record=rec, run_dir="nope")) == "not_found"
    res = ing(record=rec, run_dir="run1")
    assert res["ok"] and res["result"]["status"] == "ingested"
    assert (tmp_path / "g.json.journal").exists()             # written ahead, survives a restart
    assert ing(record=rec, run_dir="run1")["result"]["status"] == "unchanged"
    assert _code(ing(record=m.seal({**rec, "seed": 3}), run_dir="run1")) == "conflict"
    bad = dict(rec, test={"id": "changed"})
    assert _code(ing(record=bad, run_dir="run1")) == "bad_request"   # quarantined
    log = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert rec["record_digest"] in log and '"artifacts"' not in log   # digest, never the body
    reloaded = GraphStore.load(tmp_path / "g.json")
    assert reloaded.find("Execution", id=rec["execution_id"])
