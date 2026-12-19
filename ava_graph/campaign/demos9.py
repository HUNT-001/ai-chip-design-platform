"""The Day 9 demonstrations, on the synthetic tinysoc-c fixture, with real fixture runs.

    python -m ava_graph.campaign.demos9 --out docs/day9/demo/demos.json

1. A controlled component failure and recovery: a worker dies mid-campaign; health
   reports the stuck campaign; ``recover`` keeps the records and blocks the campaign;
   a re-approved run reuses the verified records and finishes; reconcile finds the
   records the graph lacks and ingests them.  A missing artifact store degrades the
   service instead of stopping it.
2. (performance) is ``python -m ava_graph.bench.perf9``.
3. Security: unauthorised and untrusted operations are rejected - a reader approving a
   campaign, a path-traversal id, token guessing, a deeply nested body, a host secret
   offered to an isolated run, a record edited after sealing.

Nothing here touches real data or runs anything malicious.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict

from ava_evidence import manifest as M

from .. import api, ops
from . import bench as B
from . import benchmark as BM
from . import planner as P
from . import scheduler as S

TOKENS = {api.hash_token("demo-reader"): "reader", api.hash_token("demo-admin"): "admin"}


def demo_recovery(tmp: Path) -> Dict[str, Any]:
    h = BM.history(BM.DEV_SEED, tmp / "hist")
    g = B.ingest(h["runs"], h["repo"])
    root = tmp / "campaigns"
    root.mkdir()
    plan = P.plan(g, {"kind": "changed_module", "files": ["rtl/alu_and.sv", "rtl/shifter.sv"]},
                  catalog=B.CATALOG, constraints={"max_parallel": 1})
    cdir = S.create(root, plan)
    S.approve(cdir, "Pavan (demo approval)")
    inner = B.make_runner(tmp / "runs", h["repo"])
    calls = []

    def worker_dies(task):
        calls.append(task["execution_id"])
        if len(calls) == 3:
            raise KeyboardInterrupt("simulated worker kill")
        return inner(task)
    try:
        S.run(cdir, worker_dies, workers=1, adaptive=False)
    except KeyboardInterrupt:
        pass
    after_kill = S.state(cdir)
    svc = api.GraphService(g, TOKENS, campaign_root=root, ingest_root=tmp / "artifact-store-offline",
                           rate_per_minute=10 ** 6)
    health = svc.handle("demo-reader", {"op": "health"})["result"]
    query_still_works = svc.handle("demo-reader", {"op": "regression_events"})["ok"]
    rec = S.recover(cdir, "Pavan (demo)")
    S.approve(cdir, "Pavan (demo approval)", note="resume after the worker was lost")
    st = S.run(cdir, inner, workers=1, adaptive=False)
    before = ops.reconcile(root, g)
    fixed = ops.reconcile(root, g, ingest=True)
    return {"state_after_worker_kill": after_kill, "records_left_by_killed_run": len(calls) - 1,
            "health_while_stuck": {"status": health["status"], "failing_parts": health["failing_parts"],
                                   "stuck": [s["campaign_id"] for s in health["parts"]["campaigns"]["stuck"]]},
            "queries_answer_while_degraded": query_still_works,
            "recover": {k: rec[k] for k in ("state", "records_kept", "records_unverified")},
            "resumed_run": {"state": st["state"], "runs": st["results"]["runs"],
                            "reused_records": st["results"]["reused_records"],
                            "failing_tests": st["results"]["failing_tests"]},
            "audit_actions": [e["action"] for e in st["audit"]], "audit_chain": st["audit_chain"],
            "reconcile_before": {k: before[k] for k in ("records", "missing_in_graph", "consistent")},
            "reconcile_after_ingest": {"ingested": [i["execution_id"] for i in fixed["ingested"]],
                                       "consistent": fixed["consistent"]}}


def demo_security(tmp: Path) -> Dict[str, Any]:
    h = BM.history(BM.DEV_SEED, tmp / "hist2")
    g = B.ingest(h["runs"], h["repo"])
    root = tmp / "campaigns2"
    root.mkdir()
    plan = P.plan(g, {"kind": "changed_module", "files": ["rtl/csr.sv"]}, catalog=B.CATALOG)
    cid = S.create(root, plan).name
    svc = api.GraphService(g, TOKENS, campaign_root=root, rate_per_minute=10 ** 6)
    out: Dict[str, Any] = {}
    r = svc.handle("demo-reader", {"op": "campaign_decision",
                                   "args": {"campaign_id": cid, "action": "approve", "engineer": "x"}})
    out["reader_approves_campaign"] = r["error"]["code"]
    r = svc.handle("demo-reader", {"op": "campaign_status", "args": {"campaign_id": "../../etc"}})
    out["path_traversal_campaign_id"] = r["error"]["code"]
    codes = [svc.handle(f"guess-{i}", {"op": "stats"}, client="203.0.113.7")["error"]["code"] for i in range(25)]
    out["token_guessing"] = {"first": codes[0], "after_20": codes[-1]}
    body = b"[" * 100000 + b"]" * 100000
    env = {"REQUEST_METHOD": "POST", "CONTENT_LENGTH": str(len(body)), "HTTP_AUTHORIZATION": "Bearer demo-reader",
           "wsgi.input": io.BytesIO(body), "REMOTE_ADDR": "203.0.113.8"}
    seen: Dict[str, str] = {}
    json.loads(b"".join(api.wsgi_app(svc)(env, lambda s, hd: seen.setdefault("status", s))))
    out["nested_json_body"] = seen["status"]
    os.environ["AVA_DEMO_SECRET"] = "demo-secret-value"
    try:
        work = tmp / "iso"
        work.mkdir()
        (work / "probe.py").write_text("import os\nprint(os.environ.get('AVA_DEMO_SECRET', 'absent'))\n",
                                       encoding="utf-8")
        rec = M.run_and_record(M.new_record(activity="simulation", test_id="probe"), [sys.executable, "probe.py"],
                               work, inputs=["probe.py"], isolation={"cpu_s": 10, "memory_mb": 512})
        seen_by_child = (work / ".evidence_logs" / rec["execution_id"] / "stdout.txt").read_text(encoding="utf-8").strip()
    finally:
        os.environ.pop("AVA_DEMO_SECRET", None)
    out["host_secret_seen_by_isolated_run"] = seen_by_child
    out["isolation_recorded"] = rec["execution"]["isolation"]
    cdir = root / cid
    S.approve(cdir, "Pavan (demo approval)")
    inner = B.make_runner(tmp / "runs2", h["repo"])

    def edits_record(task):
        r, w = inner(task)
        flipped = "fail" if r["execution"]["outcome"] == "pass" else "pass"
        return dict(r, execution={**r["execution"], "outcome": flipped}), w
    st = S.run(cdir, edits_record, adaptive=False)
    out["record_edited_after_sealing"] = {"state": st["state"],
                                          "classes": sorted({d["error_class"] for d in st["results"]["dead_letter"]})}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    tmp = B.tmpdir("ava-day9-demo-")
    try:
        doc = {"demo1_failure_and_recovery": demo_recovery(tmp), "demo3_security": demo_security(tmp),
               "labels": ["synthetic fixture design and simulator; fixture runs are real processes",
                          "the worker kill is simulated by an exception in the runner",
                          "approval names are demo values, not real sign-offs"]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    Path(a.out).write_text(json.dumps(doc, indent=1, sort_keys=True, default=str), encoding="utf-8")
    print(json.dumps({"demo1": doc["demo1_failure_and_recovery"]["resumed_run"]["state"],
                      "demo3": doc["demo3_security"]["reader_approves_campaign"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
