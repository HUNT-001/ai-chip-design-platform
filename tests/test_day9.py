"""Day 9: reliability, data consistency, security and recovery.

Every failure here is simulated with controlled fixtures on the synthetic
``tinysoc-c`` design (ava_graph/campaign/bench.py).  No destructive test touches
real data, and nothing malicious is executed: the resource-limit tests run a
bounded busy loop and a bounded allocation under limits.
"""
import json
import shutil
import threading
from pathlib import Path

import pytest

from ava_graph import api
from ava_graph.campaign import bench as B
from ava_graph.campaign import benchmark as BM
from ava_graph.campaign import planner as P
from ava_graph.campaign import scheduler as S
from ava_graph.ingest import records
from ava_graph.store import GraphStore


@pytest.fixture(scope="module")
def world():
    tmp = B.tmpdir("ava-day9-test-")
    h = BM.history(BM.DEV_SEED, tmp)
    h["graph"] = B.ingest(h["runs"], h["repo"])
    h["tmp"] = tmp
    yield h
    shutil.rmtree(tmp, ignore_errors=True)


FILES = ["rtl/alu_and.sv", "rtl/shifter.sv"]
TOKENS = {api.hash_token("r"): "reader", api.hash_token("i"): "ingester", api.hash_token("a"): "admin"}


def _plan(world, files=FILES):
    return P.plan(world["graph"], {"kind": "changed_module", "files": files}, catalog=B.CATALOG,
                  constraints={"max_parallel": 2})


def _runner(world, tmp_path):
    return B.make_runner(tmp_path / "rd", world["repo"])


# ---- reproductions of Day 9 audit findings (red on main b7568d7f) -----------------------------

def test_torn_journal_tail_does_not_stop_the_graph_loading(world, tmp_path):
    snap = tmp_path / "graph.json"
    g = GraphStore()
    g.save(snap)
    rec, work = world["runs"][0]
    records.ingest_record(g, rec, work)
    g.flush_journal(snap)
    jp = snap.with_name(snap.name + ".journal")
    data = jp.read_bytes()
    jp.write_bytes(data[:-25])  # a crash in the middle of the last append
    g2 = GraphStore.load(snap)
    assert g2.load_warnings and "torn" in g2.load_warnings[0]
    jp.write_bytes(b"{not json}\n" + data)  # damage in the middle is corruption, not a crash
    with pytest.raises(Exception):
        GraphStore.load(snap)


def test_interrupted_ingest_is_completed_on_retry(world, monkeypatch):
    rec, work = world["runs"][0]
    g = GraphStore()
    real = g.upsert_edge

    def flaky(kind, *a, **k):
        if kind == "EXECUTION_AT_REVISION":
            raise OSError("disk full")
        return real(kind, *a, **k)
    monkeypatch.setattr(g, "upsert_edge", flaky)
    with pytest.raises(OSError):
        records.ingest_record(g, rec, work)
    monkeypatch.setattr(g, "upsert_edge", real)
    res = records.ingest_record(g, rec, work)
    assert res.status == "ingested"
    x = g.find("Execution", id=rec["execution_id"])
    assert g.out(x, "EXECUTION_AT_REVISION")


def test_unexpected_error_inside_a_run_fails_the_campaign(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")

    def boom(rec, work):
        raise RuntimeError("graph store unavailable")
    with pytest.raises(RuntimeError):
        S.run(cdir, _runner(world, tmp_path), adaptive=False, on_record=boom)
    assert S.state(cdir) == "FAILED"
    last = S.status(cdir)["audit"][-1]
    assert last["data"]["error_class"] == "infrastructure_failure"
    assert (cdir / "results.json").exists()


def test_tampered_record_is_not_counted_as_a_verdict(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world, ["rtl/csr.sv"]))
    S.approve(cdir, "Pavan")
    inner = _runner(world, tmp_path)

    def tamper(task):
        rec, work = inner(task)
        flipped = "fail" if rec["execution"]["outcome"] == "pass" else "pass"
        rec = dict(rec, execution={**rec["execution"], "outcome": flipped})  # digest no longer matches
        return rec, work
    st = S.run(cdir, tamper, adaptive=False)
    rows = [r for r in st["results"]["results"] if r["final"]]
    assert rows and all(r["outcome"] == "error" for r in rows)
    assert {r["error_class"] for r in rows} == {"evidence_validation_failure"}
    assert st["state"] == "FAILED"


def test_interrupted_campaign_is_recovered_and_resumed(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")
    inner = _runner(world, tmp_path)
    calls = []

    def dies_after_two(task):
        calls.append(task["execution_id"])
        if len(calls) == 3:
            raise KeyboardInterrupt  # the worker process is killed mid-campaign
        return inner(task)
    with pytest.raises(KeyboardInterrupt):
        S.run(cdir, dies_after_two, workers=1, adaptive=False)
    assert S.state(cdir) == "STARTED"
    kept = sorted(p.name for p in (cdir / "records").iterdir())
    assert len(kept) == 2
    rep = S.recover(cdir, "Pavan")
    assert rep["state"] == "BLOCKED" and rep["records_kept"] == 2
    S.approve(cdir, "Pavan", note="resume after interruption")
    st = S.run(cdir, inner, workers=1, adaptive=False)
    assert st["state"] in ("COMPLETED", "FAILED") and st["state"] != "STARTED"
    reused = [r for r in st["results"]["results"] if r.get("reused")]
    assert len(reused) == 2
    assert all(r["record_digest"] for r in reused)


# ---- security reproductions (red on main b7568d7f) -------------------------------------------

def test_isolated_run_does_not_pass_host_secrets_and_records_the_limits(tmp_path, monkeypatch):
    from ava_evidence import manifest as m
    import sys
    monkeypatch.setenv("AVA_FAKE_SECRET", "s3cr3t-value")
    (tmp_path / "probe.py").write_text("import os\nprint(os.environ.get('AVA_FAKE_SECRET', 'absent'))\n",
                                       encoding="utf-8")
    rec = m.new_record(activity="simulation", test_id="probe")
    rec = m.run_and_record(rec, [sys.executable, "probe.py"], tmp_path, inputs=["probe.py"],
                           isolation={"cpu_s": 10, "memory_mb": 512})
    out = (tmp_path / ".evidence_logs" / rec["execution_id"] / "stdout.txt").read_text(encoding="utf-8")
    assert "s3cr3t" not in out and out.strip() == "absent"
    iso = rec["execution"]["isolation"]
    assert iso["env"] == "allow-list" and iso["sandbox"] is False


def test_deeply_nested_request_is_rejected_not_crashing(world):
    import io
    svc = api.GraphService(world["graph"], TOKENS, rate_per_minute=10**6)
    body = b"[" * 200000 + b"]" * 200000
    environ = {"REQUEST_METHOD": "POST", "CONTENT_LENGTH": str(len(body)), "HTTP_AUTHORIZATION": "Bearer r",
               "wsgi.input": io.BytesIO(body), "REMOTE_ADDR": "10.0.0.1"}
    seen = {}
    out = api.wsgi_app(svc)(environ, lambda s, h: seen.setdefault("status", s))
    doc = json.loads(b"".join(out))
    assert not doc["ok"] and seen["status"].startswith("400")


def test_repeated_bad_tokens_from_one_client_are_rate_limited(world):
    svc = api.GraphService(world["graph"], TOKENS, rate_per_minute=10**6)
    codes = [svc.handle(f"guess-{i}", {"op": "stats"}, client="10.0.0.9")["error"]["code"] for i in range(40)]
    assert codes[0] == "unauthorized" and codes[-1] == "rate_limited"
    ok = svc.handle("r", {"op": "stats"}, client="10.0.0.10")
    assert ok["ok"]  # another client is not locked out


# ---- failure injection: each test names the failure it simulates -----------------------------

def _svc(world, tmp_path, **kw):
    return api.GraphService(world["graph"], TOKENS, rate_per_minute=10**6, **kw)


def test_duplicate_approval_is_refused_and_logged_once(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world))
    errors = []

    def approve():
        try:
            S.approve(cdir, "Pavan")
        except S.CampaignError as e:
            errors.append(str(e))
    ts = [threading.Thread(target=approve) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    actions = [e["action"] for e in S.status(cdir)["audit"]]
    assert actions.count("approve") == 1 and len(errors) == 7
    assert S.status(cdir)["audit_chain"]["ok"]


def test_concurrent_runs_of_one_campaign_cannot_both_start(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world, ["rtl/csr.sv"]))
    S.approve(cdir, "Pavan")
    inner = _runner(world, tmp_path)
    gate = threading.Event()

    def slow(task):
        gate.wait(10)
        return inner(task)
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("st", S.run(cdir, slow, workers=1, adaptive=False)))
    t.start()
    for _ in range(200):
        if (cdir / "run.lock").exists():
            break
        threading.Event().wait(0.01)
    with pytest.raises(S.CampaignError):
        S.run(cdir, inner, adaptive=False)
    gate.set()
    t.join()
    assert out["st"]["state"] == "COMPLETED" and out["st"]["audit_chain"]["ok"]
    assert [e["action"] for e in out["st"]["audit"]].count("start") == 1


def test_execution_timeout_is_an_execution_failure_not_a_test_failure(world, tmp_path):
    from ava_evidence import manifest as m
    import sys
    cdir = S.create(tmp_path / "c", _plan(world, ["rtl/csr.sv"]))
    S.approve(cdir, "Pavan")
    (tmp_path / "hang.py").write_text("import time\ntime.sleep(30)\n", encoding="utf-8")

    def hangs(task):
        rec = m.new_record(activity="simulation", test_id=task["test"], execution_id=task["execution_id"],
                           campaign_id=task["campaign_id"])
        return m.run_and_record(rec, [sys.executable, "hang.py"], tmp_path, inputs=["hang.py"], timeout=0.5), tmp_path
    st = S.run(cdir, hangs, adaptive=False)
    final = [r for r in st["results"]["results"] if r["final"]]
    assert {r["error_class"] for r in final} == {"execution_failure"}
    assert st["state"] == "FAILED" and st["results"]["dead_letter"]


def test_cpu_exhaustion_is_stopped_by_the_limit_and_recorded(tmp_path):
    from ava_evidence import manifest as m
    import os
    import sys
    if os.name != "posix":
        pytest.skip("resource limits are applied on POSIX only")
    (tmp_path / "spin.py").write_text("while True:\n    pass\n", encoding="utf-8")
    rec = m.new_record(activity="simulation", test_id="spin")
    rec = m.run_and_record(rec, [sys.executable, "spin.py"], tmp_path, inputs=["spin.py"], timeout=20,
                           isolation={"cpu_s": 1})
    ex = rec["execution"]
    assert ex["outcome"] == "error" and ex["isolation"]["limits"] == {"cpu_s": 1}
    assert ex.get("signal") or ex.get("error") == "timeout"


def test_runner_component_missing_is_classified_unavailable(world, tmp_path):
    from ava_graph import reliability as REL
    cdir = S.create(tmp_path / "c", _plan(world, ["rtl/csr.sv"]))
    S.approve(cdir, "Pavan")

    def no_tool(task):
        raise REL.ComponentUnavailable("verilator not installed")
    st = S.run(cdir, no_tool, adaptive=False)
    assert {r["error_class"] for r in st["results"]["dead_letter"]} == {"component_unavailable"}
    retries = [e for e in st["audit"] if e["action"] == "retry"]
    assert retries and all(e["data"]["error_class"] == "component_unavailable" for e in retries)


def test_health_reports_stuck_campaign_and_missing_storage(world, tmp_path):
    root = tmp_path / "campaigns"
    root.mkdir()
    cdir = S.create(root, _plan(world))
    S.approve(cdir, "Pavan")
    inner = _runner(world, tmp_path)
    n = []

    def dies(task):
        n.append(1)
        if len(n) == 2:
            raise KeyboardInterrupt
        return inner(task)
    with pytest.raises(KeyboardInterrupt):
        S.run(cdir, dies, workers=1, adaptive=False)
    svc = _svc(world, tmp_path, campaign_root=root, ingest_root=tmp_path / "missing-artifacts")
    h = svc.handle("r", {"op": "health"})["result"]
    assert h["status"] == "degraded"
    assert "ingest_root" in h["failing_parts"] and "campaigns" in h["failing_parts"]
    assert h["parts"]["campaigns"]["stuck"][0]["campaign_id"] == cdir.name
    S.recover(cdir, "Pavan")
    h2 = svc.handle("r", {"op": "health"})["result"]
    assert not h2["parts"]["campaigns"]["stuck"]


def test_panel_failure_degrades_to_status_without_panel(world, tmp_path, monkeypatch):
    from ava_graph import forge
    root = tmp_path / "campaigns"
    root.mkdir()
    cid = S.create(root, _plan(world)).name
    svc = _svc(world, tmp_path, campaign_root=root)

    def broken(*a, **k):
        raise KeyError("panel field")
    monkeypatch.setattr(forge, "campaign_panel", broken)
    r = svc.handle("r", {"op": "campaign_status", "args": {"campaign_id": cid}})
    assert r["ok"] and r["result"]["state"] == "PLANNED" and r["result"]["forge_panel"] is None
    assert r["result"]["panel_error"]["error_class"] == "presentation_failure"


def test_torn_campaign_audit_is_untrusted_then_repaired_by_recover(world, tmp_path):
    root = tmp_path / "campaigns"
    root.mkdir()
    cdir = S.create(root, _plan(world))
    S.approve(cdir, "Pavan")
    S.transition(cdir, "ava-scheduler", "queue")
    with open(cdir / "audit.jsonl", "ab") as fh:
        fh.write(b'{"action": "start", "da')  # crash in the middle of an append
    svc = _svc(world, tmp_path, campaign_root=root)
    r = svc.handle("r", {"op": "campaign_status", "args": {"campaign_id": cdir.name}})
    assert r["ok"] and r["result"]["state"] == "UNTRUSTED"
    rep = S.recover(cdir, "Pavan")
    assert rep["state"] == "BLOCKED" and rep["audit_tail_set_aside"]
    assert S.status(cdir)["audit_chain"]["ok"]
    assert list(cdir.glob("audit.torn.*"))  # the torn bytes are kept, not deleted


def test_api_errors_carry_request_id_and_class(world, tmp_path):
    svc = _svc(world, tmp_path)
    r = svc.handle("r", {"op": "patch_decision", "args": {}}, request_id="trace-123")
    assert r["request_id"] == "trace-123" and r["error"]["code"] == "forbidden"
    r2 = svc.handle("r", {"op": "stats"}, request_id="bad id with spaces")
    assert r2["ok"] and r2["request_id"].startswith("req-")


def test_restart_reloads_every_ingested_execution(world, tmp_path):
    snap = tmp_path / "g.json"
    g = GraphStore()
    g.save(snap)
    for rec, work in world["runs"][:5]:
        records.ingest_record(g, rec, work)
    g.flush_journal(snap)
    g2 = GraphStore.load(snap)  # a new process after a restart
    assert {g.nodes[x]["props"]["id"] for x in g.of_kind("Execution")} == \
        {g2.nodes[x]["props"]["id"] for x in g2.of_kind("Execution")}
    assert not g2.load_warnings


def test_reconcile_finds_and_repairs_gaps_between_records_and_graph(world, tmp_path):
    from ava_graph import ops
    root = tmp_path / "campaigns"
    root.mkdir()
    cdir = S.create(root, _plan(world))
    S.approve(cdir, "Pavan")
    S.run(cdir, _runner(world, tmp_path), adaptive=False)  # records written, graph never told
    g = GraphStore()
    rep = ops.reconcile(root, g)
    assert rep["missing_in_graph"] and not rep["consistent"]
    bad = next(iter(sorted((cdir / "records").glob("*.json"))))
    doc = json.loads(bad.read_bytes())
    doc["execution"]["outcome"] = "pass" if doc["execution"]["outcome"] == "fail" else "fail"
    bad.write_bytes(json.dumps(doc).encode())  # a record edited after sealing
    rep2 = ops.reconcile(root, g, ingest=True)
    assert rep2["unverified_records"] == [f"{cdir.name}/{bad.name}"]
    assert rep2["ingested"] and all(i["artifacts_rehashed"] for i in rep2["ingested"])
    assert ops.reconcile(root, g)["missing_in_graph"] == []


def test_backup_verify_and_restore_detect_damage_and_mark_restored(world, tmp_path):
    from ava_graph import ops
    root = tmp_path / "campaigns"
    root.mkdir()
    cdir = S.create(root, _plan(world, ["rtl/csr.sv"]))
    S.approve(cdir, "Pavan")
    S.run(cdir, _runner(world, tmp_path), adaptive=False)
    snap = tmp_path / "g.json"
    world["graph"].save(snap)
    pkg = tmp_path / "pkg"
    info = ops.backup(pkg, snapshot=snap, campaign_root=root)
    assert ops.verify_package(pkg)["ok"]
    victim = next(p for p in (pkg / "data" / "campaigns").rglob("*.json") if "records" in p.parts)
    victim.write_bytes(victim.read_bytes()[:-10])  # storage corruption
    v = ops.verify_package(pkg)
    assert not v["ok"] and len(v["changed"]) == 1
    with pytest.raises(ValueError):
        ops.restore(pkg, tmp_path / "r1", "Pavan")
    rep = ops.restore(pkg, tmp_path / "r2", "Pavan", allow_partial=True)
    assert rep["skipped_damaged"] and rep["restored"] == info["files"] - 1
    rc = tmp_path / "r2" / "campaigns" / cdir.name
    assert S.status(rc)["audit"][-1]["action"] == "restore" and S.status(rc)["audit_chain"]["ok"]
    assert S.state(rc) == S.state(cdir)
    assert GraphStore.load(tmp_path / "r2" / "graph" / "g.json").revision > 0


def test_campaign_records_are_ingestible(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")
    st = S.run(cdir, _runner(world, tmp_path), adaptive=False)
    g = GraphStore()
    for r in st["results"]["results"]:
        if r.get("execution_id") and r.get("record_digest"):
            rec = json.loads((cdir / "records" / f"{r['execution_id']}.json").read_bytes())
            res = records.ingest_record(g, rec, Path(r["run_dir"]))
            assert res.status == "ingested", res.reason


def test_execution_facts_memo_is_scoped_and_follows_writes(world):
    from ava_graph.intel import history as H
    g = GraphStore()
    rec, work = world["runs"][0]
    records.ingest_record(g, rec, work)
    x = g.find("Execution", id=rec["execution_id"])
    with H.memoized(g):
        first = H.facts(g, x)
        first["outcome"] = "mutated by a caller"
        assert H.facts(g, x)["outcome"] == rec["execution"]["outcome"]  # callers get copies
        g.upsert_node("Execution", {"id": rec["execution_id"]}, {"trust": "CHANGED"})
        assert H.facts(g, x)["trust"] == "CHANGED"  # a write changes the revision, so no stale hit
    # Day 12: facts are cached per graph revision, inside or outside the block.  An
    # edit made in place, bypassing the store, is not seen until invalidate().
    g.nodes[x]["props"]["trust"] = "EDITED IN PLACE"
    assert H.facts(g, x)["trust"] == "CHANGED"
    H.invalidate(g)
    assert H.facts(g, x)["trust"] == "EDITED IN PLACE"
