"""A Spike interrupt line is parsed into a trap record, never dropped (#191).

Spike names an interrupt outside `trap_*`, so the parser used to classify its
line "unknown", and `parse_spike_commit_log` dropped every unknown line.  The
interrupt then left no trace in the entries the comparators read.

The line format is taken from real runs, not from memory.  Spike 1.1.1-dev
(`/usr/local/bin/spike`, the build that recorded tests/fixtures/spike/), on a
bare-metal program that sets mtvec (direct mode), enables MSIE in mie, raises
the CLINT msip at 0x02000000 and then sets mstatus.MIE.  Built with
`-T AGENT_C/link.ld` and run as `spike --isa=<isa> --log-commits -l <elf>`:

  --isa=rv32im (log sha256 6cc67bf8ba7d03ad61177b639f920ce26dd0e1cbfbea02754a2d3f2835118736):
    core   0: 3 0x80000024 (0x30032073) c768_mstatus 0x00000008
    core   0: exception interrupt #3, epc 0x80000028
    core   0: >>>>  trap_handler
    core   0: 0x8000005c (0x342024f3) csrr    s1, mcause
    core   0: 3 0x8000005c (0x342024f3) x9  0x80000003

  --isa=rv64im:
    core   0: exception interrupt #3, epc 0x0000000080000028
    core   0: 3 0x0000000080000060 (0x342024f3) x9  0x8000000000000003

So the line is `exception interrupt #<code>, epc <pc>`.  The code is the
interrupt's cause without the interrupt bit.  The handler reads mcause back as
the interrupt bit (bit XLEN-1) OR'd with that code.  epc is printed at XLEN/4
hex digits, so the line itself says which bit that is.  No disassembly line
for the epc comes before the interrupt: the instruction there has not
executed, so the record carries no instruction word.

The interrupt line spliced into csr_trap.log below is that real line with the
epc changed to a PC in that program.
"""
import asyncio
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import AGENT_F.coverage_pipeline as cp  # noqa: E402
import ava_patched  # noqa: E402
from ava_patched import AVA, SpikeISS  # noqa: E402

FIX = REPO_ROOT / "tests" / "fixtures" / "spike"
IBEX_FIX = REPO_ROOT / "validation" / "ibex" / "fixtures"
CSR_LOG = FIX / "csr_trap.log"
CSR_ELF = FIX / "csr_trap.elf"

#: verbatim from the runs in the module docstring
REAL_RV32 = "core   0: exception interrupt #3, epc 0x80000028"
REAL_RV64 = "core   0: exception interrupt #3, epc 0x0000000080000028"

#: csr_trap.log line 40, the commit before the ecall (whose epc is 0x8000003c)
ANCHOR = "core   0: 3 0x80000038 (0x00000493) x9  0x00000000"
#: an interrupt taken before the ecall, in the real line's format
IRQ = "core   0: exception interrupt #7, epc 0x8000003c"


def _real():
    return CSR_LOG.read_text(encoding="utf-8")


def _spliced(line=IRQ):
    real = _real()
    assert real.count(ANCHOR + "\n") == 1
    return real.replace(ANCHOR + "\n", ANCHOR + "\n" + line + "\n")


def _irq_index(entries):
    """Where the spliced record must be: straight after the 0x80000038 commit."""
    return next(i for i, e in enumerate(entries) if e["pc"] == "0x80000038") + 1


# ── the real line is recognised ─────────────────────────────────────────────

@pytest.mark.parametrize("line", [REAL_RV32, REAL_RV64])
def test_a_real_spike_interrupt_line_is_not_unknown(line):
    assert cp.classify_spike_line(line) != "unknown", line
    assert cp.parse_spike_log(line).unclassified == []


@pytest.mark.parametrize("line,epc,cause", [
    (REAL_RV32, "0x80000028", "0x80000003"),
    (REAL_RV64, "0x0000000080000028", "0x8000000000000003"),
])
def test_a_real_interrupt_line_is_a_trap_record_with_the_interrupt_bit(line, epc, cause):
    """cause is what the handler read back from mcause in the same run."""
    [e] = cp.parse_spike_commit_log(line)
    assert e["pc"] == epc
    assert e["instr"] == "", "the instruction at epc has not executed"
    assert (e["regs"], e["csrs"], e["mem"]) == ({}, {}, [])
    t = e["trap"]
    assert t["is_interrupt"] is True
    assert t["cause"] == cause
    assert t["epc"] == epc
    assert t["exception_code"] == 3


@pytest.mark.parametrize("digits", [7, 9, 12, 15, 17])
def test_an_epc_of_neither_width_is_refused_not_given_a_guessed_xlen(digits):
    """XLEN is read from the epc width, and only the two widths Spike was seen
    to print (8 for rv32, 16 for rv64) say which.  Any other width is refused,
    naming the line; no record is made with a guessed interrupt bit."""
    line = f"core   0: exception interrupt #3, epc 0x{'8'.ljust(digits, '0')}"
    assert cp.classify_spike_line(line) == "unknown"
    log = cp.parse_spike_log(line)
    assert (log.entries, log.unclassified) == ([], [line])
    with pytest.raises(ValueError) as exc:
        cp.parse_spike_commit_log(line)
    assert line in str(exc.value)


# ── never dropped: parse_spike_commit_log and the orchestrator ──────────────

def test_parse_spike_commit_log_keeps_an_interrupt_in_csr_trap():
    real = cp.parse_spike_commit_log(_real())
    got = cp.parse_spike_commit_log(_spliced())
    assert len(got) == len(real) + 1, "the interrupt line was dropped"
    i = _irq_index(real)
    assert got[:i] + got[i + 1:] == real, "only the interrupt record may be new"
    assert got[i]["pc"] == "0x8000003c"
    assert got[i]["trap"]["cause"] == "0x80000007"
    assert got[i]["trap"]["is_interrupt"] is True


@pytest.mark.parametrize("mtvec", ["0x80000070", "0x80000071"])   # direct, vectored
def test_a_parsed_interrupt_gets_no_tvec_while_the_exception_does(mtvec):
    """#177 PR 4 rule: an interrupt entry gets no tvec, never BASE."""
    text = _spliced().replace("c773_mtvec 0x80000070", f"c773_mtvec {mtvec}")
    entries = cp.with_trap_vectors(cp.parse_spike_commit_log(text))
    traps = [e["trap"] for e in entries if e["trap"]]
    assert [t["is_interrupt"] for t in traps] == [True, False]
    assert "tvec" not in traps[0]
    assert traps[1]["tvec"] == "0x80000070"


def _run_orchestrator(text):
    """A full run whose Spike prints `text` (only the process is replaced; CI
    has no Spike).  Returns (status, incomplete labels, the ISS commit log the
    comparison was handed)."""
    seen = {}

    async def _rtl(self, tb_suite, semantic_map):
        return {"cycles": 10, "instructions": 1, "coverage_data": {}, "state_snapshots": [],
                "performance": {"ipc": 0.1, "branch_predictions": 0, "branch_correct": 0},
                "commit_log": [{"pc": "0x80000000", "instr": "0x00000297"}], "seed": 1}

    async def _process(self, cmd, cwd, timeout_msg, launch_msg):
        return types.SimpleNamespace(returncode=0), b"", text.encode("utf-8")

    compare = SpikeISS._compare_results

    async def _compare(self, rtl_results, iss_results):
        seen["iss"] = list(iss_results.get("commit_log", []))
        return await compare(self, rtl_results, iss_results)

    original = AVA._generate_tb_suite

    async def _tb_suite(self, *args, **kwargs):
        suite = await original(self, *args, **kwargs)
        suite["elf_path"] = str(CSR_ELF)
        self.spike_iss.spike_binary = sys.executable    # "installed": the process is replaced
        return suite

    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(SpikeISS, "_simulate_rtl", _rtl)
        mp.setattr(SpikeISS, "_run_simulator", _process)
        mp.setattr(SpikeISS, "_compare_results", _compare)
        mp.setattr(AVA, "_generate_tb_suite", _tb_suite)
        import tempfile
        with tempfile.TemporaryDirectory() as runs:
            ava = AVA(enable_llm=False, timeout=60, target_coverage=90.0,
                      run_base_dir=runs, enable_database=False)
            result = asyncio.run(ava.generate_suite(
                rtl_spec="module riscv_core(input wire clk, input wire rst);\n"
                         "  reg [31:0] fetch_pc;\nendmodule\n",
                microarch="in_order", seed=42, save_results=False))
    finally:
        mp.undo()
    incomplete = result["extended_reports"][ava_patched.VERDICT_KEY].get("incomplete", [])
    return result["status"], incomplete, seen["iss"]


def test_the_orchestrator_compares_the_interrupt_record():
    """On main the orchestrator did not drop the line silently: it reported
    `iss_log:unclassified_lines_1` (incomplete) and compared a log without
    the interrupt.  Now the interrupt is a record in the log it compares."""
    _, _, real_iss = _run_orchestrator(_real())
    _, incomplete, iss = _run_orchestrator(_spliced())
    assert len(iss) == len(real_iss) + 1, "the interrupt never reached the comparison"
    irq = [e for e in iss if e["trap"] and e["trap"].get("is_interrupt")]
    assert [(e["pc"], e["trap"]["cause"]) for e in irq] == [("0x8000003c", "0x80000007")]
    assert not any(label.startswith("iss_log:unclassified") for label in incomplete), incomplete


# ── what does not change ─────────────────────────────────────────────────────

#: sha256 of json.dumps(parse_spike_commit_log(log), sort_keys=True), and the
#: entry count, taken on main at 8b331e5, before #191.
REAL_FIXTURE_ENTRIES = {
    "tests/fixtures/spike/csr_trap.log":
        ("204e196a22d5ebd6e5746ef0dbd01e3e0199de76a323e8e70e053def06639417", 5021),
    "tests/fixtures/spike/rv32im_smoke.log":
        ("1fa420cbcb0758bc8b53206f75a124d76176824eebdba0890b20ac84cedcbd25", 5000),
    "validation/ibex/fixtures/arith_branch.spike.log":
        ("fb13e9195af974114173635475558da92624b780b3b53e483a38b8e86864ce4d", 5000),
    "validation/ibex/fixtures/csr.spike.log":
        ("55884d381bd4011eccadbc629e502c7d0affeb0d9bd3c26e479ccde1abbc6714", 5000),
    "validation/ibex/fixtures/loadstore.spike.log":
        ("c78b769e88fd04870281dd910aeaf313a55a97867d4871a52dedab7f72064535", 5000),
    "validation/ibex/fixtures/muldiv.spike.log":
        ("29edeffe03b5b5cdceb663d474a393c4375756f0aab2b2a3a6e775e8c6074922", 5000),
}


def test_the_pin_list_is_every_real_spike_log():
    found = sorted([p.relative_to(REPO_ROOT).as_posix() for p in FIX.glob("*.log")]
                   + [p.relative_to(REPO_ROOT).as_posix() for p in IBEX_FIX.glob("*.spike.log")])
    assert found == sorted(REAL_FIXTURE_ENTRIES)


@pytest.mark.parametrize("rel", sorted(REAL_FIXTURE_ENTRIES))
def test_a_real_fixture_parses_exactly_as_before(rel):
    digest, n = REAL_FIXTURE_ENTRIES[rel]
    entries = cp.parse_spike_commit_log((REPO_ROOT / rel).read_text(encoding="utf-8"))
    assert len(entries) == n
    assert hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest() == digest


#: Lines that are not a Spike interrupt in the recorded format.  On main
#: parse_spike_log kept each in `unclassified` and the orchestrator reported it
#: (incomplete); parse_spike_commit_log dropped it silently.
NOT_INTERRUPTS = [
    "core   0: exception trap_made_up_name, epc 0x8000003c",     # unknown trap name
    "core   0: exception interrupt #7, epc 0x8000003",          # epc neither 32- nor 64-bit wide
    "core   0: exception interrupt 7, epc 0x8000003c",          # no '#'
    "core   0: interrupt #7, epc 0x8000003c",                   # no 'exception'
    ANCHOR + " v1 0x00000000",                                  # a commit line with a token too many
]


@pytest.mark.parametrize("line", NOT_INTERRUPTS)
def test_a_line_that_is_not_an_interrupt_stays_unclassified(line):
    assert cp.classify_spike_line(line) == "unknown"
    log = cp.parse_spike_log(_spliced(line))
    assert log.unclassified == [line]
    assert log.entries == cp.parse_spike_log(_real()).entries


@pytest.mark.parametrize("line", NOT_INTERRUPTS)
def test_parse_spike_commit_log_refuses_a_line_it_cannot_read(line):
    """Tightened: it used to drop the line without a word."""
    with pytest.raises(ValueError) as exc:
        cp.parse_spike_commit_log(_spliced(line))
    assert line in str(exc.value)


def test_the_orchestrator_still_reports_a_line_it_cannot_read():
    status, incomplete, _ = _run_orchestrator(_spliced(NOT_INTERRUPTS[0]))
    assert "iss_log:unclassified_lines_1" in incomplete, incomplete
    assert status in ("incomplete", "failed"), status


def test_the_ibex_converter_still_refuses_an_interrupt():
    """Its trap records need a tvec, which an interrupt does not get."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "irq_spike_to_commitlog", REPO_ROOT / "validation" / "ibex" / "spike_to_commitlog.py")
    s2c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s2c)
    with pytest.raises(ValueError) as exc:
        s2c.convert(_spliced(), CSR_ELF)
    msg = str(exc.value)
    assert "interrupt" in msg and "0x8000003c" in msg, msg
