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
        rec = dict(rec, execution={**rec["execution"], "outcome": "pass"})  # digest no longer matches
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
