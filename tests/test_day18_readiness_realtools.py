"""Day 18 with real tools: Verilator coverage, a stale-evidence round, the API and the dossier.

Skipped unless Verilator, Icarus, Yosys, yosys-smtbmc, z3 and cocotb are installed (CI has none of them).
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ava_graph import api
from ava_graph.planning import engine as PE
from ava_graph.readiness import coverage as CV, dossier as DS, service as RS
from ava_graph.store import GraphStore
from ava_graph.vcampaign import tools as T

ROOT = Path(__file__).resolve().parents[1]
NEED = ("verilator", "iverilog", "yosys", "yosys-smtbmc", "z3", "cocotb-config")
pytestmark = pytest.mark.skipif(not all(T.available(n) for n in NEED), reason="EDA tools not installed")
# two admins: the waiver requester and approver are the two token holders, not typed names (#267)
TOKENS = {api.hash_token("admin-token"): {"role": "admin", "name": "Asha"},
          api.hash_token("ravi-token"): {"role": "admin", "name": "Ravi"}, api.hash_token("read-token"): "reader"}


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e", *a], check=True,
                   capture_output=True)


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "r"
    for src in ("phase15", "phase18", "ava_graph/vcampaign/drivers"):
        shutil.copytree(ROOT / src, r / src, ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "base")
    return r


def _run(repo, root, tests, nonce):
    cat = json.loads((repo / "phase18/catalog.json").read_text(encoding="utf-8"))
    spec = PE.vspec_for(tests, cat, nonce, [])
    return PE.day14_executor(root, repo, "tester", workers=2)(spec, nonce)


def test_real_coverage_then_an_rtl_change_makes_it_stale(repo, tmp_path):
    root = tmp_path / "campaigns"
    res = _run(repo, root, ["t_fifo_sim", "t_fifo_formal", "t_rst_sim"], "cov1")
    assert res["analysis"]["vstate"] == "COMPLETED"
    dats = list(Path(res["run_root"]).rglob("coverage.dat"))
    assert len(dats) == 2
    pts = CV.parse_coverage_dat(dats[0].read_bytes())
    assert {p["family"] for p in pts} >= {"v_line", "v_branch", "v_toggle"}
    a, d = RS.run(repo, "phase18/catalog.json", "phase18/requirements.json", "phase18/policy.json",
                  RS.find_campaigns(root), as_of="2026-12-24")
    fifo = {o["coverage_type"]: o for o in a["coverage"]["observations"] if o["module"] == "mc_fifo"}
    assert fifo["line"]["fresh"] and fifo["line"]["denominator"] > 0 and fifo["line"]["integrity"] == "VALID"
    assert a["coverage"]["availability"]["mc_alu"]["line"] == "NOT_MEASURED"   # no ALU run in this campaign
    assert a["tests"]["t_fifo_sim"]["state"] == "PASS" and a["tests"]["t_alu_sim"]["state"] == "NOT_EXECUTED"
    assert d["assessment"]["readiness"]["state"] in ("INCOMPLETE", "NOT_READY")
    # change the FIFO: its evidence and coverage go stale, the reset synchroniser's stays fresh
    p = repo / "phase15/rtl/mc_fifo.sv"
    p.write_text(p.read_text(encoding="utf-8") + "// edit\n", encoding="utf-8")
    b, _ = RS.run(repo, "phase18/catalog.json", "phase18/requirements.json", "phase18/policy.json",
                  RS.find_campaigns(root), as_of="2026-12-24")
    assert b["tests"]["t_fifo_sim"]["state"] == "STALE" and b["tests"]["t_rst_sim"]["state"] == "PASS"
    assert all(not o["fresh"] for o in b["coverage"]["observations"] if o["module"] == "mc_fifo")
    assert not DS.verify(d, b)["ok"]


def test_api_assesses_traces_and_records_waivers(repo, tmp_path):
    root = tmp_path / "campaigns"
    _run(repo, root, ["t_rst_sim"], "api1")
    svc = api.GraphService(GraphStore(), TOKENS, rate_per_minute=10**6, campaign_root=root, repo=repo)
    r = svc.handle("read-token", {"op": "readiness_assess", "args": {"as_of": "2026-12-24"}})
    assert not r["ok"] and r["error"]["code"] in ("forbidden", "unauthorized")
    r = svc.handle("admin-token", {"op": "readiness_assess", "args": {"as_of": "2026-12-24"}})
    assert r["ok"], r
    rid = r["result"]["assessment_id"]
    assert r["result"]["forge_panel"]["state"] in ("INCOMPLETE", "NOT_READY")
    t = svc.handle("read-token", {"op": "readiness_trace", "args": {"assessment_id": rid, "requirement": "REQ-RST-01"}})
    assert t["ok"] and t["result"]["objectives"]["mc.rst.sync"]["tests"]["t_rst_sim"]["state"] == "PASS"
    assert svc.handle("read-token", {"op": "readiness_verify", "args": {"assessment_id": rid}})["result"]["ok"]
    w = svc.handle("admin-token", {"op": "readiness_waiver", "args": {
        "action": "request", "by": "Asha", "objectives": ["mc.alu.formal"], "justification": "j", "risk": "r",
        "evidence": ["note"], "policy_version": "1.0.0", "review_by": "2027-01-31"}})
    wid = w["result"]["waiver_id"]
    same = svc.handle("admin-token", {"op": "readiness_waiver", "args": {"action": "approve", "waiver_id": wid}})
    assert not same["ok"] and same["error"]["code"] == "conflict"
    ok = svc.handle("ravi-token", {"op": "readiness_waiver", "args": {"action": "approve", "waiver_id": wid}})
    assert ok["result"]["state"] == "APPROVED"
    lst = svc.handle("read-token", {"op": "readiness_list", "args": {}})
    assert [x["assessment_id"] for x in lst["result"]["assessments"]] == [rid]
