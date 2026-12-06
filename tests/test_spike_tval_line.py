"""Spike's tval line is read into the trap record (#209).

The format is Spike's own, riscv-isa-sim riscv/processor.cc,
processor_t::take_trap, printed straight after the exception line and only when
the trap has a tval:

    if (t.has_tval())
       s << "core " << std::dec << std::setfill(' ') << std::setw(3) << id
         << ":           tval 0x" << std::hex << std::setfill('0') << std::setw(max_xlen / 4)
         << zext(t.get_tval(), max_xlen) << std::endl;

tests/fixtures/rvfi/trap.spike.log is a real run of validation/ibex/rvfi/trap.S
(see PROVENANCE.md there): an ecall, which prints no tval line, and an illegal
instruction, which prints one.

The illegal instruction comes straight after an mret.  riscv/insns/mret.h sets
MPP to U if U is implemented and to M if not, then logs mstatus.  So a logged
MPP of M says M is the only mode there is, and the next trap was taken from M.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

import AGENT_F.coverage_pipeline as cp
from AGENT_A import commitlog_validator as CV

REPO_ROOT = Path(__file__).resolve().parents[1]
IBEX = REPO_ROOT / "validation" / "ibex"
FIX = REPO_ROOT / "tests" / "fixtures" / "rvfi"
LOG_SHA256 = "8789bcfbd1929897d2c21692527ab2fafa5a6ff93397801e04d6f340e5028e37"

ECALL = "core   0: exception trap_machine_ecall, epc 0x001000a0"
ILLEGAL = "core   0: exception trap_illegal_instruction, epc 0x001000a4"
TVAL = "core   0:           tval 0xc0001073"
MRET = ("core   0: 3 0x001000cc (0x30200073) c768_mstatus 0x00001880 "
        "c784_mstatush 0x00000000 c1957_tcontrol 0x00000000")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S2C = _load("tval_spike_to_commitlog", IBEX / "spike_to_commitlog.py")


def _log():
    return (FIX / "trap.spike.log").read_text(encoding="utf-8")


def _traps(log):
    return [r for r in S2C.convert(log, FIX / "trap.elf") if r["trap"]]


def test_the_fixture_is_the_recorded_log():
    assert hashlib.sha256((FIX / "trap.spike.log").read_bytes()).hexdigest() == LOG_SHA256
    lines = _log().splitlines()
    i = lines.index(ILLEGAL)
    assert lines[i + 1] == TVAL
    assert lines[i - 2] == MRET
    assert sum(" tval " in line for line in lines) == 1


def test_the_real_log_has_no_unrecognised_line():
    assert cp.parse_spike_log(_log()).unclassified == []


def test_only_the_trap_spike_printed_a_tval_for_has_one():
    ecall, illegal = [e["trap"] for e in cp.parse_spike_log(_log()).entries if e["trap"]]
    assert illegal["tval"] == "0xc0001073"
    assert "tval" not in ecall


@pytest.mark.parametrize("digits", [8, 16])   # setw(max_xlen / 4): rv32, rv64
def test_both_xlen_widths_are_read(digits):
    value = "0x" + "c0001073".rjust(digits, "0")
    log = cp.parse_spike_log(f"{ILLEGAL}\ncore   0:           tval {value}\n")
    assert log.unclassified == []
    assert log.entries[0]["trap"]["tval"] == value


@pytest.mark.parametrize("before", [
    [],
    ["core   0: 3 0x001000a0 (0x00000013)"],
    ["core   0: exception interrupt #7, epc 0x001000a4"],   # an interrupt has no tval
    [ILLEGAL, TVAL],                                         # a second one
    [ILLEGAL, "core   0: >>>>  vec"],
])
def test_a_tval_line_not_straight_after_an_exception_is_not_dropped(before):
    log = cp.parse_spike_log("\n".join([*before, TVAL]) + "\n")
    assert log.unclassified == [TVAL]


@pytest.mark.parametrize("value", ["0x1073", "0xc00010730", "c0001073"])
def test_a_tval_of_another_shape_stays_unrecognised(value):
    line = f"core   0:           tval {value}"
    assert cp.parse_spike_log(f"{ILLEGAL}\n{line}\n").unclassified == [line]


def test_the_converter_writes_the_printed_tval_and_zero_without_one():
    ecall, illegal = _traps(_log())
    assert (ecall["trap"]["cause"], ecall["trap"]["tval"]) == ("0x0000000b", "0x00000000")
    assert (illegal["trap"]["cause"], illegal["trap"]["tval"]) == ("0x00000002", "0xc0001073")
    assert illegal["instr"] == "0xc0001073"
    rep = CV.validate_records(S2C.convert(_log(), FIX / "trap.elf"))
    assert rep["valid"] is True, rep


def test_a_trap_after_an_mret_that_leaves_mpp_at_m_was_taken_from_m():
    assert [t["priv"] for t in _traps(_log())] == ["M", "M"]


@pytest.mark.parametrize("mstatus", ["0x00000080", "0x00000880"])   # MPP = U, S
def test_a_trap_after_an_mret_with_another_mode_implemented_is_still_refused(mstatus):
    log = _log().replace(MRET, MRET.replace("0x00001880", mstatus))
    with pytest.raises(ValueError, match=r"epc 0x001000a4.*mret"):
        S2C.convert(log, FIX / "trap.elf")


def test_the_full_trap_program_gets_a_verdict_from_both_comparators():
    rvfi = _load("tval_rvfi", IBEX / "rvfi" / "rvfi_to_commitlog.py")
    compare = _load("tval_compare", IBEX / "compare.py")
    events = [json.loads(x) for x in
              (FIX / "trap.events.jsonl").read_text(encoding="utf-8").splitlines()]
    rtl = rvfi.declared_log(rvfi.convert_events(events))
    iss = S2C.declared_log(S2C.convert(_log(), FIX / "trap.elf"))
    res = compare.compare_pair(rtl, iss)
    orch, agd = res["orchestrator"], res["agent_d_raw"]
    assert (orch["verdict"], orch["findings"], orch["unobserved"]) == ("pass", [], [])
    assert (agd["exit"], agd["n_mismatches"]) == (0, 0), agd
