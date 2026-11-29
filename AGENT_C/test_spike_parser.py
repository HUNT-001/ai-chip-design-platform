#!/usr/bin/env python3
"""
tests/test_spike_parser.py
==========================
Unit tests for sim/spike_parser.py — AVA schema v2.1.0.

All field names use the v2.1.0 wire names:
  src (not source), regs (not reg_writes), csrs (not csr_writes), mem (not mem_access)
regs and csrs are name-keyed dicts, e.g. regs={"x5": "0x..."}, csrs={"mstatus": "0x..."}.

Run: python tests/test_spike_parser.py
"""
from __future__ import annotations
import json, re, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "sim"))
from spike_parser import (detect_format, parse_spike_log,
                          parse_spike_log_streaming, _reg_idx, _hex,
                          SCHEMA_VERSION)

# ── Synthetic Spike log samples ──────────────────────────────────────────────

FMT_A = """\
core   0: 0x80000000 (0x00000297) auipc   t0, 0x0
core   0: 0x80000004 (0x02028593) addi    a1, t0, 32
core   0: 0x80000008 (0x00002223) sw      zero, 4(zero)
core   0: 0x8000000c (0x30200073) mret
"""

FMT_B_BASIC = """\
core   0: 3 0x80000000 (0x00000297) x5  0x80000000
core   0: 3 0x80000004 (0x02028593) x11 0x80000020
core   0: 3 0x80000008 (0x00002223) mem 0x00000004 0x00000000
core   0: 3 0x8000000c (0x30200073) x0  0x00000000
"""

FMT_B_DISASM_THEN_WB = """\
core   0: 3 0x80000000 (0x00000297) auipc   t0, 0x0
core   0: 3 0x80000000 (0x00000297) x5  0x80000000
core   0: 3 0x80000004 (0x02028593) addi    a1, t0, 32
core   0: 3 0x80000004 (0x02028593) x11 0x80000020
"""

FMT_B_CSR = """\
core   0: 3 0x80000100 (0x30200073) csrr    t0, mstatus
core   0: 3 0x80000100 (0x30200073) csr 0x300 0x00001800
core   0: 3 0x80000104 (0x00028513) mv      a0, t0
core   0: 3 0x80000104 (0x00028513) x10 0x00001800
"""

FMT_B_TRAP = """\
core   0: 3 0x80000200 (0x00002003) lw      zero, 0(zero)
core   0: exception load_access_fault, epc 0x80000200
core   0: 3 0x80000204 (0x00000013) nop
"""

FMT_B_INLINE_WB = """\
core   0: 3 0x80000000 (0x00000297) auipc   t0, 0x0 x5 0x80000000
core   0: 3 0x80000004 (0x02028593) addi    a1, t0, 32 x11 0x80000020
"""

FMT_B_MIXED_PRIV = """\
core   0: 3 0x80000000 (0x00000013) nop
core   0: 0 0x00000100 (0x00000013) nop
core   0: 1 0x00001000 (0x00000013) nop
"""


def _parse(text, fmt=None):
    return parse_spike_log(text, source="iss", fmt=fmt)


# ── Helpers ───────────────────────────────────────────────────────────────────

class TestHelpers(unittest.TestCase):
    def test_hex_basic(self):   self.assertEqual(_hex(0x80000000, 8), "0x80000000")
    def test_hex_zero(self):    self.assertEqual(_hex(0, 8), "0x00000000")
    def test_reg_numeric(self): self.assertEqual(_reg_idx("x5"), 5)
    def test_reg_abi(self):     self.assertEqual(_reg_idx("t0"), 5)
    def test_reg_a0(self):      self.assertEqual(_reg_idx("a0"), 10)
    def test_reg_s11(self):     self.assertEqual(_reg_idx("s11"), 27)
    def test_reg_invalid(self): self.assertIsNone(_reg_idx("pc"))
    def test_schema_version(self): self.assertEqual(SCHEMA_VERSION, "2.1.0")


# ── Schema v2.0.0 mandatory fields ───────────────────────────────────────────

class TestSchemaV2Mandatory(unittest.TestCase):
    """Every record must carry the new mandatory v2.1.0 fields."""

    REQUIRED = {"schema_version", "seq", "pc", "instr", "src", "hart", "fpregs"}

    def _assert_v2(self, text, fmt=None):
        for i, r in enumerate(_parse(text, fmt=fmt)):
            missing = self.REQUIRED - r.keys()
            self.assertFalse(missing, f"Record {i} missing: {missing}")
            self.assertEqual(r["schema_version"], "2.1.0",
                             f"Record {i} wrong schema_version")
            self.assertEqual(r["src"], "iss", f"Record {i} wrong src")
            self.assertEqual(r["hart"], 0, f"Record {i} wrong hart")
            self.assertIsNone(r["fpregs"], f"Record {i} fpregs not None")

    def test_fmt_a(self):           self._assert_v2(FMT_A, "A")
    def test_fmt_b_basic(self):     self._assert_v2(FMT_B_BASIC, "B")
    def test_fmt_b_csr(self):       self._assert_v2(FMT_B_CSR, "B")
    def test_fmt_b_trap(self):      self._assert_v2(FMT_B_TRAP, "B")
    def test_fmt_b_inline(self):    self._assert_v2(FMT_B_INLINE_WB, "B")
    def test_auto_detect(self):     self._assert_v2(FMT_B_BASIC)


# ── src field (renamed from 'source') ────────────────────────────────────────

class TestSrcField(unittest.TestCase):
    def test_src_present(self):
        r = _parse(FMT_B_BASIC, "B")[0]
        self.assertIn("src", r)
        self.assertEqual(r["src"], "iss")

    def test_source_absent(self):
        """Old 'source' key must NOT appear in output."""
        r = _parse(FMT_B_BASIC, "B")[0]
        self.assertNotIn("source", r, "'source' key should not exist in v2.1.0 output")

    def test_src_custom_value(self):
        records = parse_spike_log(FMT_B_BASIC, source="rtl", fmt="B")
        self.assertEqual(records[0]["src"], "rtl")


# ── regs field (renamed from 'reg_writes', values preserved) ─────────────────

class TestRegsField(unittest.TestCase):
    def test_regs_key_present(self):
        r = _parse(FMT_B_BASIC, "B")[0]   # auipc → x5=0x80000000
        self.assertIn("regs", r)

    def test_reg_writes_absent(self):
        """Old 'reg_writes' key must NOT appear."""
        r = _parse(FMT_B_BASIC, "B")[0]
        self.assertNotIn("reg_writes", r, "'reg_writes' must not exist in v2.1.0")

    def test_regs_preserves_values(self):
        """Values must NOT be dropped — Agent D needs them for reg mismatch detection."""
        r = _parse(FMT_B_BASIC, "B")[0]
        regs = r["regs"]                              # v2.1.0: name-keyed dict
        self.assertEqual(len(regs), 1)
        self.assertEqual(regs["x5"], "0x80000000",
                         "reg value must be preserved (not dropped to index-only)")

    def test_regs_structure(self):
        """regs must be a dict of {name: value_str}, e.g. {"x5": "0x..."}."""
        for r in _parse(FMT_B_BASIC, "B"):
            regs = r.get("regs", {})
            self.assertIsInstance(regs, dict)
            for name, value in regs.items():
                self.assertRegex(name, r"^x\d+$")
                self.assertIsInstance(value, str)

    def test_x0_suppressed(self):
        """x0 writes must not appear in regs (x0 is always 0)."""
        for r in _parse(FMT_B_BASIC, "B"):
            self.assertNotIn("x0", r.get("regs", {}))

    def test_fmt_a_no_regs(self):
        """FORMAT A has no writeback data — regs must be absent."""
        for r in _parse(FMT_A, "A"):
            self.assertNotIn("regs", r)


# ── csrs field (renamed from 'csr_writes') ───────────────────────────────────

class TestCsrsField(unittest.TestCase):
    def test_csrs_key_present(self):
        r = _parse(FMT_B_CSR, "B")[0]
        self.assertIn("csrs", r)

    def test_csr_writes_absent(self):
        r = _parse(FMT_B_CSR, "B")[0]
        self.assertNotIn("csr_writes", r, "'csr_writes' must not exist in v2.1.0")

    def test_csrs_values_preserved(self):
        csrs = _parse(FMT_B_CSR, "B")[0]["csrs"]     # v2.1.0: name-keyed dict
        self.assertEqual(len(csrs), 1)
        self.assertEqual(csrs["mstatus"], "0x00001800")


# ── mem field (renamed from 'mem_access') ────────────────────────────────────

class TestMemField(unittest.TestCase):
    def test_mem_key_present(self):
        r = _parse(FMT_B_BASIC, "B")[2]   # sw → mem
        self.assertIn("mem", r)

    def test_mem_access_absent(self):
        r = _parse(FMT_B_BASIC, "B")[2]
        self.assertNotIn("mem_access", r, "'mem_access' must not exist in v2.0.0")

    def test_mem_addr(self):
        m = _parse(FMT_B_BASIC, "B")[2]["mem"]
        self.assertEqual(m["addr"], "0x00000004")

    # ── regression tests for #2 ───────────────────────────────────────────────
    # `mem.type` was hardcoded to "load" for every FORMAT B memory access, so
    # every store in every commit log was mislabelled.  The fixture below was
    # already in this file and already annotated "# sw -> mem"; only the
    # assertion was missing, which is why CI stayed green.
    def test_store_is_labelled_store(self):
        r = _parse(FMT_B_BASIC, "B")[2]          # sw, encoding 0x00002223
        self.assertEqual(r["mem"]["type"], "store")

    def test_mem_type_never_contradicts_mem_order_tag(self):
        """The invariant, not just the instance.

        Both fields describe the same fact and were inferred independently,
        which is how they drifted.  Asserting they agree catches the whole
        class -- including any future third inference site -- rather than this
        one mislabelled fixture.
        """
        _COMPATIBLE = {
            "STORE":   {"store"},
            "LOAD":    {"load"},
            "AMO":     {"amo"},
            "ACQUIRE": {"amo", "load"},
            "RELEASE": {"amo", "store"},
        }
        for fixture, fmt in ((FMT_B_BASIC, "B"), (FMT_B_DISASM_THEN_WB, "B"),
                             (FMT_A, "A")):
            for rec in _parse(fixture, fmt):
                mem = rec.get("mem")
                tag = rec.get("mem_order_tag")
                if mem is None or tag not in _COMPATIBLE:
                    continue
                self.assertIn(
                    mem["type"], _COMPATIBLE[tag],
                    f"mem.type={mem['type']!r} contradicts "
                    f"mem_order_tag={tag!r} on pc={rec.get('pc')}")

    def test_streaming_and_batch_agree(self):
        """The two parse entry points must not diverge.

        `mem.type` is resolved in a post-pass that exists separately in
        parse_spike_log() and parse_spike_log_streaming().  Nothing else in this
        suite exercises the streaming path, so a fix applied to one and not the
        other would leave every store mislabelled for precisely the large runs
        that use streaming -- and CI would stay green.
        """
        for fixture, fmt in ((FMT_B_BASIC, "B"), (FMT_A, "A")):
            batch = parse_spike_log(fixture, source="iss", fmt=fmt)
            stream = list(parse_spike_log_streaming(fixture, source="iss",
                                                    fmt=fmt))
            self.assertEqual(batch, stream)


# ── FORMAT A ──────────────────────────────────────────────────────────────────

class TestFormatA(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_A, fmt="A")
    def test_count(self):   self.assertEqual(len(self.R), 4)
    def test_seq(self):     [self.assertEqual(r["seq"], i) for i, r in enumerate(self.R)]
    def test_pc(self):      self.assertEqual(self.R[0]["pc"], "0x80000000")
    def test_instr(self):   self.assertEqual(self.R[0]["instr"], "0x00000297")
    def test_disasm(self):  self.assertIn("auipc", self.R[0].get("disasm", ""))


# ── FORMAT B basic ────────────────────────────────────────────────────────────

class TestFormatBBasic(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_B_BASIC, fmt="B")
    def test_count(self):   self.assertEqual(len(self.R), 4)
    def test_priv_m(self):  [self.assertEqual(r.get("priv"), "M") for r in self.R]

    def test_x5_reg(self):
        rgs = self.R[0]["regs"]
        self.assertEqual(rgs["x5"], "0x80000000")

    def test_a1_reg(self):
        self.assertIn("x11", self.R[1]["regs"])

    def test_mem_present(self):
        self.assertIn("mem", self.R[2])
        self.assertEqual(self.R[2]["mem"]["addr"], "0x00000004")


# ── FORMAT B disasm-then-wb ───────────────────────────────────────────────────

class TestFormatBDisasmThenWB(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_B_DISASM_THEN_WB, fmt="B")
    def test_count(self):  self.assertEqual(len(self.R), 2)
    def test_disasm(self): self.assertIn("auipc", self.R[0].get("disasm", ""))
    def test_regs(self):   self.assertIn("x5", self.R[0]["regs"])


# ── FORMAT B CSR ──────────────────────────────────────────────────────────────

class TestFormatBCSR(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_B_CSR, fmt="B")
    def test_count(self): self.assertEqual(len(self.R), 2)
    def test_csrs(self):
        csrs = self.R[0]["csrs"]
        self.assertEqual(csrs["mstatus"], "0x00001800")


# ── FORMAT B trap ─────────────────────────────────────────────────────────────

class TestFormatBTrap(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_B_TRAP, fmt="B")
    def test_count(self): self.assertEqual(len(self.R), 2)
    def test_trap(self):
        t = self.R[0]["trap"]
        self.assertEqual(t["cause"], "0x00000005")
        self.assertFalse(t["is_interrupt"])
    def test_nop_no_trap(self): self.assertNotIn("trap", self.R[1])


# ── FORMAT B inline writeback ─────────────────────────────────────────────────

class TestFormatBInline(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_B_INLINE_WB, fmt="B")
    def test_count(self): self.assertEqual(len(self.R), 2)
    def test_disasm_clean(self):
        self.assertIn("auipc", self.R[0].get("disasm", ""))
        self.assertNotIn("0x80000000", self.R[0].get("disasm", ""))
    def test_regs(self): self.assertIn("x5", self.R[0]["regs"])


# ── Privilege decode ──────────────────────────────────────────────────────────

class TestPrivDecode(unittest.TestCase):
    def setUp(self): self.R = _parse(FMT_B_MIXED_PRIV, fmt="B")
    def test_machine(self):    self.assertEqual(self.R[0]["priv"], "M")
    def test_user(self):       self.assertEqual(self.R[1]["priv"], "U")
    def test_supervisor(self): self.assertEqual(self.R[2]["priv"], "S")


# ── Edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases(unittest.TestCase):
    def test_empty(self):       self.assertEqual(_parse("", "B"), [])
    def test_whitespace(self):  self.assertEqual(_parse("\n\n", "B"), [])
    def test_noise_ignored(self):
        R = _parse("bbl loader\ncore   0: 3 0x80000000 (0x00000013) x0 0x0\nDone\n", "B")
        self.assertEqual(len(R), 1)
    def test_jsonl_roundtrip(self):
        for r in _parse(FMT_B_BASIC, "B"):
            self.assertEqual(json.loads(json.dumps(r))["seq"], r["seq"])
    def test_auto_detect(self):
        self.assertEqual(len(_parse(FMT_B_BASIC)), len(_parse(FMT_B_BASIC, "B")))


# ── Full schema conformance ───────────────────────────────────────────────────

class TestFullSchemaConformance(unittest.TestCase):
    PC_RE    = re.compile(r"^0x[0-9a-fA-F]{1,16}$")
    INSTR_RE = re.compile(r"^0x[0-9a-fA-F]{4,8}$")
    REQUIRED = {"schema_version", "seq", "pc", "instr", "src", "hart", "fpregs"}

    def _check(self, text, fmt=None):
        for i, r in enumerate(_parse(text, fmt=fmt)):
            missing = self.REQUIRED - r.keys()
            self.assertFalse(missing, f"rec {i} missing {missing}")
            self.assertRegex(r["pc"],    self.PC_RE)
            self.assertRegex(r["instr"], self.INSTR_RE)
            self.assertIn(r["src"], ("rtl","iss","formal"))
            self.assertEqual(r["seq"], i)
            self.assertEqual(r["schema_version"], "2.1.0")
            self.assertNotIn("source",     r, "old key 'source' leaked")
            self.assertNotIn("reg_writes", r, "old key 'reg_writes' leaked")
            self.assertNotIn("csr_writes", r, "old key 'csr_writes' leaked")
            self.assertNotIn("mem_access", r, "old key 'mem_access' leaked")

    def test_fmt_a(self):           self._check(FMT_A, "A")
    def test_fmt_b_basic(self):     self._check(FMT_B_BASIC, "B")
    def test_fmt_b_csr(self):       self._check(FMT_B_CSR, "B")
    def test_fmt_b_trap(self):      self._check(FMT_B_TRAP, "B")
    def test_fmt_b_inline(self):    self._check(FMT_B_INLINE_WB, "B")
    def test_auto_detect(self):     self._check(FMT_B_BASIC)


# ── #197: run_iss on real Spike logs ─────────────────────────────────────────
#
# Everything above runs on hand-written snippets in the shape the parser
# expects.  These run run_iss itself, both entry points, on the committed Spike
# fixtures (tests/fixtures/spike/, recorded with --log-commits -l, see
# PROVENANCE.md).  Spike is not needed: probe_spike and run_spike_process are
# replaced so that "Spike" prints the fixture log and exits 0, which is what
# the real one did when the fixture was recorded.  So these run on every CI
# leg, Windows included, and never skip.
#
# Expected values come from the schema (AGENT_A/commitlog.schema.json, checked
# by AGENT_A/commitlog_validator.py), from the fixture log itself, and from
# validation/ibex/spike_to_commitlog.convert, the converter the comparators
# are already tested against.  Never from AGENT_C's own parser.

import os
import subprocess

import pytest

_REPO = Path(__file__).resolve().parents[1]
_FIXTURES = _REPO / "tests" / "fixtures" / "spike"
_SPIKE_FIXTURES = ("csr_trap", "rv32im_smoke")
#: The fields the comparators read, and so the ones that must agree.
_COMPARED = ("pc", "instr", "regs", "mem_writes", "trap", "priv")


def _load(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines()
            if l.strip()]


def _reference(name):
    ibex = str(_REPO / "validation" / "ibex")
    sys.path.insert(0, ibex)
    try:
        import spike_to_commitlog as S
    finally:
        sys.path.remove(ibex)
    log = (_FIXTURES / f"{name}.log").read_text(encoding="utf-8")
    return S.convert(log, _FIXTURES / f"{name}.elf")


def _fake_spike(monkeypatch, run_iss, name):
    log = (_FIXTURES / f"{name}.log").read_text(encoding="utf-8")
    monkeypatch.setattr(run_iss, "probe_spike", lambda spike_bin: {
        "found": True, "version": "Spike RISC-V ISA Simulator 1.1.1-dev",
        "has_log_commits": True, "has_commit_log": False, "has_l_flag": True,
        "spike_path": spike_bin,
    })
    monkeypatch.setattr(run_iss, "run_spike_process",
                        lambda cmd, log_path, timeout_s: (0, log))


def _run_legacy(tmp_path, monkeypatch, name):
    import run_iss
    _fake_spike(monkeypatch, run_iss, name)
    out = tmp_path / "run"
    rc = run_iss.main(["--isa", "RV32IM", "--elf", str(_FIXTURES / f"{name}.elf"),
                       "--out", str(out), "--spike", "spike", "--validate"])
    return rc, out / run_iss.COMMITLOG_FILENAME


def _run_manifest(tmp_path, monkeypatch, name):
    import run_iss
    _fake_spike(monkeypatch, run_iss, name)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "rundir": str(tmp_path / "run"), "binary": str(_FIXTURES / f"{name}.elf"),
        "isa": "rv32im", "spikebin": "spike",
    }), encoding="utf-8")
    rc = run_iss.run_iss_manifest(manifest)
    return rc, tmp_path / "run" / "outputs" / "iss_commitlog.jsonl"


_ENTRY_POINTS = {"legacy": _run_legacy, "manifest": _run_manifest}


@pytest.mark.parametrize("entry", sorted(_ENTRY_POINTS))
@pytest.mark.parametrize("name", _SPIKE_FIXTURES)
def test_run_iss_output_on_a_real_spike_log_passes_the_validator(tmp_path, monkeypatch,
                                                                  name, entry):
    from AGENT_A import commitlog_validator as V
    rc, out = _ENTRY_POINTS[entry](tmp_path, monkeypatch, name)
    assert rc == 0
    report = V.validate_file(out)
    assert report["errors"] == []
    assert report["valid"] is True
    # Not vacuous: as many records as Spike retired from the ELF entry on.
    assert report["records"] == len(_reference(name)) > 0


@pytest.mark.parametrize("entry", sorted(_ENTRY_POINTS))
def test_the_csr_trap_ecall_carries_the_trap_spike_logged(tmp_path, monkeypatch, entry):
    # csr_trap.log:
    #   core   0: 3 0x80000008 (0x30529073) c773_mtvec 0x80000070
    #   core   0: 3 0x80000038 (0x00000493) x9  0x00000000
    #   core   0: 0x8000003c (0x00000073) ecall
    #   core   0: exception trap_machine_ecall, epc 0x8000003c
    # The trap is the ecall's (Spike prints no commit line for a trapping
    # instruction), cause 11 is machine ecall, tvec is the last mtvec written
    # with the mode bits cleared (#189), priv is the mode it was taken from.
    # Spike prints no tval; the converters write 0 for it (#184), and an
    # ecall's mtval is 0 anyway.
    rc, out = _ENTRY_POINTS[entry](tmp_path, monkeypatch, "csr_trap")
    assert rc == 0
    traps = [r for r in _load(out) if r.get("trap")]
    assert [(r["pc"], r["instr"], r["priv"]) for r in traps] == [
        ("0x8000003c", "0x00000073", "M")]
    assert traps[0]["trap"] == {"cause": "0x0000000b", "tval": "0x00000000",
                                "tvec": "0x80000070", "epc": "0x8000003c"}


@pytest.mark.parametrize("entry", sorted(_ENTRY_POINTS))
@pytest.mark.parametrize("name", _SPIKE_FIXTURES)
def test_run_iss_records_match_the_reference_converter(tmp_path, monkeypatch, name, entry):
    rc, out = _ENTRY_POINTS[entry](tmp_path, monkeypatch, name)
    assert rc == 0
    got = [r for r in _load(out) if "_header" not in r]
    ref = _reference(name)
    assert len(got) == len(ref) > 0
    for g, r in zip(got, ref):
        assert {k: g.get(k) for k in _COMPARED} == {k: r[k] for k in _COMPARED}, r["seq"]


_ROOT_PROBE = '''\
import json, sys
from pathlib import Path
repo = Path(sys.argv[1])
fixtures = repo / "tests" / "fixtures" / "spike"
bad = [p for p in sys.path if Path(p or ".").resolve() in
       (repo / "AGENT_F", repo / "AGENT_A", repo / "validation" / "ibex")]
assert not bad, bad
sys.path.insert(0, str(repo / "AGENT_C"))
import run_iss
log = (fixtures / "csr_trap.log").read_text(encoding="utf-8")
run_iss.probe_spike = lambda b: {"found": True, "version": "stub",
    "has_log_commits": True, "has_commit_log": False, "has_l_flag": True, "spike_path": b}
run_iss.run_spike_process = lambda c, p, t: (0, log)
out = Path(sys.argv[2])
rc = run_iss.main(["--isa", "RV32IM", "--elf", str(fixtures / "csr_trap.elf"),
                   "--out", str(out), "--spike", "spike"])
sys.path.insert(0, str(repo / "AGENT_A"))
import commitlog_validator as V
rep = V.validate_file(out / run_iss.COMMITLOG_FILENAME)
print("RESULT " + json.dumps({"rc": rc, "valid": rep["valid"],
                              "records": rep["records"], "errors": rep["errors"][:3]}))
'''


def test_run_iss_from_the_repo_root_writes_a_valid_log(tmp_path):
    # Under pytest, pyproject's pythonpath puts AGENT_F (and more) on sys.path,
    # so an import that only resolves there would pass in-process and fail in a
    # real run.  This runs run_iss from the repo root with PYTHONPATH stripped,
    # and the child asserts that none of those directories is on its path.
    script = tmp_path / "probe.py"
    script.write_text(_ROOT_PROBE, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run([sys.executable, str(script), str(_REPO), str(tmp_path / "run")],
                          cwd=_REPO, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=300)
    lines = [l for l in proc.stdout.splitlines() if l.startswith("RESULT ")]
    assert proc.returncode == 0 and lines, proc.stderr[-3000:]
    res = json.loads(lines[-1][len("RESULT "):])
    assert res == {"rc": 0, "valid": True, "records": len(_reference("csr_trap")),
                   "errors": []}


if __name__ == "__main__":
    unittest.main(verbosity=2)
