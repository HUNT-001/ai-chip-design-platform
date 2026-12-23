"""Day 15 with real tools: a fault commit planned, run through the Day 14 orchestrator, expanded, cached.

Skipped unless Verilator, Icarus, Yosys, yosys-smtbmc, z3 and cocotb are installed (CI has none of them).
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ava_graph.planning import cache as CA, engine as E, knowledge as K, service as SV
from ava_graph.vcampaign import tools as T

ROOT = Path(__file__).resolve().parents[1]
NEED = ("verilator", "iverilog", "yosys", "yosys-smtbmc", "z3", "cocotb-config")
pytestmark = pytest.mark.skipif(not all(T.available(n) for n in NEED), reason="EDA tools not installed")


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e", *a], check=True,
                   capture_output=True)


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "r"
    for src in ("phase15", "ava_graph/vcampaign/drivers"):
        shutil.copytree(ROOT / src, r / src, ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "base")
    p = r / "phase15/rtl/mc_ctrl.sv"
    p.write_text(p.read_text(encoding="utf-8").replace("      ERR:  state_d = ERR;", "      ERR:  state_d = IDLE;"),
                 encoding="utf-8")
    _git(r, "commit", "-qam", "ERR no longer sticky")
    return r


def test_a_real_fault_is_caught_expanded_and_its_results_reused(repo, tmp_path):
    b = SV.plan_change(repo, "HEAD~1", "HEAD", "phase15/catalog.json", probe=T.probe)
    plan = b["plan"]
    assert plan["status"] == "READY" and {"t_ctrl_sim", "t_ctrl_formal", "t_top_smoke"} <= set(plan["selected"])
    cat = b["catalog"]
    files = {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8") for p in (repo / "phase15/rtl").glob("*")}
    model = K.build(cat, files)
    cache = CA.Cache(tmp_path / "cache")
    ex = E.day14_executor(tmp_path / "camps", repo, "Pavan")
    d = E.create(tmp_path / "plans", plan, b["impact"], b["risk"])
    E.approve(d, "Pavan")
    rep = E.execute(d, model, cat, repo, ex, cache=cache, probe=T.probe)
    a = rep["assessment"]
    assert a["stop"] == "MANDATORY_OBJECTIVE_FAILED" and not a["success"]
    assert {"t_ctrl_sim", "t_ctrl_formal", "t_top_smoke"} <= set(a["failed_tests"])
    assert rep["added_by_expansion"] and rep["rounds"][0]["decisions"][0]["rule"] == "E1"
    # the same plan again: every result comes from the cache, re-validated, with the same outcomes
    d2 = E.create(tmp_path / "plans2", plan, b["impact"], b["risk"])
    E.approve(d2, "Pavan")
    rep2 = E.execute(d2, model, cat, repo, ex, cache=cache, probe=T.probe)
    assert rep2["actual"]["tests_run"] == 0 and rep2["actual"]["tests_reused"] == len(rep["settled"])
    assert {t: r["outcome"] for t, r in rep2["settled"].items()} == {t: r["outcome"] for t, r in rep["settled"].items()}
