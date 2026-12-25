"""Day 8: risk assessment, campaign planning, optimization, scheduling, adaptive policy,
the Forge campaign panel and the hidden-label benchmark.

The fixture is the synthetic ``tinysoc-c`` design (ava_graph/campaign/bench.py), run by a
Python reference simulator.  No HDL simulator runs in these tests."""
import json
import shutil
import threading
from pathlib import Path

import pytest

from ava_graph import api, forge
from ava_graph.campaign import adaptive as A
from ava_graph.campaign import bench as B
from ava_graph.campaign import benchmark as BM
from ava_graph.campaign import common as C
from ava_graph.campaign import effectiveness as E
from ava_graph.campaign import optimize as O
from ava_graph.campaign import planner as P
from ava_graph.campaign import risk as RK
from ava_graph.campaign import scheduler as S
from ava_graph.intel import holdout as HO
from ava_graph.store import GraphStore


@pytest.fixture(scope="module")
def world():
    tmp = B.tmpdir("ava-day8-test-")
    h = BM.history(BM.DEV_SEED, tmp)
    h["graph"] = B.ingest(h["runs"], h["repo"])
    h["tmp"] = tmp
    yield h
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture()
def changed(world, tmp_path):
    """A copy of the fixture repository with shifter and alu_and changed."""
    repo = tmp_path / "repo"
    shutil.copytree(world["repo"], repo)
    B.commit(repo, {"rtl/shifter.sv": HO.rtl_text("shifter", "a >> (b & 31)"),
                    "rtl/alu_and.sv": HO.rtl_text("alu_and", "a | b")}, 40, "update")
    return repo


FILES = ["rtl/alu_and.sv", "rtl/shifter.sv"]


# ---- risk --------------------------------------------------------------------------------------

def test_risk_explains_every_point_and_tags_its_source(world):
    r = RK.assess(world["graph"], files=FILES)
    assert r["assessment_id"].startswith("RA-") and r["executed"] is False
    for key in ("affected_modules", "relevant_changes", "supporting_evidence", "missing_information",
                "scoring_method", "interpretation", "recommended_actions"):
        assert key in r
    for row in r["modules"]:
        assert row["score"] == sum(f["points"] for f in row["factors"])
        for f in row["factors"]:
            assert f["kind"] in ("measured", "heuristic", "missing")
            assert f["kind"] == RK.FACTORS[f["id"]][1]
    sh = next(m for m in r["modules"] if m["module"] == "shifter")
    assert sh["level"] == "high" and {"F1", "F4"} <= {f["id"] for f in sh["factors"]}


def test_missing_coverage_and_missing_tests_never_lower_risk(world):
    r = RK.assess(world["graph"], files=["rtl/core.sv"])
    core = next(m for m in r["modules"] if m["module"] == "core")
    assert core["confidence"] == "insufficient" and core["level"] != "low"
    assert any(f["id"] == "F6" for f in core["factors"])
    lsu = RK.assess(world["graph"], files=["rtl/lsu.sv"])
    row = next(m for m in lsu["modules"] if m["module"] == "lsu")
    assert row["confidence"] == "partial" and any("no coverage data" in x for x in row["missing"])
    assert all(f["points"] >= 0 for f in row["factors"])


def test_dependents_alone_add_no_points(world):
    r = RK.assess(world["graph"], files=["rtl/decode.sv"])
    dec = next(m for m in r["modules"] if m["module"] == "decode")
    assert len(dec["impact"]["tests_reading"]) == 7 and dec["impact"]["instantiated_by"] == ["core"]
    assert not any("depend" in f["name"] or "reader" == f["name"] for f in dec["factors"] if f["id"] not in ("F5",))
    assert "number of dependents or readers (reported as impact only)" in r["scoring_method"]["not_scored"]


def test_configuration_only_change_is_assessed(world):
    r = RK.assess(world["graph"], config_changes={"t-add": {"check_overflow": True}})
    assert r["affected_modules"] and any("F8" in m["measured"] for m in r["modules"])
    assert any("configuration-only" in a for a in r["recommended_actions"])


# ---- planner -----------------------------------------------------------------------------------

def test_plan_has_every_required_field_and_runs_nothing(world):
    p = P.plan(world["graph"], {"kind": "changed_module", "files": FILES}, catalog=B.CATALOG,
               constraints={"max_parallel": 2}, source_revision="abc123")
    for key in ("campaign_id", "objective", "source_revision", "target_modules", "selected_tests", "excluded_tests",
                "priority", "dependencies", "estimated_duration", "expected_diagnostic_value",
                "resource_requirements", "execution_constraints", "evidence_requirements"):
        assert key in p, key
    assert p["state"] == "PLANNED" and p["executed"] is False
    assert set(p["steps"]) == {f"{i}_{n}" for i, n in [(1, "modules"), (2, "tests"), (3, "history"),
                                                       (4, "dependencies"), (5, "coverage_and_risk"), (6, "cost"),
                                                       (7, "prioritize"), (8, "order"), (9, "explain")]}
    names = [s["test"] for s in p["selected_tests"]]
    assert names[0] == "t-decode" and {"t-sll", "t-and"} <= set(names)          # prerequisite first
    assert p["dependencies"] and p["estimated_duration"]["measured_duration_s"] is None
    assert all(e["reason"] for e in p["excluded_tests"])
    assert set(names) | {e["test"] for e in p["excluded_tests"]} == set(B.NAMES)


def test_unmeasured_tests_get_no_invented_duration(world):
    cat = json.loads(json.dumps(B.CATALOG))
    cat["tests"]["t-new"] = {"requires": [], "resources": {"tinysim": 1}, "signoff": False, "runner": "fixture"}
    p = P.plan(world["graph"], {"kind": "broad_regression"}, catalog=cat)
    new = next(s for s in p["selected_tests"] if s["test"] == "t-new")
    assert new["estimated_s"] is None and new["cost"]["seconds"] is None
    assert p["estimated_duration"]["lower_bound"] is True and "t-new" in p["estimated_duration"]["unmeasured_tests"]


def test_mandatory_tests_are_never_dropped_for_budget(world):
    p = P.plan(world["graph"], {"kind": "broad_regression"}, catalog=B.CATALOG, constraints={"budget_s": 0.05})
    assert {s["test"] for s in p["selected_tests"]} == set(B.NAMES)
    b = p["budget"]
    assert b["over_budget"] and b["if_cut_to_budget"]["would_leave_unrun"]
    assert "not applied" in b["if_cut_to_budget"]["note"] and b["trade_offs"]


def test_suggested_cut_keeps_prerequisites_and_costs_include_them(world):
    full = P.plan(world["graph"], {"kind": "transitive_dependents", "files": FILES}, catalog=B.CATALOG)
    budget = full["estimated_duration"]["sequential_s"] * 0.5
    p = P.plan(world["graph"], {"kind": "transitive_dependents", "files": FILES}, catalog=B.CATALOG,
               constraints={"budget_s": budget})
    cut = p["budget"]["if_cut_to_budget"]
    req = {s["test"]: s["requires"] for s in p["selected_tests"]}
    for t in cut["would_run"]:
        assert all(r in cut["would_run"] for r in req.get(t, []))
    est = sum(s["estimated_s"] for s in p["selected_tests"])
    assert abs(p["budget"]["within_budget"]["cost_s"] - est) < 1e-3


def test_new_regression_reproduces_the_failing_test(world):
    p = P.plan(world["graph"], {"kind": "new_regression", "test": "t-sll"}, catalog=B.CATALOG)
    s = next(x for x in p["selected_tests"] if x["test"] == "t-sll")
    assert s["priority"] == "mandatory" and s["repeats"] >= P.REPRODUCE
    with pytest.raises(P.PlanError):
        P.plan(world["graph"], {"kind": "new_regression", "test": "t-missing"})
    with pytest.raises(P.PlanError):
        P.plan(world["graph"], {"kind": "something_else"})


def test_intermittent_test_is_planned_with_repeats(world):
    p = P.plan(world["graph"], {"kind": "changed_module", "files": ["rtl/mul.sv"]}, catalog=B.CATALOG)
    s = next(x for x in p["selected_tests"] if x["test"] == "t-mul")
    assert s["history"]["intermittent"] and s["repeats"] == 5


# ---- optimization ------------------------------------------------------------------------------

def test_every_strategy_returns_a_permutation(world):
    g = world["graph"]
    rk = RK.assess(g, files=FILES)
    from ava_graph.intel import recommend as R
    ctx = {"g": g, "tests": B.NAMES, "files": FILES, "risk": rk, "recs": R.recommend_tests(g, files=FILES),
           "costs": {t: C.cost(g, t) for t in B.NAMES}, "mandatory": [], "seed": 3}
    assert set(O.STRATEGIES) == {"run_all", "random", "dependency", "historical", "risk_weighted",
                                 "recommendation", "combined"}
    for name, fn in O.STRATEGIES.items():
        assert sorted(fn(ctx)) == sorted(B.NAMES), name


def test_select_drops_optional_with_reason_and_keeps_mandatory():
    costs = {"a": {"seconds": 1.0}, "b": {"seconds": 1.0}, "c": {"seconds": None}, "m": {"seconds": 5.0}}
    out = O.select(["a", "b", "c", "m"], costs, 2.0, mandatory=["m"])
    assert out["selected"] == ["m"] and out["over_budget"]
    reasons = {d["test"]: d["reason"] for d in out["dropped"]}
    assert reasons["a"].startswith("budget") and "no measured cost" in reasons["c"]
    out = O.select(["a", "b", "c"], costs, 1.5)
    assert out["selected"] == ["a"] and not out["over_budget"]


# ---- scheduler and adaptive policy -------------------------------------------------------------

def _plan(world, files=FILES, **cons):
    return P.plan(world["graph"], {"kind": "changed_module", "files": files}, catalog=B.CATALOG,
                  constraints={"max_parallel": 2, **cons})


def test_campaign_runs_only_after_a_named_engineer_approves(world, changed, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world))
    runner = B.make_runner(tmp_path / "rd", changed)
    with pytest.raises(S.CampaignError):
        S.run(cdir, runner)
    with pytest.raises(S.CampaignError):
        S.approve(cdir, "")
    with pytest.raises(S.CampaignError):
        S.transition(cdir, "x", "complete")
    S.approve(cdir, "Pavan")
    st = S.run(cdir, runner, workers=2)
    r = st["results"]
    assert st["state"] == "COMPLETED" and st["audit_chain"]["ok"]
    assert set(r["failing_tests"]) == {"t-sll", "t-and"}
    assert [e["action"] for e in st["audit"]][:4] == ["create", "approve", "queue", "start"]
    assert all((cdir / "records" / f"{x['execution_id']}.json").exists() for x in r["results"] if x["execution_id"])
    assert {d["rule"] for d in r["decisions"]} == {"A2"} and all(d["audit_ref"]["hash"] for d in r["decisions"])
    with pytest.raises(S.CampaignError):
        S.run(cdir, runner)                                                      # not re-runnable without approval


def test_tampered_campaign_is_refused(world, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world))
    (cdir / "campaign.json").write_bytes(b"{}")
    with pytest.raises(S.CampaignError):
        S.approve(cdir, "Pavan")


def test_failed_prerequisite_blocks_dependents(world, tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(world["repo"], repo)
    B.commit(repo, {"rtl/decode.sv": HO.rtl_text("decode", "a + 1")}, 41, "update")
    cdir = S.create(tmp_path / "c", _plan(world, ["rtl/decode.sv"]))
    S.approve(cdir, "Pavan")
    r = S.run(cdir, B.make_runner(tmp_path / "rd", repo), workers=2)["results"]
    assert r["failing_tests"] == ["t-decode"]
    assert set(r["blocked"]) == {"t-add", "t-addi", "t-and", "t-mul", "t-sll", "t-sub"}
    assert set(r["unmet"]) >= set(r["blocked"]) and r["passed"] == 0


def test_errors_are_retried_and_fails_are_not(world, changed, tmp_path):
    real = B.make_runner(tmp_path / "rd", changed)
    calls = {}

    def flaky_infra(task):
        calls[task["test"]] = calls.get(task["test"], 0) + 1
        if task["test"] == "t-sll" and calls["t-sll"] == 1:
            raise OSError("simulated licence server timeout")
        return real(task)
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")
    st = S.run(cdir, flaky_infra, workers=1, adaptive=False)
    r = st["results"]
    assert len(r["retried"]) == 1 and "retry" in [e["action"] for e in st["audit"]]
    assert calls["t-and"] == 1 and r["errors"] == 0


def test_unrecoverable_error_fails_the_campaign(world, changed, tmp_path):
    def broken(task):
        raise OSError("no simulator")
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")
    st = S.run(cdir, broken, adaptive=False)
    assert st["state"] == "FAILED" and st["results"]["errors"] >= 1


def test_cancellation_stops_launching(world, changed, tmp_path):
    cdir = S.create(tmp_path / "c", _plan(world, ["rtl/decode.sv"]))
    S.approve(cdir, "Pavan")
    st = S.run(cdir, B.make_runner(tmp_path / "rd", changed), workers=1, cancel_after=1, adaptive=False)
    assert st["state"] == "CANCELLED" and st["results"]["cancelled"] and st["results"]["runs"] == 1
    c2 = S.create(tmp_path / "c2", _plan(world, ["rtl/csr.sv"]))
    assert S.cancel(c2, "Pavan", "not needed") == "CANCELLED"


def test_refused_cancel_leaves_no_marker(world, tmp_path):
    def broken(task):
        raise OSError("no simulator")
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")
    assert S.run(cdir, broken, adaptive=False)["state"] == "FAILED"
    with pytest.raises(S.CampaignError):
        S.cancel(cdir, "Pavan", "too late")
    assert not (cdir / "CANCEL").exists()
    S.approve(cdir, "Pavan")
    st = S.run(cdir, B.make_runner(tmp_path / "rd", world["repo"]), adaptive=False)
    assert st["state"] == "COMPLETED" and st["results"]["runs"] >= 1


def test_resources_limit_parallelism(world, changed, tmp_path):
    cat = json.loads(json.dumps(B.CATALOG))
    cat["resources"] = {"tinysim": 1, "bigmem": 1}
    p = P.plan(world["graph"], {"kind": "changed_module", "files": FILES}, catalog=cat, constraints={"max_parallel": 4})
    cdir = S.create(tmp_path / "c", p)
    S.approve(cdir, "Pavan")
    r = S.run(cdir, B.make_runner(tmp_path / "rd", changed), workers=4, adaptive=False)["results"]
    spans = sorted((x["started_s"], x["ended_s"]) for x in r["results"] if x["execution_id"])
    assert all(b[0] >= a[1] - 1e-6 for a, b in zip(spans, spans[1:]))          # one licence: no overlap


def test_external_runner_needs_explicit_approval(world, changed, tmp_path):
    def ext(task):
        raise AssertionError("must not run")
    ext.external = True
    cdir = S.create(tmp_path / "c", _plan(world))
    S.approve(cdir, "Pavan")
    assert S.run(cdir, ext)["state"] == "BLOCKED"


def test_adaptive_rules_only_add_and_are_explained(world):
    plan = _plan(world)
    res = [{"test": "t-sll", "outcome": "fail", "execution_id": "e1", "final": True},
           {"test": "t-and", "outcome": "pass", "execution_id": "e2", "final": True},
           {"test": "t-and", "outcome": "fail", "execution_id": "e3", "final": True}]
    ds = A.decide(plan, res, [])
    assert {d["rule"] for d in ds} == {"A1", "A2"}
    for d in ds:
        assert {"trigger", "previous_state", "new_information", "rule", "modification", "explanation"} <= set(d)
    assert A.decide(plan, res, ds) == []                                          # never repeated
    with pytest.raises(A.PolicyError):
        A.apply(plan, {"rule": "A9", "modification": {"remove": ["t-sll"]}})
    with pytest.raises(A.PolicyError):
        A.apply(plan, {"rule": "A1", "modification": {"block": ["t-sll"]}})


# ---- API and Forge -----------------------------------------------------------------------------

TOKENS = {api.hash_token("r"): "reader", api.hash_token("a"): {"role": "admin", "name": "Pavan"}}  # decisions need a named token (#267)


def test_api_campaign_ops_and_roles(world, tmp_path):
    root = tmp_path / "campaigns"
    root.mkdir()
    svc = api.GraphService(world["graph"], TOKENS, rate_per_minute=10**6, campaign_root=root,
                           campaign_catalog=B.CATALOG)
    r = svc.handle("r", {"op": "assess_risk", "args": {"files": FILES}})
    assert r["ok"] and r["result"]["overall"] == "high"
    pl = svc.handle("r", {"op": "plan_campaign", "args": {"objective": {"kind": "changed_module", "files": FILES},
                                                          "panel": True}})
    assert pl["ok"] and pl["result"]["forge_panel"]["schema"] == forge.CAMPAIGN_SCHEMA
    plan = P.plan(world["graph"], {"kind": "changed_module", "files": FILES}, catalog=B.CATALOG)
    cid = S.create(root, plan).name
    st = svc.handle("r", {"op": "campaign_status", "args": {"campaign_id": cid}})
    assert st["ok"] and st["result"]["state"] == "PLANNED"
    assert not svc.handle("r", {"op": "campaign_decision", "args": {"campaign_id": cid, "action": "approve",
                                                                     "engineer": "x"}})["ok"]
    ok = svc.handle("a", {"op": "campaign_decision", "args": {"campaign_id": cid, "action": "approve",
                                                               "engineer": "Pavan"}})
    assert ok["ok"] and ok["result"]["state"] == "APPROVED" and ok["result"]["executed"] is False
    assert not svc.handle("r", {"op": "campaign_status", "args": {"campaign_id": "../x"}})["ok"]
    assert "run_campaign" not in api.OPS


def test_forge_campaign_panel_shows_why_and_what_is_unmet(world):
    plan = P.plan(world["graph"], {"kind": "broad_regression"}, catalog=B.CATALOG, constraints={"budget_s": 0.05})
    doc = forge.campaign_panel(plan)
    for key in ("why", "changes", "modules_at_risk", "selected_tests", "excluded_tests", "trade_offs",
                "unmet_requirements", "results", "evidence", "checkpoints"):
        assert key in doc
    assert any(u.startswith("over budget") for u in doc["unmet_requirements"]) and doc["results"] is None
    assert len(json.dumps(doc)) <= forge.MAX_PANEL_BYTES


# ---- effectiveness and benchmark ---------------------------------------------------------------

def test_effectiveness_names_gaps_and_invents_no_coverage(world):
    doc = E.evaluate(world["graph"])
    assert doc["tests"]["t-lw"]["functional_coverage"] is None
    assert doc["tests"]["t-sll"]["source_change_regressions"]
    kinds = {g["kind"] for g in doc["gaps"]}
    assert {"module_without_test", "no_coverage_report", "not_in_graph"} <= kinds


def test_benchmark_labels_are_hidden_from_the_engines():
    assert BM.engine_imports() == []


def test_benchmark_dev_seed_behaviour():
    rows = BM.evaluate_seed(BM.DEV_SEED, execute=False)
    by = {r["scenario"]: r for r in rows}
    assert set(by) == set(BM.SCENARIOS)
    assert by["intermittent"]["own_selection"]["combined"]["detected_any"] is True
    assert by["low_risk"]["own_selection"]["combined"]["selected"] == 0
    assert by["incomplete_coverage"]["undetectable_change"] and "core" in by["incomplete_coverage"]["risk"]["gap_flagged"]
    assert by["config_only"]["own_selection"]["dependency"]["detected_any"] is False
    assert by["config_only"]["own_selection"]["combined"]["detected_any"] is True
    s = BM.summarize(rows)["strategies"]
    assert s["combined"]["detection_rate"] >= s["dependency"]["detection_rate"]


def test_cli_campaign_flow(world, changed, tmp_path, capsys):
    from ava_graph.__main__ import main
    gpath = tmp_path / "graph.json"
    world["graph"].save(gpath)
    cat = tmp_path / "catalog.json"
    cat.write_text(json.dumps(B.CATALOG), encoding="utf-8")
    assert main(["campaign", "risk", "--graph", str(gpath), "--files", *FILES]) == 0
    assert json.loads(capsys.readouterr().out)["overall"] == "high"
    root = tmp_path / "campaigns"
    assert main(["campaign", "plan", "--graph", str(gpath), "--files", *FILES, "--catalog", str(cat),
                 "--out", str(root)]) == 0
    cdir = json.loads(capsys.readouterr().out)["campaign_dir"]
    assert main(["campaign", "run", "--dir", cdir, "--runner", "fixture", "--repo", str(changed)]) == 2
    assert main(["campaign", "run", "--dir", cdir]) == 2
    capsys.readouterr()
    assert main(["campaign", "approve", "--dir", cdir, "--engineer", "Pavan"]) == 0
    assert main(["campaign", "run", "--dir", cdir, "--runner", "fixture", "--repo", str(changed)]) == 0
    capsys.readouterr()
    assert main(["campaign", "status", "--dir", cdir]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["state"] == "COMPLETED" and st["audit_chain"]["ok"]

