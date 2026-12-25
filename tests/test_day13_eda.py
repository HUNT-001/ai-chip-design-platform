"""Day 13: the EDA integration contract -- descriptors, lifecycle, configuration checks,
failure classes, normalized execution results, FuseSoC, reproduction and graph traces.

Portable tests stand a small Python command in for the tool (it prints what the
tool prints and exits as the tool exits), so they run on CI without any EDA
tool and still go through ``run_and_record``, the classifier and VOE's
validation.  ``test_real_*`` run Verilator, Icarus, cocotb, yosys-smtbmc and
FuseSoC for real and are skipped where those are missing.  A passing portable
test is not evidence that a real tool was run.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
for p in (str(ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evidence_helpers import git  # noqa: E402

from ava_evidence import manifest as M  # noqa: E402
from ava_evidence import repro as R  # noqa: E402
from ava_graph.eda import classify as CL  # noqa: E402
from ava_graph.eda import config as CFG  # noqa: E402
from ava_graph.eda import contract as C  # noqa: E402
from ava_graph.eda import executions as X  # noqa: E402
from ava_graph.eda import fusesoc as F  # noqa: E402
from ava_graph.eda import graph as EG  # noqa: E402
from ava_graph.eda.__main__ import fusesoc_spec  # noqa: E402
from ava_graph.store import GraphStore  # noqa: E402
from ava_graph.vcampaign import orchestrate as O  # noqa: E402
from ava_graph.vcampaign import spec as SP  # noqa: E402
from ava_graph.vcampaign import stages as ST  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

POSIX = os.name == "posix"
FIX = "tests/fixtures/day13/rtl"
FILES = ["phase3/rtl/alu.sv", "phase3/sim/tb_alu.sv", "phase3/formal/alu_fv.sv", "phase3/cocotb/cocotb_alu.py",
         "phase3/ava_phase3_alu.core",
         "ava_graph/vcampaign/drivers/sim_drive.py", "ava_graph/vcampaign/drivers/cocotb_drive.py",
         "ava_graph/vcampaign/drivers/formal_drive.py",
         *[f"{FIX}/{n}" for n in ("tb_ok.sv", "tb_fail.sv", "tb_syntax.sv", "tb_elab.sv", "tb_fatal.sv",
                                  "tb_hang.sv")]]


def fake_probe(missing=()):
    def probe(name):
        if name in missing:
            return {"name": name, "version": None, "unavailable": "not on PATH"}
        if name in T.PRESENCE_ONLY:
            return {"name": name, "version": "present", "record": False}
        return {"name": name, "version": f"{name} 9.9-fixture", "version_args": ["--version"]}
    return probe


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    for f in FILES:
        (r / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, r / f)
    git(r, "init", "-q")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "fixture")
    return r


def mini_spec(stages):
    objs = sorted({o for s in stages for o in s.get("objectives") or []}) or ["fx.check"]
    for s in stages:
        if ST.KINDS[s["kind"]]["role"] != "build":
            s.setdefault("check", "fx.check")
            s.setdefault("objectives", [objs[0]])
    return {"schema": SP.SCHEMA, "name": "day13 fixture", "design": {"name": "fx", "sources": []},
            "objectives": [{"id": o, "claim": "fixture"} for o in objs], "stages": stages}


# These fixtures stand in for the tools with short Python commands; what they test is scheduling,
# normalisation and lineage, not isolation.  They run without the sandbox, explicitly, so they behave
# the same on every CI leg (Windows has no bubblewrap).  The sandbox has its own tests in
# tests/test_tool_sandbox.py (#265).
NO_SANDBOX = {"sandbox": "unsafe-no-sandbox"}


def run_stages(spec, repo, tmp, probe=None, isolation=None):
    """Run each stage of ``spec`` in order through the Day 14 runner; return {stage: (record, work)}."""
    cdir = tmp / "camp"
    (cdir / "records").mkdir(parents=True, exist_ok=True)
    runner = ST.make_runner(spec, repo, cdir / "work", cdir, probe=probe or T.probe, isolation=isolation)
    out = {}
    for s in spec["stages"]:
        task = {"test": s["id"], "execution_id": M.new_execution_id(), "campaign_id": "CP-day13fixture"}
        rec, work = runner(task)
        (cdir / "records" / f"{rec['execution_id']}.json").write_bytes(M.dumps(rec))
        out[s["id"]] = (rec, work)
    return out


def norm(rec, work, spec, sid, repo=None):
    stage = next(s for s in spec["stages"] if s["id"] == sid)
    return C.normalize_execution(rec, work, stage, spec, repo=repo)


def stand_in(tmp, text_err="", text_out="", code=0, outputs=(), files=None, semantics="posix",
             isolation=None, timeout=None, extra=""):
    """run_and_record with a Python command standing in for a tool."""
    work = tmp / f"w{time.monotonic_ns()}"
    work.mkdir()
    code_s = (f"import sys\n"
              f"sys.stderr.write({text_err!r}); sys.stdout.write({text_out!r})\n"
              + "".join(f"open({k!r},'w').write({v!r})\n" for k, v in (files or {}).items())
              + extra + f"sys.exit({code})\n")
    rec = M.new_record(activity="simulation", test_id="fx", test_config={"adapter": T.ADAPTER_VERSION})
    rec = M.run_and_record(rec, ["{python}", "-c", code_s], work, outputs=list(outputs), timeout=timeout,
                           exit_semantics=semantics, isolation=isolation)
    return rec, work


# ── contract ─────────────────────────────────────────────────────────────────

def test_lifecycle_paths():
    C.check_path(["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "RUNNING", "COMPLETED"])
    C.check_path(["DISCOVERED", "FAILED"])
    C.check_path(["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "CANCELLED"])
    for bad in (["VALIDATED", "COMPLETED"], ["DISCOVERED", "COMPLETED"],
                ["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "RUNNING"],
                ["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "TIMED_OUT"]):
        with pytest.raises(C.ContractError):
            C.check_path(bad)


def test_descriptors_cover_every_kind_and_validate():
    ds = C.descriptors()
    assert {d["kind"] for d in ds} == set(ST.KINDS)
    for d in ds:
        assert C.check_descriptor(d) == [], d["kind"]
        assert d["isolation"]["sandbox"] == ST.ISOLATION["sandbox"] == "bwrap"  # the descriptor says what runs (#265)
    # Day 18: Verilator coverage is implemented (opt-in per stage); no other kind claims it
    assert {d["kind"] for d in ds if d["supports"]["coverage"]} == {"verilator_build", "verilator_run"}


def test_discover_reports_missing_tool():
    d = C.discover("verilator_build", probe=fake_probe(missing=("verilator",)))
    assert d["state"] == "FAILED" and d["error_class"] == "TOOL_NOT_FOUND" and d["missing"] == ["verilator"]
    assert C.discover("formal", probe=fake_probe())["state"] == "DISCOVERED"


# ── configuration checks ─────────────────────────────────────────────────────

@pytest.mark.parametrize("args,needle", [
    ({"top": "-o/tmp/x", "sources": ["a.sv"]}, "top"),
    ({"top": "tb", "sources": ["-I/etc"]}, "sources"),
    ({"top": "tb", "sources": ["../outside.sv"]}, "sources"),
    ({"top": "tb", "sources": ["/etc/passwd"]}, "sources"),
    ({"top": "tb", "sources": ["a.sv"], "defines": {"A B": 1}}, "defines"),
    ({"top": "tb", "sources": ["a.sv"], "defines": {"A": "1; rm -rf /"}}, "defines"),
])
def test_spec_refuses_option_and_path_injection(args, needle):
    spec = mini_spec([{"id": "vl-build", "kind": "verilator_build", "args": args},
                      {"id": "vl-sim", "kind": "verilator_run", "requires": ["vl-build"], "seed": 1}])
    errs = SP.validate(spec)
    assert any(needle in e for e in errs), errs


def test_plusarg_and_test_module_checks():
    errs = CFG.check_args("cocotb_test", {"top": "alu", "test_dir": "phase3/cocotb", "test_module": "../x",
                                          "plusargs": {"NVEC": "5;id"}})
    assert any("test_module" in e for e in errs) and any("plusargs" in e for e in errs)
    assert CFG.check_args("cocotb_test", {"top": "alu", "test_dir": "phase3/cocotb", "test_module": "cocotb_alu",
                                          "plusargs": {"NVEC": 5000}}) == []


def test_missing_source_is_recorded_and_never_run(tmp_path, repo):
    spec = mini_spec([{"id": "vl-build", "kind": "verilator_build",
                       "args": {"top": "tb_ok", "sources": [f"{FIX}/no_such_file.sv"]}}])
    rec, work = run_stages(spec, repo, tmp_path, probe=fake_probe())["vl-build"]
    assert rec["execution"]["command"] is None and rec["execution"]["exit_status"] is None
    assert "missing source" in rec["execution"]["error"]
    n = norm(rec, work, spec, "vl-build", repo)
    assert n["error_class"] == "MISSING_SOURCE" and n["lifecycle_path"] == ["DISCOVERED", "FAILED"]
    assert C.check_execution(n, rec) == []


def test_symlink_source_out_of_repo_is_refused(tmp_path, repo):
    outside = tmp_path / "secret.sv"
    outside.write_text("module secret; endmodule\n", encoding="utf-8")
    (repo / FIX / "link.sv").symlink_to(outside)
    spec = mini_spec([{"id": "vl-build", "kind": "verilator_build",
                       "args": {"top": "secret", "sources": [f"{FIX}/link.sv"]}}])
    rec, _ = run_stages(spec, repo, tmp_path, probe=fake_probe())["vl-build"]
    assert rec["execution"]["command"] is None and "outside the repository" in rec["execution"]["error"]


def test_missing_tool_is_recorded_and_never_run(tmp_path, repo):
    spec = mini_spec([{"id": "vl-build", "kind": "verilator_build",
                       "args": {"top": "tb_ok", "sources": [f"{FIX}/tb_ok.sv"]}}])
    rec, work = run_stages(spec, repo, tmp_path, probe=fake_probe(missing=("verilator",)))["vl-build"]
    n = norm(rec, work, spec, "vl-build", repo)
    assert n["error_class"] == "TOOL_NOT_FOUND" and n["lifecycle"] == "FAILED" and n["result"] == "NONE"


# ── failure classes from stand-in tools (portable) ───────────────────────────

@pytest.mark.parametrize("kind,err,want", [
    ("verilator_build", "%Error: tb.sv:5:5: syntax error, unexpected $finish\n", "COMPILE_ERROR"),
    ("verilator_build", "%Error: tb.sv:3:3: Cannot find file containing module: 'missing_module'\n",
     "ELABORATION_ERROR"),
    ("verilator_build", "%Error: Specified --top-module 'nope' was not found in design.\n", "ELABORATION_ERROR"),
    ("icarus_build", "tb.sv:5: syntax error\n", "COMPILE_ERROR"),
    ("icarus_build", "tb.sv:3: error: Unknown module type: missing_module\n", "ELABORATION_ERROR"),
])
def test_build_failure_classes(tmp_path, kind, err, want):
    rec, work = stand_in(tmp_path, text_err=err, code=1)
    assert CL.classify(rec, work, kind)[0] == want


def test_run_failure_classes(tmp_path):
    rec, work = stand_in(tmp_path, files={"sim.log": "MISMATCH a=1\nSIM_RESULT FAIL n=1 fails=1\n"}, code=1,
                         outputs=["sim.log"], semantics="ava")
    assert CL.classify(rec, work, "verilator_run") == ("TEST_FAILURE",
                                                        ["MISMATCH a=1", "SIM_RESULT FAIL n=1 fails=1"])
    rec, work = stand_in(tmp_path, files={"sim.log": "%Fatal: tb.sv:4: fixture abort\n"}, code=3,
                         outputs=["sim.log"], semantics="ava")
    assert CL.classify(rec, work, "verilator_run")[0] == "SIMULATION_FAILURE"


def test_edited_log_cannot_change_the_class(tmp_path):
    rec, work = stand_in(tmp_path, text_err="%Error: tb.sv:5:5: syntax error\n", code=1)
    (work / ".evidence_logs" / rec["execution_id"] / "stderr.txt").write_text(
        "%Error: Cannot find file containing module: 'x'\n", encoding="utf-8")
    assert CL.classify(rec, work, "verilator_build")[0] == "UNKNOWN"  # the edited log is not read


@pytest.mark.skipif(not POSIX, reason="signals and resource limits are POSIX")
def test_interrupted_and_resource_limit(tmp_path):
    rec, work = stand_in(tmp_path, extra="import os, signal; os.kill(os.getpid(), signal.SIGTERM)\n")
    assert CL.classify(rec, work, "verilator_run")[0] == "INTERRUPTED"
    work2 = tmp_path / "flood"
    work2.mkdir()
    r2 = M.new_record(activity="simulation", test_id="fx")
    r2 = M.run_and_record(r2, ["head", "-c", "3000000", "/dev/zero"], work2, isolation={"file_mb": 1})
    assert CL.classify(r2, work2, "verilator_run")[0] == "RESOURCE_LIMIT"
    log = work2 / ".evidence_logs" / r2["execution_id"] / "stdout.txt"
    assert log.stat().st_size <= 1024 * 1024


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="ascii").split()[2] != "Z"
    except OSError:
        return True


@pytest.mark.skipif(not POSIX, reason="process groups are POSIX")
def test_timeout_kills_the_whole_process_group(tmp_path):
    extra = ("import subprocess, time\np = subprocess.Popen(['sleep', '60'])\n"
             "open('child.pid', 'w').write(str(p.pid))\ntime.sleep(60)\n")
    t0 = time.monotonic()
    rec, work = stand_in(tmp_path, extra=extra, timeout=2)
    assert time.monotonic() - t0 < 20
    assert rec["execution"]["error"] == "timeout"
    pid = int((work / "child.pid").read_text(encoding="ascii"))
    time.sleep(0.5)
    assert not _alive(pid), "the grandchild outlived the timeout"
    assert CL.classify(rec, work, "verilator_run")[0] == "TIMEOUT"


# ── normalized results cannot claim more than the record ─────────────────────

def test_check_execution_refuses_fabricated_results(tmp_path, repo):
    spec = mini_spec([{"id": "vl-build", "kind": "verilator_build",
                       "args": {"top": "tb_ok", "sources": [f"{FIX}/no_such.sv"]}}])
    rec, work = run_stages(spec, repo, tmp_path, probe=fake_probe())["vl-build"]
    n = norm(rec, work, spec, "vl-build", repo)
    forged = {**n, "lifecycle": "COMPLETED", "result": "PASS",
              "lifecycle_path": ["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "RUNNING", "COMPLETED"]}
    errs = C.check_execution(forged, rec)
    assert any("COMPLETED" in e for e in errs) and any("PASS" in e for e in errs)
    assert C.check_execution({**n, "design_correctness": "CORRECT"}, rec)
    tampered = dict(rec, execution={**rec["execution"], "exit_status": 0, "outcome": "pass"})
    t = norm(tampered, work, spec, "vl-build", repo)
    assert t["error_class"] == "RECORD_TAMPERED" and t["lifecycle"] == "INCOMPLETE" and t["result"] == "NONE"
    assert C.check_execution(t, tampered) == []
    assert C.check_execution({**t, "lifecycle": "COMPLETED"}, tampered)


def test_cancelled_stage_without_record():
    n = C.not_run_execution({"id": "vl-sim", "kind": "verilator_run"}, {"outcome": "cancelled"}, "CP-x")
    assert n["lifecycle"] == "CANCELLED" and C.check_execution(n, None) == []
    assert C.check_execution({**n, "result": "PASS"}, None)


# ── reproduction ─────────────────────────────────────────────────────────────

@pytest.mark.skipif(not POSIX, reason="the execute bit is POSIX")
def test_reproduction_keeps_the_execute_bit(tmp_path, repo):
    work = tmp_path / "run"
    work.mkdir()
    (work / "tool.sh").write_text("#!/bin/sh\necho ran > out.txt\n", encoding="utf-8")
    (work / "tool.sh").chmod(0o755)
    rec = M.new_record(activity="simulation", test_id="fx", campaign_id="CP-day13fixture", seed=1)
    rec = M.run_and_record(rec, ["./tool.sh"], work, inputs=["tool.sh"], outputs=["out.txt"], repo=repo,
                           repo_sources=[f"{FIX}/tb_ok.sv"])
    assert rec["execution"]["outcome"] == "pass"
    R.build_package(rec, work, tmp_path / "pkg")
    res = R.reproduce(tmp_path / "pkg", tmp_path / "attempt", repo=repo, confirm=True, timeout=30)
    assert res["ran"] and res["comparison"] == "match", res.get("reasons") or res


def test_copied_build_directory_is_recorded_whole(tmp_path, repo, monkeypatch):
    real = ST.command_for

    def fake(stage):
        c = real(stage)
        if stage["kind"] == "cocotb_build":
            c["command"] = ["{python}", "-c", "import os; os.makedirs('sim_build/obj', exist_ok=True); "
                            "open('sim_build/alu','w').write('bin'); open('sim_build/obj/lib.so','w').write('so')"]
        if stage["kind"] == "cocotb_test":
            c["command"] = ["{python}", "-c", "open('results.xml','w').write('<testsuites><testsuite>"
                            "<testcase name=\"t\" classname=\"c\"/></testsuite></testsuites>')"]
        return c
    monkeypatch.setattr(ST, "command_for", fake)
    spec = mini_spec([{"id": "cc-build", "kind": "cocotb_build", "args": {"top": "alu",
                                                                         "sources": ["phase3/rtl/alu.sv"]}},
                      {"id": "cc-test", "kind": "cocotb_test", "requires": ["cc-build"], "seed": 1,
                       "args": {"top": "alu", "test_dir": "phase3/cocotb", "test_module": "cocotb_alu"}}])
    out = run_stages(spec, repo, tmp_path, probe=fake_probe(), isolation=NO_SANDBOX)
    b = {a["path"] for a in out["cc-build"][0]["artifacts"] if a["role"] == "output"}
    t = {a["path"] for a in out["cc-test"][0]["artifacts"] if a["role"] == "input"}
    assert {"sim_build/alu", "sim_build/obj/lib.so"} <= b
    assert {"sim_build/alu", "sim_build/obj/lib.so"} <= t


# ── FuseSoC (portable part) ──────────────────────────────────────────────────

def _edam(tmp, repo, files, params=None, extra=None):
    ed = tmp / "build" / "ava_phase3_alu_tb_1.0.0" / "sim-verilator"
    for name, src in files:
        (ed / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / src, ed / name)
    core = os.path.relpath(repo / "phase3" / "ava_phase3_alu.core", ed)
    d = {"version": "0.2.1", "toplevel": "tb_alu", "cores": {"ava:phase3:alu_tb:1.0.0": {"core_file": core}},
         "parameters": params if params is not None else
         {"NVEC": {"datatype": "int", "paramtype": "vlogdefine", "default": 64}},
         "files": [{"name": n, "file_type": "systemVerilogSource", "core": "ava:phase3:alu_tb:1.0.0"}
                   for n, _ in files], **(extra or {})}
    return d, ed


def test_fusesoc_edam_maps_back_to_repository_files(tmp_path, repo):
    files = [("src/ava_phase3_alu_tb_1.0.0/rtl/alu.sv", "phase3/rtl/alu.sv"),
             ("src/ava_phase3_alu_tb_1.0.0/sim/tb_alu.sv", "phase3/sim/tb_alu.sv")]
    d, ed = _edam(tmp_path, repo, files)
    args = F.stage_args(d, ed, repo)
    assert args["top"] == "tb_alu" and args["sources"] == ["phase3/rtl/alu.sv", "phase3/sim/tb_alu.sv"]
    assert args["defines"] == {"NVEC": 64}
    (ed / files[0][0]).write_text("module alu; endmodule\n", encoding="utf-8")
    with pytest.raises(F.FuseSocError, match="differs"):
        F.stage_args(d, ed, repo)


@pytest.mark.parametrize("params,extra,needle", [
    ({"W": {"paramtype": "vlogparam", "default": 8}}, None, "vlogparam"),
    ({"S": {"paramtype": "vlogdefine", "default": "x"}}, None, "non-integer"),
    (None, {"vpi": [{"name": "x"}]}, "vpi"),
])
def test_fusesoc_refuses_what_stages_cannot_pass_on(tmp_path, repo, params, extra, needle):
    d, ed = _edam(tmp_path, repo, [("src/ava_phase3_alu_tb_1.0.0/rtl/alu.sv", "phase3/rtl/alu.sv")],
                  params=params, extra=extra)
    with pytest.raises(F.FuseSocError, match=needle):
        F.stage_args(d, ed, repo)


# ── real tools ───────────────────────────────────────────────────────────────

HAVE_VL = T.available("verilator")
HAVE_FUSESOC = F.probe().get("version") is not None
REAL_ALL = all(T.available(t) for t in ("verilator", "iverilog", "yosys", "z3", "cocotb-config")) and \
    T.probe("yosys-smtbmc").get("version") is not None


def _vl(sid, top, src, timeout=120):
    return [{"id": f"{sid}-b", "kind": "verilator_build", "args": {"top": top, "sources": [f"{FIX}/{src}"]},
             "timeout_s": 300},
            {"id": f"{sid}-r", "kind": "verilator_run", "requires": [f"{sid}-b"], "seed": 1, "timeout_s": timeout}]


@pytest.mark.skipif(not (HAVE_VL and POSIX), reason="needs verilator on PATH (POSIX)")
def test_real_verilator_failure_classes(tmp_path, repo):
    spec = mini_spec([*_vl("ok", "tb_ok", "tb_ok.sv"), *_vl("fail", "tb_fail", "tb_fail.sv"),
                      *_vl("fatal", "tb_fatal", "tb_fatal.sv"), *_vl("hang", "tb_hang", "tb_hang.sv", timeout=5),
                      {"id": "syn-b", "kind": "verilator_build",
                       "args": {"top": "tb_syntax", "sources": [f"{FIX}/tb_syntax.sv"]}},
                      {"id": "elab-b", "kind": "verilator_build",
                       "args": {"top": "tb_elab", "sources": [f"{FIX}/tb_elab.sv"]}}])
    out = run_stages(spec, repo, tmp_path, isolation=ST.ISOLATION)
    got = {}
    for sid, (rec, work) in out.items():
        n = norm(rec, work, spec, sid, repo)
        assert C.check_execution(n, rec) == [], (sid, C.check_execution(n, rec))
        assert n["evidence"]["voe_state"] != "INVALID", (sid, n["evidence"])
        got[sid] = (n["lifecycle"], n["result"], n["error_class"])
    assert got["ok-b"] == ("COMPLETED", "NONE", "NONE")
    assert got["ok-r"] == ("COMPLETED", "PASS", "NONE")
    assert got["fail-r"] == ("COMPLETED", "FAIL", "TEST_FAILURE")
    assert got["fatal-r"] == ("FAILED", "NONE", "SIMULATION_FAILURE")
    assert got["hang-r"] == ("TIMED_OUT", "NONE", "TIMEOUT")
    assert got["syn-b"] == ("FAILED", "NONE", "COMPILE_ERROR")
    assert got["elab-b"] == ("FAILED", "NONE", "ELABORATION_ERROR")
    hang_work = out["hang-r"][1]
    time.sleep(0.5)
    left = [p for p in Path("/proc").iterdir() if p.name.isdigit() and _cmd(p).startswith(str(hang_work))]
    assert not left, "the hung simulator outlived its timeout"


def _cmd(p):
    try:
        return (p / "cmdline").read_bytes().split(b"\0")[0].decode(errors="replace")
    except OSError:
        return ""


def _template():
    return {"schema": SP.SCHEMA, "name": "ALU through FuseSoC", "design": {"name": "alu", "sources": []},
            "objectives": [{"id": "alu.equivalence.simulated", "claim": "matches the SV golden on random vectors"}],
            "stages": [{"id": "vl-build", "kind": "verilator_build", "args": {"defines": {"NVEC": 2000}},
                        "timeout_s": 600},
                       {"id": "vl-sim", "kind": "verilator_run", "requires": ["vl-build"], "seed": 3,
                        "check": "alu.golden_equivalence", "objectives": ["alu.equivalence.simulated"],
                        "timeout_s": 300}],
            "limits": {"workers": 1, "cpu": 1, "retries_on_error": 0}}


@pytest.mark.skipif(not (HAVE_VL and HAVE_FUSESOC and POSIX), reason="needs verilator and fusesoc on PATH")
def test_real_fusesoc_verilator_campaign_end_to_end(tmp_path, repo):
    spec = fusesoc_spec(repo, "phase3", "ava:phase3:alu_tb:1.0.0", "sim", "verilator", tmp_path / "fz",
                        _template())
    assert spec["stages"][0]["args"]["sources"] == ["phase3/rtl/alu.sv", "phase3/sim/tb_alu.sv"]
    assert spec["stages"][0]["args"]["top"] == "tb_alu"
    assert spec["stages"][0]["args"]["defines"] == {"NVEC": 2000, "INJECT_BUG": 0}
    frec = json.loads((tmp_path / "fz" / "fusesoc_record.json").read_bytes())
    assert frec["record_digest"] == M.record_digest(frec)
    assert any(t["name"] == "fusesoc" and t["version"] for t in frec["tools"]), frec["tools"]
    assert SP.validate(spec) == []
    cdir = O.create(tmp_path / "root", spec)
    O.approve(cdir, "Pavan (test)")
    an = O.run(cdir, repo)
    assert an["assessment"]["overall"] == "OBJECTIVES_MET"
    doc = X.campaign_executions(cdir, repo)
    assert doc["refused"] == []
    by = {n["stage"]: n for n in doc["executions"]}
    assert by["vl-sim"]["lifecycle"] == "COMPLETED" and by["vl-sim"]["result"] == "PASS"
    assert any(t["name"] == "verilator" and t["version"] for t in by["vl-build"]["tools"])
    g = GraphStore()
    X.ingest(g, cdir, repo)
    tr = EG.trace_execution(g, by["vl-sim"]["execution_id"])
    assert tr["execution"]["props"]["lifecycle"] == "COMPLETED"
    assert any(t["props"].get("name") == "verilator" for t in tr["tools"])
    assert tr["results"] and tr["assessments"]
    res = O.reproduce(cdir, by["vl-sim"]["execution_id"], repo, tmp_path / "repro", confirm=True)
    assert res["ran"] and res["comparison"] == "match", res.get("reasons") or res


@pytest.mark.skipif(not (REAL_ALL and POSIX), reason="needs verilator, iverilog, yosys, yosys-smtbmc, z3, cocotb")
def test_real_buggy_alu_traces_and_reproduces(tmp_path, repo):
    spec = json.loads((ROOT / "phase3" / "campaigns" / "alu_buggy.json").read_text(encoding="utf-8"))
    cdir = O.create(tmp_path / "root", spec)
    O.approve(cdir, "Pavan (test)")
    an = O.run(cdir, repo)
    assert an["assessment"]["overall"] == "VIOLATED"
    doc = X.campaign_executions(cdir, repo)
    assert doc["refused"] == []
    by = {n["stage"]: n for n in doc["executions"]}
    assert (by["fv-prove"]["lifecycle"], by["fv-prove"]["result"], by["fv-prove"]["error_class"]) == \
        ("COMPLETED", "FAIL", "PROPERTY_VIOLATION")
    assert by["cc-test"]["result"] == "FAIL" and \
        {i["item"] for i in by["cc-test"]["result_items"]} >= {"test:random_vectors", "test:corner_vectors"}
    g = GraphStore()
    ing = X.ingest(g, cdir, repo)
    assert ing["eda"]["counterexamples"] == 1
    fail = next(r for r in an["results"] if r["stage"] == "fv-prove" and r["classification"] == "FAIL")
    tr = EG.trace_failure(g, fail["result_id"])
    assert tr["counterexamples"] and tr["modules"] and tr["modules"][0]["strength"] == "inferred"
    x = tr["executions"][0]
    assert x["tests"] and x["revisions"] and x["commits"] and x["tools"]
    res = O.reproduce(cdir, by["cc-test"]["execution_id"], repo, tmp_path / "repro", confirm=True)
    assert res["ran"] and res["comparison"] == "match", res.get("reasons") or res
