"""Schema 2.3.0: an interrupt record is a valid record.

An interrupt trap record (#191) has no instruction word (`instr: ""`), a cause
with the interrupt bit, an epc and no tvec: Spike's interrupt line gives none,
and in vectored mode mtvec's BASE would be the wrong one.  2.2.0 required tvec
on every trap and a non-empty instr, so such a log was invalid.

2.3.0 adds that one form.  An exception record still needs tvec and an
instruction word, and everything 2.2.0 accepted is still accepted.  A producer
writes 2.2.0 unless its log holds an interrupt record.

`ava_patched.first_interrupt` takes the interrupt bit's position from XLEN, not
from how many digits the cause happens to be written with.
"""
import asyncio
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import ava_patched
from AGENT_A.commitlog_header import MalformedLogError, split_log
from AGENT_A.commitlog_validator import validate_records
from AGENT_A.semantic_analyzer import validate_record

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from log_ending import ended  # noqa: E402
IBEX = REPO_ROOT / "validation" / "ibex"
RVFI_FIX = REPO_ROOT / "tests" / "fixtures" / "rvfi"
SCHEMA = json.loads((REPO_ROOT / "AGENT_A" / "commitlog.schema.json").read_text(encoding="utf-8"))
FIELDS = ["csrs", "mem_writes", "priv", "regs", "trap"]

INTERRUPT = {"cause": "0x80000007", "epc": "0x001000b0",
             "is_interrupt": True, "exception_code": 7}
EXCEPTION = {"cause": "0x0000000b", "tval": "0x00000000", "tvec": "0x00100000",
             "epc": "0x001000a0", "is_interrupt": False, "exception_code": 11}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod              # dataclasses look their module up here
    spec.loader.exec_module(mod)
    return mod


def _rvfi():
    return _load("irq_rvfi", IBEX / "rvfi" / "rvfi_to_commitlog.py")


def _rvfi_log(name):
    text = (RVFI_FIX / f"{name}.events.jsonl").read_text(encoding="utf-8")
    a = _rvfi()
    return a.declared_log(a.convert_events([json.loads(x) for x in text.splitlines()]))


def _rec(version="2.3.0", instr="", trap=INTERRUPT, **over):
    rec = {"schema_version": version, "hart": 0, "seq": 0, "pc": "0x001000b0",
           "instr": instr, "instr_width": 4, "priv": "M", "trap": copy.deepcopy(trap),
           "regs": {}, "csrs": {}, "mem_writes": None, "_src": "rtl"}
    rec.update(over)
    return rec


def _head(version="2.3.0"):
    return {"_header": {"schema_version": version, "fields_reported": list(FIELDS)}}


def _valid(rec, header=None):
    return validate_records([header or _head(rec["schema_version"]), rec])


# -- the schema ---------------------------------------------------------------

def test_the_schema_is_2_3_0():
    assert SCHEMA["$id"].endswith("/v2.3.0")
    assert SCHEMA["$defs"]["schema_version"]["enum"] == ["2.3.0", "2.2.0", "2.1.0"]


def test_an_interrupt_record_is_valid():
    rep = _valid(_rec())
    assert rep["valid"], rep["errors"]


def test_an_interrupt_record_is_valid_without_a_header():
    rep = validate_records([_rec()])
    assert rep["valid"], rep["errors"]


def test_the_recorded_rvfi_interrupt_log_is_valid():
    rep = validate_records(_rvfi_log("irq"))
    assert rep["valid"], rep["errors"][:3]


@pytest.mark.parametrize("rec", [
    _rec(version="2.2.0"),                                         # 2.2.0 has no such form
    _rec(trap=dict(INTERRUPT, tvec="0x00100000")),                 # never a tvec
    _rec(trap=dict(INTERRUPT, is_interrupt=False)),
    _rec(trap=None),                                               # no word and no trap
    _rec(trap=dict(EXCEPTION)),                                    # an exception with no word
    _rec(trap={"cause": "0x0000000b", "epc": "0x001000a0"}),       # no interrupt bit
    _rec(instr="0x00000073", trap=INTERRUPT),                      # a word: tvec needed
    _rec(instr="0x00000073", trap={k: v for k, v in EXCEPTION.items() if k != "tvec"}),
    _rec(instr="0x00000073", trap={k: v for k, v in EXCEPTION.items() if k != "tval"}),
], ids=["2.2.0", "with-tvec", "flag-false", "no-trap", "exception-no-instr",
        "cause-no-bit", "interrupt-with-instr", "exception-no-tvec", "exception-no-tval"])
def test_nothing_else_got_looser(rec):
    assert not _valid(rec)["valid"], rec


def test_a_record_with_no_trap_key_cannot_have_an_empty_instr():
    rec = _rec()
    del rec["trap"]
    assert not validate_records([rec])["valid"]


@pytest.mark.parametrize("version", ["2.2.0", "2.3.0"])
@pytest.mark.parametrize("trap", [EXCEPTION, dict(EXCEPTION, cause="0x80000007",
                                                  is_interrupt=True, exception_code=7)],
                         ids=["exception", "interrupt-on-an-instruction"])
def test_what_2_2_0_accepted_is_still_accepted(version, trap):
    rep = _valid(_rec(version=version, instr="0x00000073", trap=trap))
    assert rep["valid"], rep["errors"]


@pytest.mark.parametrize("header,record", [("2.2.0", "2.3.0"), ("2.3.0", "2.2.0")])
def test_a_declared_log_is_one_version_throughout(header, record):
    rec = _rec(version=record, instr="0x00000073", trap=EXCEPTION)
    assert not validate_records([_head(header), rec])["valid"]


# -- the readers --------------------------------------------------------------

def test_the_shared_header_reader_takes_2_3_0():
    records, fields = split_log([_head(), _rec()], "rtl")
    assert (len(records), fields) == (1, FIELDS)


@pytest.mark.parametrize("version", ["2.1.0", "2.4.0"])
def test_the_shared_header_reader_refuses_other_versions(version):
    with pytest.raises(MalformedLogError):
        split_log([_head(version), _rec()], "rtl")


def test_the_semantic_analyzer_takes_a_2_3_0_header():
    assert validate_record(_head(), 0) == []


def test_agent_d_takes_a_2_3_0_header(tmp_path):
    compare = _load("irq_compare", IBEX / "compare.py")
    log = ended([_head(), _rec(instr="0x00000073", trap=EXCEPTION)])    # then `j .` (#283)
    got = compare.agent_d(log, copy.deepcopy(log), tmp_path)
    assert got["exit"] == 0, got


def _run_iss_errors(tmp_path, log):
    run_iss = _load("irq_run_iss", REPO_ROOT / "AGENT_C" / "run_iss.py")
    path = tmp_path / "log.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in log), encoding="utf-8")
    return run_iss.validate_commitlog(path)


def test_run_iss_takes_an_interrupt_record_under_2_3_0(tmp_path):
    assert _run_iss_errors(tmp_path, [_head(), _rec(_src="iss")]) == []


@pytest.mark.parametrize("log", [
    [_head("2.2.0"), _rec(version="2.2.0")],
    [_head(), _rec(trap=EXCEPTION)],
    [_head(), _rec(version="2.2.0")],
], ids=["2.2.0", "exception-no-instr", "mixed-versions"])
def test_run_iss_still_refuses_an_empty_instr_elsewhere(tmp_path, log):
    assert _run_iss_errors(tmp_path, log) != []


# -- the producers ------------------------------------------------------------

@pytest.mark.parametrize("name", ["arith_branch", "csr", "loadstore", "muldiv", "trap", "irq"])
def test_the_rvfi_log_is_2_3_0_only_when_it_holds_an_interrupt(name):
    header, *records = _rvfi_log(name)
    want = "2.3.0" if name == "irq" else "2.2.0"
    assert header["_header"]["schema_version"] == want
    assert {r["schema_version"] for r in records} == {want}


# -- first_interrupt ----------------------------------------------------------

@pytest.mark.parametrize("cause,xlen,is_interrupt", [
    ("0x80000007", 32, True),
    ("0x0000000080000007", 32, True),     # zero-padded wider than XLEN
    ("0x8000000000000007", 64, True),
    ("0xb", 32, False),                   # unpadded ecall: top digit set, bit 31 clear
    ("0x8", 32, False),
    ("0x80000007", 64, False),            # bit 31 is not rv64's interrupt bit
    ("0x7", 32, False),
])
def test_the_interrupt_bit_comes_from_xlen(cause, xlen, is_interrupt):
    log = [{"instr": "", "trap": {"cause": cause}}]
    assert ava_patched.first_interrupt(log, xlen) == (0 if is_interrupt else None)
    agent_d = _load("irq_agent_d", REPO_ROOT / "AGENT_D" / "compare_commitlogs.py")
    assert agent_d._is_interrupt_record(log[0], xlen) is is_interrupt


@pytest.mark.parametrize("isa,incomplete", [("rv32im", True), ("rv64im", False)])
def test_the_orchestrator_takes_xlen_from_its_isa(tmp_path, isa, incomplete):
    log = [{"pc": "0x80000000", "instr": "0x00000013", "regs": {}},
           {"pc": "0x80000004", "instr": "", "regs": {}, "trap": {"cause": "0x80000007"}}]
    sim = ava_patched.SpikeISS(timeout=30, run_dir=tmp_path, isa=isa)
    got = asyncio.run(sim._compare_results(
        {"commit_log": copy.deepcopy(log), "instructions": 2},
        {"commit_log": copy.deepcopy(log), "instructions": 2}))
    assert (ava_patched.INTERRUPT_NOT_MODELLED in got.get("unobserved", [])) is incomplete
