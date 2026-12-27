"""Controlled readiness scenarios with expected outcomes fixed before any run (Day 18, Phase 11).

Each scenario starts from the same synthetic evidence index for the phase18 catalog (one
fresh, VOE-SUPPORTED PASS per stage, file hashes read from the checkout) and changes one
thing.  The synthetic index has the shape ``evidence.load`` produces; it is a fixture,
not a record of any tool run, and the reports say so.

    for s in SCENARIOS: got = run_scenario(s, repo, tmp)   # -> {"ok", "expected", "got"}

The expectations in ``SCENARIOS`` were fixed under policy 1.0.0 and still hold when it is named.  Policy 1.1.0
(the default since #281) caps readiness at INCOMPLETE while a requirement is unmapped; REQ-TOP-02 is unmapped
and unwaived in every scenario, so ``EXPECT_UNDER`` lowers the three states that were above INCOMPLETE.
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ava_evidence import manifest as M

from ..vcampaign import stages as ST
from . import assess as AS
from . import waivers as WV
from .policy import DEFAULT_POLICY

CAT, REQ, POL = "phase18/catalog.json", "phase18/requirements.json", DEFAULT_POLICY
STRENGTH = {"verilator_build": "build", "icarus_build": "build", "cocotb_build": "build", "verilator_run": "sampled",
            "icarus_run": "sampled", "cocotb_test": "sampled"}
AS_OF = "2026-12-24"


def load_inputs(repo: Path, policy: str = POL) -> Dict[str, Any]:
    ld = lambda p: json.loads((Path(repo) / p).read_text(encoding="utf-8"))  # noqa: E731
    return {"catalog": ld(CAT), "requirements": ld(REQ), "policy": ld(policy)}


def synthetic_index(repo: Path, catalog: Dict[str, Any], work: Optional[Path] = None) -> Dict[str, Any]:
    idx: Dict[str, Any] = {"schema": "ava-readiness-evidence/1.0", "campaigns": {"CP-synthetic": {"design": "minicore"}},
                           "executions": {}, "results": [], "problems": [], "conflicts": []}
    for t in catalog["tests"]:
        for s in t["stages"]:
            eid = f"X-{s['id']}"
            srcs = ST.command_for(s)["repo_sources"]
            idx["executions"][eid] = {
                "execution_id": eid, "campaign_id": "CP-synthetic", "stage": s["id"], "record_digest": "d" * 64,
                "config_sha256": None, "config": json.loads(json.dumps(ST.stage_config(s))), "seed": s.get("seed"),
                "revision": {"commit": "synthetic", "dirty": False},
                "sources": {p: (M.sha256_file(Path(repo) / p) if (Path(repo) / p).is_file() else None) for p in srcs},
                "tools": {"verilator": "5.020"}, "outputs": {}, "work": str(work / eid) if work else None,
                "ended_at": "2026-12-24T00:00:00Z", "upstream": [f"X-{r}" for r in s.get("requires") or []],
                "voe": {"overall": "SUPPORTED", "rule": "fixture", "integrity": "INTACT", "completeness": "COMPLETE",
                        "reproducibility": "READY", "accepted": True}}
            a = s.get("args") or {}
            if s["kind"] == "formal":
                strength = "exhaustive" if a.get("mode") == "prove" else "bounded"
                ts = {"status": "PROVEN" if strength == "exhaustive" else "PASS", "mode": a.get("mode"),
                      "depth": a.get("depth"), "failed_assertions": []}
            else:
                strength, ts = STRENGTH[s["kind"]], {}
            idx["results"].append({"result_id": f"{eid}#x", "execution_id": eid, "stage": s["id"], "kind": s["kind"],
                                   "classification": "PASS", "strength": strength, "objectives": s.get("objectives") or [],
                                   "tool_specific": ts, "reason": "fixture"})
    return idx


def _set(idx, stage, **kw):
    for r in idx["results"]:
        if r["stage"] == stage:
            r.update(kw)


def _drop(idx, stage):
    idx["results"] = [r for r in idx["results"] if r["stage"] != stage]
    idx["executions"].pop(f"X-{stage}", None)


def _voe(idx, stage, overall):
    idx["executions"][f"X-{stage}"]["voe"]["overall"] = overall


def _cov(idx, stage, work: Path, points: List[str], mod: str = "mc_fifo", file: str = "phase15/rtl/mc_fifo.sv",
         sources: Optional[Dict[str, str]] = None):
    """Write a small coverage.dat for one run stage; ``points``: 'h' hit or 'm' missed per point."""
    eid = f"X-{stage}"
    d = work / eid
    d.mkdir(parents=True, exist_ok=True)
    lines = ["# SystemC::Coverage-3"]
    for i, p in enumerate(points):
        lab = "if" if i % 3 == 0 else "block"
        lines.append(f"C '\x01f\x02{file}\x01l\x02{10 + i}\x01n\x020\x01page\x02v_line/{mod}\x01o\x02{lab}"
                     f"\x01h\x02TOP.tb.dut' {1 if p == 'h' else 0}")
    data = ("\n".join(lines) + "\n").encode()
    (d / "coverage.dat").write_bytes(data)
    ex = idx["executions"][eid]
    ex["outputs"]["coverage.dat"] = M.sha256_bytes(data)
    ex["work"] = str(d)
    ex["config"]["args"]["coverage"] = True
    if sources:
        ex["sources"].update(sources)
    return eid


def _cov_policy(pol, mod="mc_fifo", line=50.0):
    for g in pol["gates"]:
        if g["kind"] == "code_coverage":
            g["params"] = {"minimum": {mod: {"line": line}}}
    return pol


def _only_gates(pol, kinds):
    pol["gates"] = [g for g in pol["gates"] if g["kind"] in kinds]
    return pol


def _waiver_states(entries: List[Dict[str, Any]], as_of: str, version: str) -> Dict[str, Any]:
    folded = {e["waiver_id"]: e for e in entries}
    return WV.states(folded, {"ok": True}, as_of, version)


def _wv(scope, **kw):
    base = {"waiver_id": "WV-fixture0001", "scope": scope, "justification": "j", "risk": "r", "evidence": ["e"],
            "requested_by": "Asha", "policy_version": "1.0.0", "review_by": "2027-01-31", "status": "APPROVED",
            "approved_by": "Ravi", "approved_at": "2026-12-20T10:00:00Z", "history": ["h"]}
    base.update(kw)
    return base


# ── the scenarios: name, what changes, expected outcome (fixed before running) ──────────────────────────
# ``expect``: readiness state, and optional gate outcomes / requirement states / gap classes that must appear.
# Most scenarios run with coverage and mutation gates switched off (``base_gates``) so each isolates one cause;
# scenario 1 uses that same base and must be READY.

BASE_GATES = ["traceability", "requirement_verification", "mandatory_tests", "regression", "evidence_completeness",
              "evidence_integrity", "evidence_freshness", "assertions", "formal", "critical_defects", "gap_closure"]


def S(n, name, setup, expect):
    return {"id": f"S{n:02d}", "name": name, "setup": setup, "expect": expect}


def _s01(ctx):
    return ctx


def _s02(ctx):
    r = next(r for r in ctx["requirements"]["requirements"] if r["id"] == "REQ-RF-01")
    r["objectives"] = []
    return ctx


def _s03(ctx):
    _drop(ctx["idx"], "rst-sim-run")
    return ctx


def _s04(ctx):
    _set(ctx["idx"], "top-smoke-run", classification="FAIL", strength="sampled")
    return ctx


def _s05(ctx):
    _voe(ctx["idx"], "rf-sim-run", "INCOMPLETE")
    return ctx


def _s06(ctx):
    _cov_policy(ctx["policy"])
    ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES + ["code_coverage"]]
    return ctx


def _s07(ctx):
    _cov(ctx["idx"], "fifo-sim-run", ctx["work"], "hhhhhhhhhh", sources={"phase15/rtl/mc_fifo.sv": "0" * 64})
    _cov_policy(ctx["policy"])
    ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES + ["code_coverage"]]
    return ctx


def _s08(ctx):
    """The tool wrote a report whose last point is cut off: the hash matches (it was sealed that way), the
    content cannot be counted, so the denominator is not known."""
    eid = _cov(ctx["idx"], "fifo-sim-run", ctx["work"], "hhhhhhhhhh")
    p = Path(ctx["idx"]["executions"][eid]["work"]) / "coverage.dat"
    data = p.read_bytes().rstrip(b"\n")[:-12] + b"\n"
    p.write_bytes(data)
    ctx["idx"]["executions"][eid]["outputs"]["coverage.dat"] = M.sha256_bytes(data)
    _cov_policy(ctx["policy"])
    ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES + ["code_coverage"]]
    return ctx


def _s25(ctx):
    """A sealed coverage.dat edited after the run (tampering), not a tool fault."""
    eid = _cov(ctx["idx"], "fifo-sim-run", ctx["work"], "mmmmmmmmmm")
    p = Path(ctx["idx"]["executions"][eid]["work"]) / "coverage.dat"
    p.write_bytes(p.read_bytes().replace(b"' 0", b"' 1"))
    _cov_policy(ctx["policy"])
    ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES + ["code_coverage"]]
    return ctx


def _s09(ctx):
    _set(ctx["idx"], "top-rand-iv-run", classification="FAIL")
    return ctx


def _s10(ctx):
    _set(ctx["idx"], "alu-fv-prove", strength="bounded", tool_specific={"status": "PASS", "mode": "bmc", "depth": 2,
                                                                        "failed_assertions": []})
    return ctx


def _s11(ctx):
    _set(ctx["idx"], "fifo-fv-prove", classification="UNPROVEN", strength="bounded",
         tool_specific={"status": "UNPROVEN", "mode": "prove", "depth": 10, "failed_assertions": []})
    return ctx


def _s12(ctx):
    h = Path(ctx["repo"]) / "phase15/formal/mc_ctrl_fv.sv"
    t = h.read_text(encoding="utf-8").splitlines(True)
    i = next(i for i, ln in enumerate(t) if "assert (cmd_ready == !busy);" in ln)
    t[i] = "`ifdef MC_CHECK_READY\n" + t[i] + "`endif\n"
    h.write_text("".join(t), encoding="utf-8")
    ex = ctx["idx"]["executions"]["X-ctrl-fv-prove"]
    ex["sources"]["phase15/formal/mc_ctrl_fv.sv"] = M.sha256_file(h)
    return ctx


def _s13(ctx):
    _drop(ctx["idx"], "fifo-fv-prove")       # t_fifo_formal is a release-gate test that verifies mc.fifo.protocol
    return ctx


def _s14(ctx):
    _set(ctx["idx"], "rst-sim-run", classification="FAIL")
    ctx["waivers"] = _waiver_states([_wv({"objectives": ["mc.rst.sync"], "gaps": []})], AS_OF, "1.0.0")
    return ctx


def _s15(ctx):
    _s14(ctx)
    ctx["waivers"] = _waiver_states([_wv({"objectives": ["mc.rst.sync"], "gaps": []}, review_by="2026-12-01")],
                                    AS_OF, "1.0.0")
    return ctx


def _s16(ctx):
    _s14(ctx)
    ctx["waivers"] = _waiver_states([_wv({"objectives": ["mc.rst.sync"], "gaps": []}, approved_by=None)],
                                    AS_OF, "1.0.0")
    return ctx


def _s17(ctx):
    p = Path(ctx["repo"]) / "phase15/rtl/mc_alu.sv"
    p.write_text(p.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
    return ctx


def _s18(ctx):
    p = Path(ctx["repo"]) / "phase15/rtl/mc_rst_sync.sv"
    p.write_text(p.read_text(encoding="utf-8") + "// changed\n", encoding="utf-8")
    return ctx


def _design_hashes(ctx):
    return {p: M.sha256_file(Path(ctx["repo"]) / p) for p in ctx["catalog"]["design"]["sources"]}


def _s19(ctx):
    ctx["mutation"] = {"valid": 4, "killed": 3, "survived": 1, "score": 0.75, "survivors": ["M-fixture"],
                       "campaigns": [], "design_sources": _design_hashes(ctx)}
    ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES + ["mutation"]]
    return ctx


def _s20(ctx):
    ctx["mutation"] = {"valid": 3, "killed": 3, "survived": 0, "score": 1.0, "invalid": 1, "survivors": [],
                       "campaigns": [], "design_sources": _design_hashes(ctx)}
    ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES + ["mutation"]]
    return ctx


def _s21(ctx):
    ex = ctx["idx"]["executions"]["X-alu-sim-run"]
    ex["outputs"]["sim.log"] = "f" * 64
    ex["work"] = str(ctx["work"] / "X-alu-sim-run-missing")
    return ctx


def _s22(ctx):
    ctx["idx"]["campaigns"]["CP-synthetic"]["vstate"] = "COMPLETED"
    _drop(ctx["idx"], "ctrl-fv-prove")
    return ctx


def _s23(ctx):
    return ctx          # compared against S17's revision in run_all


def _s24(ctx):
    for g in ctx["policy"]["gates"]:
        if g["kind"] == "formal":
            g["params"] = {"required_result": "PROVEN"}     # 1.1.0: every property must be proven
    ctx["policy"]["version"] = "1.1.0"
    return ctx


SCENARIOS = [
    S(1, "all mandatory requirements have complete valid evidence", _s01, {"state": "READY_FOR_ENGINEERING_REVIEW"}),
    S(2, "a mandatory requirement has no test mapping", _s02,
      {"state": "NOT_READY", "requirement": {"REQ-RF-01": "UNMAPPED"}, "gap": "REQUIREMENT_UNMAPPED",
       "gate": {"G01-trace": "FAIL"}}),
    S(3, "a mapped test was never executed", _s03,
      {"state": "INCOMPLETE", "gap": "TEST_NOT_EXECUTED", "gate": {"G03-mandatory-tests": "INCOMPLETE"}}),
    S(4, "a mandatory test fails", _s04,
      {"state": "NOT_READY", "gap": "TEST_FAILED", "gate": {"G03-mandatory-tests": "FAIL", "G04-regression": "FAIL"}}),
    S(5, "a test passes but its evidence is incomplete", _s05,
      {"state": "INCOMPLETE", "gap": "EVIDENCE_INCOMPLETE", "gate": {"G05-evidence-complete": "INCOMPLETE"}}),
    S(6, "required coverage data is missing", _s06,
      {"state": "INCOMPLETE", "gap": "COVERAGE_UNMEASURED", "gate": {"G08-code-coverage": "INCOMPLETE"}}),
    S(7, "coverage data belongs to an older RTL revision", _s07,
      {"state": "INCOMPLETE", "gap": "COVERAGE_UNMEASURED", "gate": {"G08-code-coverage": "INCOMPLETE"},
       "coverage_integrity": "STALE"}),
    S(8, "a coverage report has an incorrect (unknowable) denominator: the tool's file is cut short", _s08,
      {"state": "INCOMPLETE", "gate": {"G08-code-coverage": "INCOMPLETE"}, "coverage_finding": "MALFORMED"}),
    S(9, "two tools report contradictory outcomes", _s09,
      {"state": "NOT_READY", "gap": "CONTRADICTORY_RESULTS", "gate": {"G04-regression": "FAIL"}}),
    S(10, "a formal property is bounded-proven where a proof is required", _s10,
      {"state": "INCOMPLETE", "gap": "PROPERTY_UNPROVEN", "gate": {"G11-formal": "INCOMPLETE"},
       "property_result": "BOUNDED_PROVEN"}),
    S(11, "a formal property is inconclusive (induction did not close)", _s11,
      {"state": "INCOMPLETE", "gap": "PROPERTY_UNPROVEN", "gate": {"G11-formal": "INCOMPLETE"},
       "property_result": "UNPROVEN"}),
    S(12, "an assertion is disabled by configuration", _s12,
      {"state": "INCOMPLETE", "gap": "ASSERTION_NOT_EVALUATED", "gate": {"G10-assertions": "INCOMPLETE"},
       "property_result": "DISABLED"}),
    S(13, "an objective is only partially verified (a mandatory verifying test missing)", _s13,
      {"state": "INCOMPLETE", "objective": {"mc.fifo.protocol": "PARTIALLY_VERIFIED"}}),
    S(14, "a critical gap has an approved waiver", _s14,
      {"state": "CONDITIONALLY_READY", "requirement": {"REQ-RST-01": "WAIVED"}, "waived_gap": "TEST_FAILED"}),
    S(15, "the waiver has expired", _s15,
      {"state": "NOT_READY", "requirement": {"REQ-RST-01": "FAILED"}, "gap": "WAIVER_REQUIRED"}),
    S(16, "the waiver is missing approval information", _s16,
      {"state": "NOT_READY", "requirement": {"REQ-RST-01": "FAILED"}, "gap": "WAIVER_REQUIRED"}),
    S(17, "an RTL change invalidates previously valid evidence", _s17,
      {"state": "INCOMPLETE", "gap": "STALE_EVIDENCE", "test": {"t_alu_sim": "STALE", "t_alu_formal": "STALE"}}),
    S(18, "an unrelated RTL change leaves independent evidence fresh", _s18,
      {"test": {"t_alu_sim": "PASS", "t_fifo_formal": "PASS", "t_rst_sim": "STALE"}}),
    S(19, "a mutant survives every selected test", _s19, {"state": "NOT_READY", "gate": {"G14-mutation": "FAIL"}}),
    S(20, "an invalid mutant is excluded from the score", _s20,
      {"state": "READY_FOR_ENGINEERING_REVIEW", "gate": {"G14-mutation": "PASS"}}),
    S(21, "the dossier references a missing artifact", _s21,
      {"state": "NOT_READY", "gate": {"G06-evidence-integrity": "FAIL"}}),
    S(22, "a campaign completed while mandatory verification is incomplete", _s22,
      {"state": "INCOMPLETE", "gate": {"G03-mandatory-tests": "INCOMPLETE"}}),
    S(23, "a historical assessment is compared with a newer revision", _s23, {"compare_with": "S17"}),
    S(24, "the gate policy changes between assessments (1.0.0 -> 1.1.0)", _s24,
      {"state": "INCOMPLETE", "gate": {"G11-formal": "INCOMPLETE"}, "policy_version": "1.1.0"}),
    S(25, "a sealed coverage report was edited after the run", _s25,
      {"state": "NOT_READY", "gate": {"G06-evidence-integrity": "FAIL"}, "coverage_finding": "HASH_MISMATCH"}),
]

# Per policy file: keys that replace a scenario's 1.0.0 expectation.  Under 1.1.0 the open REQUIREMENT_UNMAPPED
# gap for REQ-TOP-02 makes gate G01b INCOMPLETE, so no scenario can be above INCOMPLETE.
EXPECT_UNDER: Dict[str, Dict[str, Dict[str, Any]]] = {
    "phase18/policy-1.1.0.json": {
        "S01": {"state": "INCOMPLETE", "gate": {"G01b-trace-all": "INCOMPLETE"}, "gap": "REQUIREMENT_UNMAPPED"},
        "S14": {"state": "INCOMPLETE"},
        "S20": {"state": "INCOMPLETE"},
    },
}


def expected(s: Dict[str, Any], policy: str = POL) -> Dict[str, Any]:
    return {**s["expect"], **EXPECT_UNDER.get(policy, {}).get(s["id"], {})}


def prepare(repo: Path, tmp: Path) -> Path:
    """A scratch copy of what the scenarios read (catalog sources and the phase18 files)."""
    dst = Path(tmp) / "repo"
    if dst.exists():
        shutil.rmtree(dst)
    for d in ("phase15", "phase18", "ava_graph/vcampaign/drivers"):
        shutil.copytree(Path(repo) / d, dst / d)
    return dst


def run_scenario(s: Dict[str, Any], repo: Path, tmp: Path, policy: str = POL) -> Dict[str, Any]:
    work = Path(tmp) / s["id"]
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    r = prepare(repo, work)
    ins = load_inputs(r, policy)
    ctx = {"repo": r, "work": work / "runs", "idx": synthetic_index(r, ins["catalog"]), "waivers": {}, "mutation": None,
           **copy.deepcopy(ins)}
    ctx["work"].mkdir()
    if s["id"] not in ("S06", "S07", "S08", "S19", "S20", "S25"):
        ctx["policy"]["gates"] = [g for g in ctx["policy"]["gates"] if g["kind"] in BASE_GATES]
    ctx = s["setup"](ctx)
    a = AS.assess(repo=r, catalog=ctx["catalog"], requirements=ctx["requirements"], policy=ctx["policy"],
                  evidence=ctx["idx"], waivers=ctx["waivers"], as_of=AS_OF, mutation=ctx["mutation"])
    return {"assessment": a, "ctx": ctx}


def check(s: Dict[str, Any], a: Dict[str, Any], policy: str = POL) -> Dict[str, Any]:
    e, got, bad = expected(s, policy), {}, []
    gates = {g["gate_id"]: g["outcome"] for g in a["gates"]}
    got["state"] = a["readiness"]["state"]
    if "state" in e and got["state"] != e["state"]:
        bad.append(f"state {got['state']} != {e['state']}")
    for k, v in (e.get("gate") or {}).items():
        got.setdefault("gate", {})[k] = gates.get(k)
        if gates.get(k) != v:
            bad.append(f"gate {k} {gates.get(k)} != {v}")
    for k, v in (e.get("requirement") or {}).items():
        x = a["requirements"][k]["state"] if k in a["requirements"] else None
        got.setdefault("requirement", {})[k] = x
        if x != v and not (v == "UNMAPPED" and a["requirements"][k]["mapping"] == "UNMAPPED"):
            bad.append(f"requirement {k} {x} != {v}")
    for k, v in (e.get("objective") or {}).items():
        x = a["objectives"][k]["state"]
        got.setdefault("objective", {})[k] = x
        if x != v:
            bad.append(f"objective {k} {x} != {v}")
    for k, v in (e.get("test") or {}).items():
        x = a["tests"][k]["state"]
        got.setdefault("test", {})[k] = x
        if x != v:
            bad.append(f"test {k} {x} != {v}")
    classes = {g["class"] for g in a["gaps"] if not g["waived"]}
    if e.get("gap"):
        got["gap_classes"] = sorted(classes)
        if e["gap"] not in classes:
            bad.append(f"no open {e['gap']} gap")
    if e.get("waived_gap"):
        if e["waived_gap"] not in {g["class"] for g in a["gaps"] if g["waived"]}:
            bad.append(f"no waived {e['waived_gap']} gap")
    if e.get("property_result"):
        rs = {p["result"] for p in a["properties"].values()}
        got["property_results"] = sorted(rs)
        if e["property_result"] not in rs:
            bad.append(f"no property {e['property_result']}")
    if e.get("coverage_integrity"):
        ints = {o["integrity"] for o in a["coverage"]["observations"]}
        got["coverage_integrity"] = sorted(ints)
        if e["coverage_integrity"] not in ints:
            bad.append(f"no {e['coverage_integrity']} coverage observation")
    if e.get("coverage_finding"):
        fs = {f["integrity"] for f in a["coverage"]["findings"]}
        got["coverage_findings"] = sorted(fs)
        if e["coverage_finding"] not in fs:
            bad.append(f"no {e['coverage_finding']} coverage finding")
    if e.get("policy_version") and a["inputs"]["policy"]["version"] != e["policy_version"]:
        bad.append("policy version not recorded")
    return {"ok": not bad, "problems": bad, "got": got, "expected": e}


def run_all(repo: Path, out: Path, policy: str = POL) -> List[Dict[str, Any]]:
    """Every scenario; S23 compares S01's assessment (older revision) with S17's (newer)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows, kept = [], {}
    for s in SCENARIOS:
        if s["id"] == "S23":
            continue
        res = run_scenario(s, repo, out / "work", policy)
        a = res["assessment"]
        kept[s["id"]] = a
        c = check(s, a, policy)
        rows.append({"id": s["id"], "name": s["name"], **c, "gates": {g["gate_id"]: g["outcome"] for g in a["gates"]},
                     "gap_classes": sorted({g["class"] for g in a["gaps"]}), "assessment_digest": a["assessment_digest"]})
    old, new = kept["S01"], kept["S17"]
    ch = sorted(t for t in old["tests"] if old["tests"][t]["state"] != new["tests"][t]["state"])
    exp = ["t_alu_cocotb", "t_alu_formal", "t_alu_sim", "t_top_random_iv", "t_top_random_vl", "t_top_smoke"]
    old_exp = expected(SCENARIOS[0], policy)["state"]
    ok = (old["readiness"]["state"] == old_exp and new["readiness"]["state"] == "INCOMPLETE"
          and old["inputs"]["target"]["design_sources"] != new["inputs"]["target"]["design_sources"] and ch == exp)
    rows.insert(22, {"id": "S23", "name": next(s["name"] for s in SCENARIOS if s["id"] == "S23"), "ok": ok,
                     "problems": [] if ok else [f"changed tests {ch} != {exp}"],
                     "got": {"old": old["readiness"]["state"], "new": new["readiness"]["state"], "tests_changed": ch},
                     "expected": {"old": old_exp, "new": "INCOMPLETE", "tests_changed": exp}})
    # reproducibility: the same scenario twice gives the same assessment digest
    again = run_scenario(SCENARIOS[0], repo, out / "work2", policy)["assessment"]
    rows.append({"id": "R01", "name": "same inputs, same assessment digest (S01 run twice)",
                 "ok": False, "problems": [], "got": {"a": kept["S01"]["assessment_digest"],
                                                      "b": again["assessment_digest"]}, "expected": "equal"})
    rows[-1]["ok"] = rows[-1]["got"]["a"] == rows[-1]["got"]["b"]
    (out / "scenario_results.json").write_text(json.dumps(rows, indent=1, sort_keys=True, default=str) + "\n",
                                               encoding="utf-8")
    return rows
