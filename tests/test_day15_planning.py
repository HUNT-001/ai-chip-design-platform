"""Day 15: change impact, risk, risk-aware selection, cache identity, adaptive execution.

Everything here runs without EDA tools: designs are small in-memory or on-disk
trees, executions use a stand-in executor, and cache records are real sealed
ava-evidence records of a Python command.  The real-tool campaigns are in
docs/day15 (DAY_15_FAULT_INJECTION_RESULTS.md) and test_day15_planning_realtools.
"""
import copy
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ava_evidence import manifest as M
from ava_graph.planning import cache as CA
from ava_graph.planning import engine as E
from ava_graph.planning import impact as I
from ava_graph.planning import knowledge as K
from ava_graph.planning import revdiff as D
from ava_graph.planning import risk as RK
from ava_graph.planning import rtl as R
from ava_graph.planning import select as S

ROOT = Path(__file__).resolve().parents[1]
CAT = json.loads((ROOT / "phase15/catalog.json").read_text(encoding="utf-8"))


def _files():
    out = {}
    for p in glob.glob(str(ROOT / "phase15/**/*"), recursive=True):
        # Only fixture sources: CI byte-compiles Python before pytest, which
        # leaves __pycache__/*.pyc inside phase15/cocotb.
        if os.path.isfile(p) and "__pycache__" not in Path(p).parts:
            rel = Path(p).relative_to(ROOT).as_posix()
            out[rel] = Path(p).read_text(encoding="utf-8")
    return out


BASE = _files()


def _mutate(edits):
    t = dict(BASE)
    for f, (a, b) in edits.items():
        assert a in t[f], (f, a)
        t[f] = t[f].replace(a, b)
    return t


def _plan(edits, cons=None, history=None):
    t = _mutate(edits)
    d = D.diff(D.MemTree(BASE, "base"), D.MemTree(t, "target"), ["phase15/"])
    model = K.build(CAT, {p: x for p, x in t.items() if p.startswith("phase15/rtl/")}, history=history)
    imp = I.analyze(d, model)
    rk = RK.assess(imp, model)
    return d, model, imp, rk, S.select(model, imp, rk, cons or {})


# ── RTL reader ──────────────────────────────────────────────────────────────

def test_reader_finds_modules_ports_params_and_instances():
    idx = R.design_index({p: x for p, x in BASE.items() if p.startswith("phase15/rtl/")})
    assert set(idx["module_file"]) == {"mc_alu", "mc_ctrl", "mc_fifo", "mc_regfile", "mc_rst_sync", "mc_top"}
    assert idx["depends"]["mc_top"] == ["mc_alu", "mc_ctrl", "mc_fifo", "mc_regfile", "mc_rst_sync"]
    assert idx["external"] == {} and idx["unparsed"] == []
    fifo = idx["files"]["phase15/rtl/mc_fifo.sv"]["modules"]["mc_fifo"]
    assert [p["name"] for p in fifo["params"] if p["kind"] == "parameter"] == ["WIDTH", "DEPTH"]
    assert "memory" in fifo["constructs"] and "handshake" in fifo["constructs"]
    # a file that uses a header's macros depends on it without an `include
    assert idx["include_users"]["phase15/rtl/mc_defs.svh"] == ["phase15/rtl/mc_alu.sv", "phase15/rtl/mc_ctrl.sv"]


def test_reader_does_not_split_if_into_an_instance():
    s = R.parse_text("module m(input logic a); always_comb begin if (a) x = 1; end endmodule", "m.sv")
    assert s["modules"]["m"]["instances"] == []


def test_unbalanced_module_is_reported_unparsed():
    s = R.parse_text("module broken(input a);\n assign x = a;\n", "b.sv")
    assert not s["ok"] and s["problems"]


# ── revision diff ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("edits,module,cls,conf", [
    ({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, "mc_alu", "arithmetic_datapath", "high"),
    ({"phase15/rtl/mc_ctrl.sv": ("EXEC: state_d = WB;", "EXEC: state_d = IDLE;")}, "mc_ctrl", "state_machine", "high"),
    ({"phase15/rtl/mc_fifo.sv": ("parameter int DEPTH = 4", "parameter int DEPTH = 8")}, "mc_fifo",
     "parameter_modification", "high"),
    ({"phase15/rtl/mc_ctrl.sv": ("output logic        busy_o\n", "output logic        busy_o,\n    output logic idle_o\n")},
     "mc_ctrl", "interface_modification", "high"),
    ({"phase15/rtl/mc_rst_sync.sv": ("sync_q <= {sync_q[0], 1'b1};", "sync_q <= 2'b11;")}, "mc_rst_sync",
     "reset_behavior", "medium"),
    ({"phase15/rtl/mc_top.sv": (".DEPTH(4)", ".DEPTH(2)")}, "mc_top", "instance_parameter_override", "high"),
])
def test_change_classes_come_from_the_changed_lines(edits, module, cls, conf):
    d = D.diff(D.MemTree(BASE), D.MemTree(_mutate(edits)), ["phase15/"])
    mc = next(m for m in d["modules"] if m["module"] == module)
    assert cls in mc["classes"]
    assert mc["confidence"] == conf


def test_whitespace_and_comment_edits_are_cosmetic():
    d = D.diff(D.MemTree(BASE), D.MemTree(_mutate({"phase15/rtl/mc_regfile.sv": ("// Day 15", "//    Day 15 (c)")})),
               ["phase15/"])
    assert d["modules"][0]["status"] == "cosmetic" and d["summary"]["modules_changed"] == 0


def test_unmatched_lines_are_unclassified_with_low_confidence():
    old = {"x/rtl/m.sv": "module m(input logic a, output logic y);\n  foo_bar u0 (.a(a));\nendmodule\n"}
    new = {"x/rtl/m.sv": "module m(input logic a, output logic y);\n  foo_baz u0 (.a(a));\nendmodule\n"}
    mc = D.diff(D.MemTree(old), D.MemTree(new), ["x/"])["modules"][0]
    assert mc["classes"] == ["unclassified"] and mc["confidence"] == "low"


def test_non_rtl_files_are_categorised_by_path_rule():
    assert D.file_category("phase15/rtl/mc_alu.sv") == "rtl"
    assert D.file_category("phase15/sim/tb_mc_alu.sv") == "verification_only"
    assert D.file_category("phase15/minicore.core") == "build_configuration"
    assert D.file_category("phase15/README.md") == "documentation_only"


def test_git_tree_reads_two_real_revisions(tmp_path):
    repo = tmp_path / "r"
    (repo / "rtl").mkdir(parents=True)
    (repo / "rtl/a.sv").write_text("module a(input logic x, output logic y);\n assign y = x;\nendmodule\n",
                                   encoding="utf-8")
    g = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "a"], check=True)
    (repo / "rtl/a.sv").write_text("module a(input logic x, output logic y);\n assign y = ~x;\nendmodule\n",
                                   encoding="utf-8")
    subprocess.run(g + ["commit", "-qam", "b"], check=True)
    d = D.diff(D.GitTree(repo, "HEAD~1"), D.GitTree(repo, "HEAD"), ["rtl/"])
    assert d["base_commit"] != d["target_commit"]
    assert d["modules"][0]["module"] == "a" and d["modules"][0]["status"] == "modified"


# ── impact ──────────────────────────────────────────────────────────────────

def test_child_change_makes_the_parent_indirect_and_leaves_unrelated_modules_unaffected():
    _, _, imp, _, _ = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})
    assert imp["bands"]["mc_alu"] == "direct" and imp["bands"]["mc_top"] == "indirect"
    assert imp["modules"]["indirect"][0]["boundary"] == "logic_only"
    assert {u["module"] for u in imp["modules"]["unaffected"]} == {"mc_ctrl", "mc_fifo", "mc_regfile", "mc_rst_sync"}


def test_interface_change_makes_the_parent_a_boundary_change_and_siblings_potential():
    _, _, imp, _, _ = _plan({"phase15/rtl/mc_ctrl.sv": ("output logic        busy_o\n",
                                                        "output logic        busy_o,\n    output logic idle_o\n")})
    top = imp["modules"]["indirect"][0]
    assert top["module"] == "mc_top" and top["boundary"] == "ports_or_parameters" and top["confidence"] == "high"
    assert imp["bands"]["mc_fifo"] == "potential"


def test_header_change_reaches_every_file_that_uses_its_macros():
    _, _, imp, _, _ = _plan({"phase15/rtl/mc_defs.svh": ("`define MC_OP_SUB  4'd1", "`define MC_OP_SUB  4'd9")})
    assert {r["module"] for r in imp["modules"]["direct"]} == {"mc_alu", "mc_ctrl"}


def test_a_build_configuration_change_makes_impact_unknown_and_never_none():
    t = dict(BASE)
    t["phase15/minicore.core"] = "CAPI=2:\nname: x\n"
    d = D.diff(D.MemTree(BASE), D.MemTree(t), ["phase15/"])
    model = K.build(CAT, {p: x for p, x in t.items() if p.startswith("phase15/rtl/")})
    imp = I.analyze(d, model)
    assert imp["global_unknown"] and set(imp["bands"].values()) == {"unknown"}
    plan = S.select(model, imp, RK.assess(imp, model), {})
    assert sorted(plan["selected"]) == sorted(plan["full_regression"]["selected"])
    assert all("M7" in x["rules"] for x in plan["decisions"])


def test_an_unparsable_file_is_unknown_impact():
    t = dict(BASE)
    t["phase15/rtl/mc_alu.sv"] = t["phase15/rtl/mc_alu.sv"].replace("endmodule", "")
    d = D.diff(D.MemTree(BASE), D.MemTree(t), ["phase15/"])
    model = K.build(CAT, {p: x for p, x in t.items() if p.startswith("phase15/rtl/")})
    imp = I.analyze(d, model)
    assert "phase15/rtl/mc_alu.sv" in d["unparsed"] and any("parse" in u for u in imp["uncertainty"])


# ── knowledge ───────────────────────────────────────────────────────────────

def test_every_relation_names_its_basis_and_inferred_links_carry_their_rule():
    model = K.build(CAT, {p: x for p, x in BASE.items() if p.startswith("phase15/rtl/")})
    assert model["bases"]["declared"] > 0 and model["bases"]["inferred"] > 0
    for r in model["relations"]:
        if r["basis"] == "inferred":
            assert r.get("rule") and r.get("limitation")
    # nothing is read from names: an undeclared test of the top reaches children only by the inferred rule I1
    links = K.test_modules(model, "t_top_smoke")
    assert links["mc_top"] == "declared" and links["mc_alu"] == "inferred"


def test_catalog_validation_lists_every_problem():
    bad = copy.deepcopy(CAT)
    bad["tests"][0]["verifies"].append({"objective": "nope"})
    bad["objectives"][0]["category"] = "vibes"
    errs = K.validate_catalog(bad)
    assert any("unknown objective" in e for e in errs) and any("category" in e for e in errs)


def test_history_failure_is_an_association_not_proof():
    hist = [{"schema": K.HISTORY_SCHEMA, "test": "t_ctrl_sim", "revision": "r1", "outcome": "fail",
             "changed_modules": ["mc_fifo"], "execution": "X-1"}]
    model = K.build(CAT, {p: x for p, x in BASE.items() if p.startswith("phase15/rtl/")}, history=hist)
    r = next(r for r in model["relations"] if r["basis"] == "historical_failure")
    assert r["dst"] == "mc_fifo" and "not proof" in r["limitation"]


# ── risk ────────────────────────────────────────────────────────────────────

def test_missing_history_and_missing_tests_add_risk_never_remove_it():
    _, model, imp, rk, _ = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})
    alu = next(r for r in rk["modules"] if r["module"] == "mc_alu")
    assert "M3" in alu["by_kind"]["missing"]
    cat = copy.deepcopy(CAT)
    for t in cat["tests"]:
        t["exercises"] = [e for e in t["exercises"] if e["module"] != "mc_alu"]
        t["dut_top"] = None if t["dut_top"] == "mc_top" else t["dut_top"]
    m2 = K.build(cat, {p: x for p, x in BASE.items() if p.startswith("phase15/rtl/")})
    imp2 = I.analyze(D.diff(D.MemTree(BASE), D.MemTree(_mutate({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})),
                            ["phase15/"]), m2)
    alu2 = next(r for r in RK.assess(imp2, m2)["modules"] if r["module"] == "mc_alu")
    assert "M1" in alu2["by_kind"]["missing"] and alu2["score"] > alu["score"]


def test_risk_is_deterministic_and_labelled_as_not_calibrated():
    a = _plan({"phase15/rtl/mc_ctrl.sv": ("EXEC: state_d = WB;", "EXEC: state_d = IDLE;")})[3]
    b = _plan({"phase15/rtl/mc_ctrl.sv": ("EXEC: state_d = WB;", "EXEC: state_d = IDLE;")})[3]
    assert a == b
    assert "not calibrated" in a["calibration"]["status"]
    ctrl = next(r for r in a["modules"] if r["module"] == "mc_ctrl")
    assert ctrl["level"] == "high" and {f["id"] for f in ctrl["factors"]} >= {"C1", "O1"}


def test_recorded_failures_raise_risk():
    hist = [{"schema": K.HISTORY_SCHEMA, "test": "t_alu_sim", "revision": f"r{i}", "outcome": "fail",
             "changed_modules": ["mc_alu"], "duration_s": 1.0} for i in range(2)]
    rk0 = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})[3]
    rk1 = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, history=hist)[3]
    s0 = next(r["score"] for r in rk0["modules"] if r["module"] == "mc_alu")
    s1 = next(r["score"] for r in rk1["modules"] if r["module"] == "mc_alu")
    assert s1 > s0


# ── selection ───────────────────────────────────────────────────────────────

def test_selection_explains_every_test_and_keeps_a_full_regression_baseline():
    _, model, imp, rk, plan = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})
    assert {d["test"] for d in plan["decisions"]} == set(model["tests"])
    for d in plan["decisions"]:
        assert d["rules"] and all(r in S.RULES for r in d["rules"])
    assert len(plan["full_regression"]["selected"]) == len(model["tests"])
    assert set(plan["mandatory"]) <= set(plan["selected"])
    assert {"t_alu_sim", "t_alu_formal", "t_alu_cocotb", "t_top_smoke"} <= set(plan["selected"])
    assert "t_fifo_sim" not in plan["selected"]
    assert plan["estimate"]["kind"] == "estimate" and plan["estimate"]["actual_s"] is None


def test_budget_never_drops_a_mandatory_test_it_blocks_the_plan():
    plan = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, {"budget_s": 5})[4]
    assert plan["status"] == "BLOCKED"
    assert set(plan["mandatory"]) <= set(plan["selected"])
    assert plan["budget"]["if_cut_to_budget"]["would_leave_unrun"]


def test_budget_drops_optional_tests_first():
    full = _plan({"phase15/rtl/mc_fifo.sv": ("assign out_valid_o = (count != '0);",
                                             "assign out_valid_o = (count > 3'd1);")})[4]
    assert full["optional"]
    mand_cost = sum(S.costs(K.build(CAT, {p: x for p, x in BASE.items()
                                          if p.startswith("phase15/rtl/")}))[t]["seconds"] for t in full["mandatory"])
    tight = _plan({"phase15/rtl/mc_fifo.sv": ("assign out_valid_o = (count != '0);",
                                              "assign out_valid_o = (count > 3'd1);")}, {"budget_s": mand_cost})[4]
    assert tight["status"] == "READY" and set(tight["selected"]) == set(tight["mandatory"])
    assert all("X3" in d["rules"] for d in tight["decisions"] if d["test"] in full["optional"])


def test_a_mandatory_test_whose_tool_is_missing_blocks_the_plan():
    plan = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")},
                 {"tools": {"verilator": "5", "iverilog": "12", "cocotb-config": "1.9", "yosys": None,
                            "yosys-smtbmc": None, "z3": None}})[4]
    assert plan["status"] == "BLOCKED" and "t_alu_formal" in plan["tools_unavailable"]
    assert "t_alu_formal" not in plan["selected"]


def test_tests_sharing_a_testbench_count_once_for_a_critical_objective():
    plan = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})[4]
    assert ("t_top_random_iv" in plan["selected"]) != ("t_top_random_vl" in plan["selected"])
    d = next(x for x in plan["decisions"] if x["test"] == "t_top_random_vl")
    assert d["decision"] == "excluded" and "X2" in d["rules"]


def test_a_testbench_change_reruns_the_tests_that_read_it():
    plan = _plan({"phase15/sim/tb_mc_fifo.sv": ("NVEC 8000", "NVEC 9000")})[4]
    d = next(x for x in plan["decisions"] if x["test"] == "t_fifo_sim")
    assert "M9" in d["rules"] and d["mandatory"]


def test_documentation_only_change_runs_only_the_policy_tests():
    plan = _plan({"phase15/rtl/mc_regfile.sv": ("// Day 15", "//  Day 15 ")})[4]
    assert plan["selected"] == ["t_top_smoke"]


# ── cache identity and evidence reuse ───────────────────────────────────────

def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e", *a], check=True,
                   capture_output=True)


@pytest.fixture()
def crepo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "rtl").mkdir(parents=True)
    (repo / "sim").mkdir()
    (repo / "rtl/a.sv").write_text("module a; endmodule\n", encoding="utf-8")
    (repo / "sim/tb.sv").write_text("module tb; endmodule\n", encoding="utf-8")
    drv = repo / "ava_graph/vcampaign/drivers"
    drv.mkdir(parents=True)
    (drv / "sim_drive.py").write_bytes((ROOT / "ava_graph/vcampaign/drivers/sim_drive.py").read_bytes())
    # Records hash the bytes a run read; git must store those same bytes whatever
    # core.autocrlf says (Windows runners convert line endings otherwise).
    (repo / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    return repo


TEST = {"id": "t_a", "stages": [
    {"id": "a-build", "kind": "verilator_build", "args": {"top": "tb", "sources": ["rtl/a.sv", "sim/tb.sv"],
                                                          "defines": {"N": 1}}},
    {"id": "a-run", "kind": "verilator_run", "requires": ["a-build"], "seed": 1, "check": "a.ok"}]}
TOOLS = {"verilator": "Verilator 5.020"}


def _probe(tools=TOOLS):
    return lambda n: {"name": n, "version": tools.get(n)}


def _records(repo, work, outcome="pass"):
    recs, dirs = [], {}
    for st in TEST["stages"]:
        eid = f"CP-000000000000-{st['id']}-r1-a0"
        wd = work / eid
        wd.mkdir(parents=True)
        (wd / "in.json").write_text(json.dumps(st.get("args") or {}), encoding="utf-8")
        code = "open('out.txt','w').write('x')" + ("" if outcome == "pass" else ";raise SystemExit(1)")
        rec = M.new_record(activity="simulation", test_id=st["id"], execution_id=eid, seed=1)
        srcs = (["rtl/a.sv", "sim/tb.sv"] if st["kind"].endswith("build")
                else ["ava_graph/vcampaign/drivers/sim_drive.py"])
        rec = M.run_and_record(rec, [sys.executable, "-c", code], wd, inputs=["in.json"], outputs=["out.txt"], repo=repo,
                               repo_sources=srcs,
                               tools=[{"name": "verilator", "version": TOOLS["verilator"]}])
        recs.append(rec)
        dirs[eid] = wd
    return recs, dirs


def test_identity_changes_with_every_correctness_input(crepo):
    base = CA.identity(TEST, crepo, {"params": {}}, _probe())["key"]
    assert base == CA.identity(TEST, crepo, {"params": {}}, _probe())["key"]
    variants = []
    (crepo / "rtl/a.sv").write_text("module a; wire x; endmodule\n", encoding="utf-8")
    variants.append(CA.identity(TEST, crepo, {"params": {}}, _probe())["key"])
    (crepo / "rtl/a.sv").write_text("module a; endmodule\n", encoding="utf-8")
    (crepo / "sim/tb.sv").write_text("module tb; initial; endmodule\n", encoding="utf-8")
    variants.append(CA.identity(TEST, crepo, {"params": {}}, _probe())["key"])
    (crepo / "sim/tb.sv").write_text("module tb; endmodule\n", encoding="utf-8")
    assert CA.identity(TEST, crepo, {"params": {}}, _probe())["key"] == base
    variants.append(CA.identity(TEST, crepo, {"params": {}}, _probe({"verilator": "Verilator 5.030"}))["key"])
    t2 = copy.deepcopy(TEST)
    t2["stages"][1]["seed"] = 2
    variants.append(CA.identity(t2, crepo, {"params": {}}, _probe())["key"])
    t3 = copy.deepcopy(TEST)
    t3["stages"][0]["args"]["defines"]["N"] = 2
    variants.append(CA.identity(t3, crepo, {"params": {}}, _probe())["key"])
    variants.append(CA.identity(TEST, crepo, {"params": {"X": 1}}, _probe())["key"])
    assert base not in variants and len(set(variants)) == len(variants)


def test_exact_inputs_are_reused_after_voe_revalidation(crepo, tmp_path):
    ident = CA.identity(TEST, crepo, {"params": {}}, _probe())
    recs, dirs = _records(crepo, tmp_path / "work")
    c = CA.Cache(tmp_path / "cache")
    assert c.put(ident, "t_a", recs, dirs, "CP-000000000000")
    hit = c.lookup(CA.identity(TEST, crepo, {"params": {}}, _probe()), crepo)
    assert hit["decision"] == "REUSE" and hit["outcome"] == "pass"
    assert all(r["integrity"] == "INTACT" for r in hit["results"].values())
    assert "recomputed" in hit["scope"]


def _stored(crepo, tmp_path):
    ident = CA.identity(TEST, crepo, {"params": {}}, _probe())
    recs, dirs = _records(crepo, tmp_path / "work")
    c = CA.Cache(tmp_path / "cache")
    d = c.put(ident, "t_a", recs, dirs)
    return c, d, ident


def test_changed_rtl_misses(crepo, tmp_path):
    c, _, _ = _stored(crepo, tmp_path)
    (crepo / "rtl/a.sv").write_text("module a; wire y; endmodule\n", encoding="utf-8")
    assert c.lookup(CA.identity(TEST, crepo, {"params": {}}, _probe()), crepo)["decision"] == "MISS"


def test_a_modified_cached_artifact_is_rejected(crepo, tmp_path):
    c, d, ident = _stored(crepo, tmp_path)
    out = next(d.glob("runs/*a-run*/out.txt"))
    out.write_text("tampered", encoding="utf-8")
    hit = c.lookup(ident, crepo)
    assert hit["decision"] == "REJECT" and hit["reasons"][0].startswith("artifact_changed")


def test_a_missing_cached_artifact_is_rejected(crepo, tmp_path):
    c, d, ident = _stored(crepo, tmp_path)
    next(d.glob("runs/*a-build*/out.txt")).unlink()
    assert c.lookup(ident, crepo)["decision"] == "REJECT"


def test_a_corrupt_entry_is_rejected(crepo, tmp_path):
    c, d, ident = _stored(crepo, tmp_path)
    e = json.loads((d / "entry.json").read_text(encoding="utf-8"))
    e["stages"]["a-run"]["outcome"] = "pass-ish"
    (d / "entry.json").write_text(json.dumps(e), encoding="utf-8")
    hit = c.lookup(ident, crepo)
    assert hit["decision"] == "REJECT" and hit["reasons"][0].startswith("corrupt_entry")


def test_a_tampered_record_is_rejected(crepo, tmp_path):
    c, d, ident = _stored(crepo, tmp_path)
    p = next(d.glob("records/*a-run*.json"))
    rec = json.loads(p.read_bytes())
    rec["execution"]["outcome"] = "fail"
    p.write_bytes(M.dumps(rec))
    assert c.lookup(ident, crepo)["decision"] == "REJECT"


def test_a_run_without_a_verdict_is_never_cached(crepo, tmp_path):
    ident = CA.identity(TEST, crepo, {"params": {}}, _probe())
    recs, dirs = _records(crepo, tmp_path / "work")
    recs[1] = dict(recs[1], execution=dict(recs[1]["execution"], outcome="error", exit_status=None))
    assert CA.Cache(tmp_path / "cache").put(ident, "t_a", recs, dirs) is None
    assert CA.Cache(tmp_path / "cache").put(ident, "t_a", recs[:1], dirs) is None


def test_a_missing_tool_version_makes_the_identity_incomplete_and_unstorable(crepo, tmp_path):
    ident = CA.identity(TEST, crepo, {"params": {}}, _probe({"verilator": None}))
    assert not ident["complete"]
    recs, dirs = _records(crepo, tmp_path / "work")
    assert CA.Cache(tmp_path / "cache").put(ident, "t_a", recs, dirs) is None


def test_a_failing_result_is_reused_as_a_failure(crepo, tmp_path):
    ident = CA.identity(TEST, crepo, {"params": {}}, _probe())
    recs, dirs = _records(crepo, tmp_path / "work", outcome="fail")
    c = CA.Cache(tmp_path / "cache")
    assert c.put(ident, "t_a", recs, dirs)
    hit = c.lookup(ident, crepo)
    assert hit["decision"] == "REUSE" and hit["outcome"] == "fail"


# ── adaptive execution (stand-in executor; outcomes are fixtures) ───────────

def _fake_executor(outcomes, calls):
    """outcomes: test -> pass|fail|error.  Returns a Day 14-shaped analysis."""
    owner = K.stage_owner(CAT)

    def run(spec, nonce):
        calls.append(sorted({owner[s["id"]] for s in spec["stages"]}))
        res = []
        for s in spec["stages"]:
            o = outcomes.get(owner[s["id"]], "pass")
            cls = {"pass": "PASS", "fail": "FAIL", "error": "ERROR"}[o]
            if s["kind"].endswith("build") and o != "error":
                cls = "PASS"
            res.append({"stage": s["id"], "classification": cls, "execution_id": f"{nonce}-{s['id']}",
                        "duration_s": 0.5})
        return {"campaign_id": "CP-" + nonce[-12:].rjust(12, "0"), "analysis": {"results": res, "voe": {},
                                                                                "conflicts": []}}
    return run


def _run(tmp_path, edits, outcomes, approve=True, **kw):
    _, model, imp, rk, plan = _plan(edits, kw.pop("cons", None))
    d = E.create(tmp_path / "plans", plan, imp, rk)
    if approve:
        E.approve(d, "Pavan", allow_expansion=kw.pop("allow_expansion", True),
                  expansion_budget_s=kw.pop("expansion_budget_s", None))
    calls = []
    rep = E.execute(d, model, CAT, ROOT, _fake_executor(outcomes, calls), **kw)
    return d, plan, rep, calls


def test_clean_run_meets_objectives_with_mandatory_tests_first(tmp_path):
    d, plan, rep, calls = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, {})
    assert rep["assessment"]["stop"] == "OBJECTIVES_MET" and rep["assessment"]["success"]
    assert len(calls) == 1 and set(calls[0]) == set(plan["selected"])
    assert E.state(d)["state"] == "FINISHED"
    assert "NOT_CLAIMED" in rep["assessment"]["design_correctness"]


def test_a_failure_expands_the_campaign_and_is_never_success(tmp_path):
    d, plan, rep, calls = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")},
                               {"t_alu_sim": "fail"})
    assert rep["assessment"]["stop"] == "MANDATORY_OBJECTIVE_FAILED" and not rep["assessment"]["success"]
    assert rep["added_by_expansion"] and "t_top_random_vl" in rep["added_by_expansion"]
    dec = rep["rounds"][0]["decisions"][0]
    assert dec["rule"] == "E1" and dec["applied"]
    assert len(calls) == 2 and set(calls[1]) == set(rep["added_by_expansion"])


def test_expansion_can_only_add(tmp_path):
    d, plan, rep, _ = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, {"t_alu_sim": "fail"})
    assert set(plan["selected"]) <= set(rep["settled"])


def test_no_verdict_is_retried_once_and_never_counted_as_pass(tmp_path):
    d, plan, rep, calls = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")},
                               {"t_alu_cocotb": "error"})
    assert rep["assessment"]["stop"] == "INCOMPLETE" and "t_alu_cocotb" in rep["assessment"]["no_verdict"]
    assert [c for c in calls if c == ["t_alu_cocotb"]], calls


def test_interrupted_campaign_resumes_without_rerunning_settled_tests(tmp_path):
    d, plan, rep, calls = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")},
                               {"t_alu_sim": "fail"}, interrupt_after_round=1)
    assert rep["state"] == "INTERRUPTED" and E.state(d)["state"] == "INTERRUPTED"
    before = copy.deepcopy(E.state(d)["settled"])
    calls2 = []
    _, model, imp, rk, _ = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})
    rep2 = E.execute(d, model, CAT, ROOT, _fake_executor({"t_alu_sim": "fail"}, calls2))
    assert all(t not in before for c in calls2 for t in c)
    assert all(rep2["settled"][t] == before[t] for t in before)
    log = (d / "audit.jsonl").read_text(encoding="utf-8")
    assert '"interrupted"' in log and '"finished"' in log


def test_unapproved_or_blocked_plans_do_not_run(tmp_path):
    _, model, imp, rk, plan = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")})
    d = E.create(tmp_path / "p", plan, imp, rk)
    with pytest.raises(E.RunError):
        E.execute(d, model, CAT, ROOT, _fake_executor({}, []))
    with pytest.raises(E.RunError):
        E.approve(d, "ava-bot")
    _, model, imp, rk, blocked = _plan({"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, {"budget_s": 1})
    d2 = E.create(tmp_path / "q", blocked, imp, rk)
    with pytest.raises(E.RunError):
        E.approve(d2, "Pavan")


def test_expansion_budget_stops_expansion_not_mandatory_work(tmp_path):
    d, plan, rep, calls = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")},
                               {"t_alu_sim": "fail"}, expansion_budget_s=0)
    assert len(calls) == 1 and set(calls[0]) == set(plan["selected"])
    assert rep["rounds"][0]["decisions"][0]["applied"] is False


def test_the_audit_log_chain_verifies(tmp_path):
    from ava_graph.intel import patch as LOG
    d, *_ = _run(tmp_path, {"phase15/rtl/mc_alu.sv": ("a_i - b_i", "b_i - a_i")}, {})
    assert LOG.verify_log(d / "audit.jsonl")["ok"]


# ── service, graph, explanation and API (a real git repository of the fixture) ──

@pytest.fixture()
def frepo(tmp_path):
    repo = tmp_path / "fx"
    for rel, text in BASE.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    p = repo / "phase15/rtl/mc_ctrl.sv"
    p.write_text(p.read_text(encoding="utf-8").replace("EXEC: state_d = WB;", "EXEC: state_d = IDLE;"),
                 encoding="utf-8")
    _git(repo, "commit", "-qam", "ctrl change")
    return repo


def _sha(repo, rev):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", rev], capture_output=True, text=True,
                          check=True).stdout.strip()


def test_plan_change_reads_two_commits_and_the_catalog_at_the_target(frepo):
    from ava_graph.planning import service as SV
    b = SV.plan_change(frepo, "HEAD~1", "HEAD", "phase15/catalog.json")
    assert b["target_commit"] == _sha(frepo, "HEAD")
    assert [m["module"] for m in b["impact"]["modules"]["direct"]] == ["mc_ctrl"]
    assert {"t_ctrl_sim", "t_ctrl_formal", "t_top_smoke"} <= set(b["plan"]["selected"])
    panel = SV.forge_panel(b["plan"], b["impact"])
    rows = {r[0]: r for r in panel["rows"]}
    assert rows["Actual runtime (s, measured)"][1:] == ["not run", "not run"]
    assert rows["Tests selected"][1] == 12


def test_a_changed_test_definition_is_rerun(frepo):
    from ava_graph.planning import service as SV
    cat = json.loads((frepo / "phase15/catalog.json").read_text(encoding="utf-8"))
    next(t for t in cat["tests"] if t["id"] == "t_rst_sim")["stages"][1]["seed"] = 9
    (frepo / "phase15/catalog.json").write_text(json.dumps(cat, indent=1), encoding="utf-8")
    _git(frepo, "commit", "-qam", "seed")
    b = SV.plan_change(frepo, "HEAD~1", "HEAD", "phase15/catalog.json")
    d = next(x for x in b["plan"]["decisions"] if x["test"] == "t_rst_sim")
    assert "M9" in d["rules"] and d["decision"] != "excluded"


def test_graph_holds_the_plan_decisions_with_their_basis(frepo):
    from ava_graph.planning import graph as G, service as SV
    from ava_graph.store import GraphStore
    b = SV.plan_change(frepo, "HEAD~1", "HEAD", "phase15/catalog.json")
    g = GraphStore()
    G.export_model(g, b["model"], "https://example.invalid/r", "phase15/catalog.json")
    G.export_plan(g, b["plan"], b["impact"], "https://example.invalid/r", target_commit=b["target_commit"])
    tr = G.plan_trace(g, b["plan"]["plan_id"])
    assert {r["test"] for r in tr["tests"]} == set(b["model"]["tests"])
    smoke = next(r for r in tr["tests"] if r["test"] == "t_top_smoke")
    assert smoke["edge"] == "PLAN_SELECTS_TEST" and "M1" in smoke["rules"]
    alu = next(m for m in smoke["modules"] if m["module"] == "mc_alu")
    assert alu["strength"] == "inferred"
    c = g.find("Commit", sha=b["target_commit"])
    assert [g.node(m)["props"]["name"] for m in g.out(c, "COMMIT_MODIFIES_MODULE")] == ["mc_ctrl"]


def test_explanation_copies_the_plan_and_labels_estimates(frepo):
    from ava_graph.planning import service as SV
    b = SV.plan_change(frepo, "HEAD~1", "HEAD", "phase15/catalog.json")
    from ava_graph.planning import explain as X
    md = X.report(b["plan"], b["impact"], b["risk"])
    assert "estimates, not measurements" in md and "not probabilities" in md
    for d in b["plan"]["decisions"]:
        assert d["test"] in md


def test_api_plans_approves_and_reports_but_never_runs(frepo, tmp_path):
    from ava_graph import api
    from ava_graph.store import GraphStore
    svc = api.GraphService(GraphStore(), {api.hash_token("r"): "reader", api.hash_token("a"): {"role": "admin", "name": "Pavan"}},
                           repo=frepo, campaign_root=tmp_path / "camps")
    (tmp_path / "camps").mkdir()
    base, tgt = _sha(frepo, "HEAD~1"), _sha(frepo, "HEAD")
    assert not svc.handle("r", {"op": "vplan_create", "args": {"base": base, "target": tgt}})["ok"]
    res = svc.handle("a", {"op": "vplan_create", "args": {"base": base, "target": tgt, "budget_s": 500}})
    assert res["ok"], res
    pid = res["result"]["plan_id"]
    assert res["result"]["state"] == "PLANNED" and res["result"]["executed"] is False
    st = svc.handle("r", {"op": "vplan_status", "args": {"plan_id": pid}})["result"]
    assert st["state"] == "PLANNED" and st["audit_chain"]["ok"]
    bad = svc.handle("a", {"op": "vplan_decision", "args": {"plan_id": pid, "action": "approve", "engineer": "ava"}})
    assert not bad["ok"]
    ok = svc.handle("a", {"op": "vplan_decision", "args": {"plan_id": pid, "action": "approve", "engineer": "Pavan",
                                                           "expansion_budget_s": 60}})
    assert ok["ok"] and ok["result"]["state"] == "APPROVED" and ok["result"]["executed"] is False
    ex = svc.handle("r", {"op": "vplan_explain", "args": {"plan_id": pid}})["result"]
    assert ex["markdown"].startswith(f"# Verification plan {pid}")
    assert "vplan_run" not in api.OPS


def test_a_module_that_builds_instances_with_a_macro_makes_impact_unknown():
    edits = {"phase15/rtl/mc_top.sv": ("  mc_rst_sync u_rst (.clk_i(clk_i), .rst_async_ni(rst_ni), .rst_sync_no(rst_n));",
                                       "  `MC_RST_INST(u_rst)"),
             "phase15/rtl/mc_defs.svh": ("`endif",
                                         "`define MC_RST_INST(n) mc_rst_sync n (.clk_i(clk_i), .rst_async_ni(rst_ni), "
                                         ".rst_sync_no(rst_n));\n`endif")}
    t = _mutate(edits)
    base = D.MemTree(t)
    t2 = dict(t)
    t2["phase15/rtl/mc_rst_sync.sv"] = t2["phase15/rtl/mc_rst_sync.sv"].replace("sync_q[1];", "sync_q[0];")
    d = D.diff(base, D.MemTree(t2), ["phase15/"])
    model = K.build(CAT, {p: x for p, x in t2.items() if p.startswith("phase15/rtl/")})
    imp = I.analyze(d, model)
    assert imp["bands"]["mc_top"] == "unknown"
    plan = S.select(model, imp, RK.assess(imp, model), {})
    assert sorted(plan["selected"]) == sorted(plan["full_regression"]["selected"])


# ── Day 14 records reach the Day 8 selector (repo-based source artifacts) ──

def test_repo_based_source_artifacts_link_to_their_git_files(crepo, tmp_path):
    """Day 14 records cite repository files with base 'repo' (no _src/ copy).  Day 8's R1 rule only
    sees a test once its source evidence is linked to the SourceFile, checked against the git blob."""
    from ava_graph.ingest import git as GI, records as IR
    from ava_graph.intel import recommend as RC
    from ava_graph.store import GraphStore
    recs, dirs = _records(crepo, tmp_path / "work")
    g = GraphStore()
    for r in recs:
        IR.ingest_record(g, r, {"run": dirs[r["execution_id"]], "repo": crepo})
    out = GI.link_sources(g, crepo, "https://example.invalid/r")
    assert out["linked"] >= 2 and out["not_matching_git"] == 0
    recs_ = RC.recommend_tests(g, files=["rtl/a.sv"])
    assert "a-build" in {x["test"] for x in recs_["recommendations"]}
