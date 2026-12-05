"""The RVFI channel for Ibex simple_system (#159, #190).

The expected values come from the programs' sources, the RISC-V definition of
each instruction, and docs/dut_commit_log.md; the inputs are event streams
recorded from the simulator (tests/fixtures/rvfi/PROVENANCE.md).  No toolchain
is needed except for the one end-to-end test at the end.
"""
import copy
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
IBEX = REPO_ROOT / "validation" / "ibex"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "rvfi"
PROGRAMS = ("arith_branch", "muldiv", "loadstore", "csr")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _asm():
    return _load("rvfi_to_commitlog", IBEX / "rvfi" / "rvfi_to_commitlog.py")


def _events(name):
    text = (FIXTURES / f"{name}.events.jsonl").read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines()]


def _records(name):
    return _asm().convert_events(_events(name))


def _by_instr(recs, word):
    return [r for r in recs if r["instr"] == word]


def test_the_fixtures_are_the_recorded_bytes():
    page = (FIXTURES / "PROVENANCE.md").read_text(encoding="utf-8")
    found = sorted(FIXTURES.glob("*.events.jsonl"))
    assert len(found) == 6
    for p in found:
        assert hashlib.sha256(p.read_bytes()).hexdigest() in page, p.name


# -- CSRs: explicit writes only, the value the register then holds -------------

def test_a_csr_write_is_reported_with_its_committed_value():
    recs = _records("csr")
    assert _by_instr(recs, "0x34051073")[0]["csrs"] == {"mscratch": "0x5a5a1234"}  # csrw
    assert _by_instr(recs, "0x3405a4f3")[0]["csrs"] == {"mscratch": "0x5a5aff34"}  # csrrs a1


def test_a_csrrs_that_only_reads_writes_nothing():
    rec = _by_instr(_records("csr"), "0x34002473")[0]          # csrr s0, mscratch
    assert rec["csrs"] == {} and rec["regs"] == {"x8": "0x5a5a1234"}


def test_every_csr_write_is_on_a_csr_instruction():
    for name in PROGRAMS + ("trap", "irq"):
        for r in _records(name):
            if r["csrs"]:
                word = int(r["instr"], 16)
                assert word & 0x7f == 0x73 and (word >> 12) & 7, (name, r["pc"])


# -- traps -------------------------------------------------------------------

def test_ecall_carries_the_values_of_the_save_event():
    rec = _by_instr(_records("trap"), "0x00000073")[0]
    assert rec["trap"] == {"cause": "0x0000000b", "tval": "0x00000000", "tvec": "0x00100000",
                           "epc": "0x001000a0", "is_interrupt": False, "exception_code": 11}
    assert (rec["pc"], rec["priv"], rec["regs"], rec["csrs"], rec["mem_writes"]) == (
        "0x001000a0", "M", {}, {}, None)


def test_an_illegal_instruction_carries_its_word_as_tval():
    rec = _by_instr(_records("trap"), "0xc0001073")[0]
    assert rec["trap"]["cause"] == "0x00000002"
    assert rec["trap"]["tval"] == "0xc0001073"
    assert rec["trap"]["epc"] == rec["pc"] == "0x001000a4"
    assert rec["csrs"] == {}, "a refused CSR instruction writes nothing"


def test_mret_reports_no_csr_write():
    rets = _by_instr(_records("trap"), "0x30200073")
    assert len(rets) == 2
    assert all(r["csrs"] == {} and r["trap"] is None for r in rets)


def test_only_the_two_trapping_records_trap():
    recs = _records("trap")
    assert [r["pc"] for r in recs if r["trap"]] == ["0x001000a0", "0x001000a4"]
    assert [r["seq"] for r in recs] == list(range(len(recs)))


def _move(events, kind_index, by):
    ev = list(events)
    i = [n for n, e in enumerate(ev) if e["ev"] == "save"][kind_index]
    e = ev.pop(i)
    ev.insert(i + by, e)
    return ev


@pytest.mark.parametrize("by", [-1, 3], ids=["save-before-record", "save-3-events-late"])
def test_the_pairing_does_not_depend_on_a_cycle_offset(by):
    a = _asm()
    assert a.convert_events(_move(_events("trap"), 0, by)) == a.convert_events(_events("trap"))


def test_a_trap_whose_values_were_never_captured_is_refused():
    events = [e for e in _events("trap") if e["ev"] != "save"]
    with pytest.raises(ValueError, match="0x001000a0"):
        _asm().convert_events(events)


def test_a_save_event_for_another_pc_is_refused():
    events = _events("trap")
    next(e for e in events if e["ev"] == "save")["epc"] = "0x001000b0"
    with pytest.raises(ValueError, match="disagree"):
        _asm().convert_events(events)


def test_a_csr_with_no_committed_value_is_refused():
    events = _events("csr")
    next(e for e in events if e["ev"] == "csr")["value"] = None
    with pytest.raises(ValueError, match="0x340"):
        _asm().convert_events(events)


# -- interrupts --------------------------------------------------------------

def test_an_interrupt_is_a_record_in_the_191_shape():
    recs = _records("irq")
    k = next(n for n, r in enumerate(recs) if r["trap"])
    rec = recs[k]
    assert rec["trap"] == {"cause": "0x80000007", "epc": "0x001000b0",
                           "is_interrupt": True, "exception_code": 7}
    assert (rec["pc"], rec["instr"], rec["regs"], rec["csrs"], rec["mem_writes"]) == (
        "0x001000b0", "", {}, {}, None)
    assert recs[k - 1]["pc"] == "0x001000b0", "it follows the last instruction that retired"
    assert recs[k + 1]["pc"] == "0x0010001c", "and precedes the handler"


# -- stores ------------------------------------------------------------------

def test_a_store_is_reported_and_junk_mem_fields_are_not():
    events = _events("irq")
    recs = _records("irq")
    assert _by_instr(recs, "0x0062a423")[0]["mem_writes"] == [
        {"addr": "0x00030008", "size": 4, "data": "0x00000028"}]
    junk = [e for e in events if e["ev"] == "retire" and not e["mem_wmask"]
            and e["mem_addr"] != "0x00000000"]
    assert junk, "the fixture must hold non-stores with junk memory fields"
    junk_pcs = {e["pc"] for e in junk}
    assert all(r["mem_writes"] is None for r in recs if r["pc"] in junk_pcs and r["instr"])


@pytest.mark.parametrize("name", PROGRAMS)
def test_rvfi_and_the_text_trace_agree_on_what_both_report(name):
    """Two independent producers of the same run: sizes of sb and sh included."""
    trace = _load("t2c", IBEX / "trace_to_commitlog.py")
    text = trace.convert_file(str(IBEX / "fixtures" / f"{name}.ibex.log"))
    keys = ("pc", "instr", "regs", "mem_writes")
    assert [[r[k] for k in keys] for r in _records(name)] == [[r[k] for k in keys] for r in text]


# -- the log's shape ---------------------------------------------------------

def test_the_header_lists_the_optional_fields_and_the_log_validates():
    from AGENT_A.commitlog_validator import validate_records
    a = _asm()
    assert sorted(a.FIELDS_REPORTED) == ["csrs", "mem_writes", "priv", "regs", "trap"]
    for name in PROGRAMS + ("trap",):
        got = validate_records(a.declared_log(a.convert_events(_events(name))))
        assert got["valid"], (name, got["errors"][:3])


def test_the_tracer_connects_neither_rvfi_intr_nor_pc_wdata():
    code = re.sub(r"//.*", "", (IBEX / "rvfi" / "ava_rvfi_tracer.sv").read_text(encoding="utf-8"))
    assert "bind ibex_core" in code
    assert not re.search(r"\brvfi_(intr|pc_wdata)\b", code)


# -- the Spike side: the same csrs rule --------------------------------------

def test_spike_csrs_are_explicit_csr_instruction_writes_only():
    """csr_trap.log's mret logs c768_mstatus and c784_mstatush: implicit writes."""
    spike = _load("s2c", IBEX / "spike_to_commitlog.py")
    base = REPO_ROOT / "tests" / "fixtures" / "spike"
    recs = spike.convert((base / "csr_trap.log").read_text(encoding="utf-8"), base / "csr_trap.elf")
    assert _by_instr(recs, "0x30200073")[0]["csrs"] == {}
    assert _by_instr(recs, "0x34191073")[0]["csrs"] == {"mepc": "0x80000040"}
    assert _by_instr(recs, "0x30529073")[0]["csrs"] == {"mtvec": "0x80000070"}
    assert [r["csrs"] for r in recs if r["trap"]] == [{}]
    for r in recs:
        if r["csrs"]:
            word = int(r["instr"], 16)
            assert word & 0x7f == 0x73 and (word >> 12) & 7, r["pc"]


# -- an RTL interrupt: incomplete, never a pass ------------------------------

REASON = "interrupt_timing_not_modelled"


def _irq_pair():
    """The recorded RTL log, and an ISS log that agrees with it up to the
    interrupt and then, never interrupted, keeps spinning."""
    a = _asm()
    rtl = a.convert_events(_events("irq"))
    k = next(n for n, r in enumerate(rtl) if r["trap"])
    iss = [dict(copy.deepcopy(r), _src="iss") for r in rtl[:k]]
    iss += [dict(copy.deepcopy(iss[-1]), seq=k + n) for n in range(20)]
    return a.declared_log(rtl), a.declared_log(iss), k


def _both(rtl, iss, tmp_path, rtl_ended=None):
    cmp = _load("ibex_compare", IBEX / "compare.py")
    return (cmp.orchestrator(rtl, iss, tmp_path / "o", rtl_ended),
            cmp.agent_d(rtl, iss, tmp_path, rtl_ended=rtl_ended))


@pytest.mark.parametrize("declared", [False, True], ids=["no-declaration", "declared-halt"])
def test_an_rtl_interrupt_makes_both_comparators_incomplete(tmp_path, declared):
    rtl, iss, _ = _irq_pair()
    ended = {"reason": "halt_write", "addr": "0x00020008"} if declared else None
    o, a = _both(rtl, iss, tmp_path, ended)
    assert (o["verdict"], o["findings"]) == ("incomplete", []), o
    assert REASON in o["unobserved"]
    assert (a["exit"], a["n_mismatches"]) == (3, 0), a
    assert REASON in a["incomplete_reasons"]


def test_logs_that_agree_throughout_still_do_not_pass(tmp_path):
    rtl, _, _ = _irq_pair()
    o, a = _both(rtl, copy.deepcopy(rtl), tmp_path)
    assert o["verdict"] == "incomplete" and REASON in o["unobserved"]
    assert a["exit"] == 3 and REASON in a["incomplete_reasons"]


def test_a_divergence_before_the_interrupt_is_still_a_finding(tmp_path):
    rtl, iss, _ = _irq_pair()
    iss[1]["regs"] = {"x5": "0xdeadbeef"}
    o, a = _both(rtl, iss, tmp_path)
    assert o["verdict"] == "mismatch", o
    assert a["exit"] == 1, a


def test_an_iss_log_that_stops_before_the_interrupt_is_still_a_finding(tmp_path):
    rtl, iss, k = _irq_pair()
    o, a = _both(rtl, iss[:k - 2], tmp_path)
    assert o["verdict"] == "mismatch", o
    assert a["exit"] == 1, a


# -- run_ibex.sh -------------------------------------------------------------

def _bash():
    if os.name != "nt":
        return "bash"
    # A bare "bash" resolves to the WSL stub in System32 on Windows runners.
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if "system32" not in d.lower() and (Path(d) / "bash.exe").is_file():
            return str(Path(d) / "bash.exe")
    return r"C:\Program Files\Git\bin\bash.exe"


FAKE_SIM = """#!/usr/bin/env bash
echo "$@" > args.txt
echo 'text trace' > trace_core_00000000.log
cat "$EVENTS" > rvfi_events.jsonl
echo 'Terminating simulation by software request.'
"""


def _fake_tree(tmp_path):
    base = tmp_path / "work/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator"
    rvfi = tmp_path / "work/ibex_rvfi"
    for d in (base, rvfi, tmp_path / "out"):
        d.mkdir(parents=True)
    for d in (base, rvfi):
        sim = d / "Vibex_simple_system"
        sim.write_bytes(FAKE_SIM.encode())
        sim.chmod(sim.stat().st_mode | stat.S_IEXEC)
    os.utime(base / "Vibex_simple_system", (1, 1))
    for name in PROGRAMS:
        (tmp_path / "out" / f"{name}.elf").write_bytes(b"elf")


def _run_ibex(tmp_path, *args):
    env = dict(os.environ, OUT="out", EVENTS=(FIXTURES / "csr.events.jsonl").as_posix(),
               PYTHON=Path(sys.executable).as_posix())
    env.pop("PROGRAMS", None)
    return subprocess.run([_bash(), (IBEX / "run_ibex.sh").as_posix(), *args], cwd=tmp_path,
                          env=env, capture_output=True, text=True, timeout=120)


def test_the_text_trace_path_is_unchanged(tmp_path):
    _fake_tree(tmp_path)
    proc = _run_ibex(tmp_path)
    assert proc.returncode == 0, proc.stderr
    out = tmp_path / "out"
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [f"{n}{s}" for n in PROGRAMS for s in (".elf", ".ibex", ".ibex.log")])
    assert proc.stdout.splitlines() == [
        f"{n} ibex rc=0 trace_lines=1 halted=1" for n in PROGRAMS]
    for n in PROGRAMS:
        assert (out / f"{n}.ibex.log").read_bytes() == b"text trace\n"
        args = (out / f"{n}.ibex" / "args.txt").read_text(encoding="utf-8")
        assert args.startswith("--term-after-cycles=100000 --meminit=ram,")


def test_rvfi_writes_canonical_logs_and_leaves_the_text_path_alone(tmp_path):
    _fake_tree(tmp_path)
    out = tmp_path / "out"
    (out / "csr.ibex.log").write_bytes(b"round 2 output\n")
    proc = _run_ibex(tmp_path, "--rvfi")
    assert proc.returncode == 0, proc.stderr
    assert (out / "csr.ibex.log").read_bytes() == b"round 2 output\n"
    lines = (out / "csr.rvfi.jsonl").read_text(encoding="utf-8").splitlines()
    assert "_header" in json.loads(lines[0])
    assert [json.loads(x) for x in lines[1:]] == _records("csr")


def test_run_ibex_refuses_an_argument_it_does_not_know(tmp_path):
    _fake_tree(tmp_path)
    proc = _run_ibex(tmp_path, "--rfvi")
    assert proc.returncode != 0 and "--rfvi" in proc.stderr
    assert not list((tmp_path / "out").glob("*.log"))


# -- end to end --------------------------------------------------------------

def _missing_tools():
    venv = Path(os.environ.get("VENV", str(Path.home() / ".cache" / "ava-ibex-venv")))
    missing = []
    if not shutil.which("verilator"):
        missing.append("verilator")
    if not (shutil.which("fusesoc") or (venv / "bin" / "fusesoc").is_file()):
        missing.append("fusesoc")
    return missing


@pytest.mark.skipif(bool(_missing_tools()),
                    reason=f"not installed: {', '.join(_missing_tools())}")
def test_end_to_end_on_the_real_simulator(tmp_path):
    """Builds the tracer into simple_system if stale, runs two programs, and
    holds the result to the recorded fixtures' records."""
    build = REPO_ROOT / "work/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator"
    assert (build / "Vibex_simple_system").is_file(), "run validation/ibex/build_ibex.sh first"
    for name, src in (("csr", IBEX / "programs" / "csr.S"), ("trap", IBEX / "rvfi" / "trap.S")):
        subprocess.run(["riscv64-unknown-elf-gcc", "-march=rv32im_zicsr", "-mabi=ilp32",
                        "-nostdlib", "-static", "-I", str(IBEX / "programs"),
                        "-T", str(IBEX / "programs" / "link.ld"), str(src),
                        "-o", str(tmp_path / f"{name}.elf")], check=True, timeout=60)
    env = dict(os.environ, OUT=str(tmp_path), PROGRAMS="csr trap", PYTHON=sys.executable)
    proc = subprocess.run(["bash", str(IBEX / "run_ibex.sh"), "--rvfi"], cwd=REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for name in ("csr", "trap"):
        lines = (tmp_path / f"{name}.rvfi.jsonl").read_text(encoding="utf-8").splitlines()
        assert [json.loads(x) for x in lines[1:]] == _records(name), name
    traced = tmp_path / "csr.rvfi" / "trace_core_00000000.log"
    assert traced.read_bytes() == (IBEX / "fixtures" / "csr.ibex.log").read_bytes(), \
        "binding the recorder changed what the core did"
