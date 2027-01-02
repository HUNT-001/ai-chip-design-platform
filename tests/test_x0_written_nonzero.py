"""x0 written non-zero is a finding in both comparators, in any position (#196).

x0 reads zero architecturally.  A commit record that shows x0 written with a
non-zero value is a bug in whatever produced it, whatever the other side says:
a DUT bug on the RTL side, a reference problem on the ISS side.  So this is a
one-sided invariant, not a comparison.  It is a finding even when the other
side reports no register writes at all, and a finding outranks "could not
compare" (exit 1, not 3).

Since #195 both comparators drop x0 from the register comparison, which is
right for x0 written with zero, and that stays ignored: a correct run does not
change.  Before #196, AGENT_D's x0 check read only the first register of a
record, so `{"x5": ..., "x0": "0x5"}` passed, and the orchestrator's comparator
had no x0 check at all.

The producers must not hide the bug before a comparator sees it.  The rule
chosen here, the same for every producer: a non-zero x0 write is **kept** in
`regs`, so it reaches the comparator and becomes a finding.  Refusing the line
would turn the same evidence into "could not check".  x0 written with zero is
still dropped, as before.
"""
import copy
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from log_ending import ended, with_ending  # noqa: E402,F401
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


table = _load("comparator_mutation_table", REPO_ROOT / "tests" / "test_comparator_mutation_table.py")
ibex = _load("ibex_comparator_validation", REPO_ROOT / "tests" / "test_ibex_comparator_validation.py")
cmp_ = ibex.cmp_
VAL = REPO_ROOT / "validation" / "ibex"
FIX = VAL / "fixtures"

COMPARATORS = ("orchestrator", "agent_d")
X0 = table.X0_NONZERO
ROWS = ("x0_nonzero_first", "x0_nonzero_not_first")


def run(comparator, rtl, iss, extra=()):
    with tempfile.TemporaryDirectory() as td:
        if comparator == "orchestrator":
            return cmp_.orchestrator(rtl, iss, Path(td) / "orch")
        return cmp_.agent_d(rtl, iss, Path(td), extra)


def outcome(comparator, res):
    if comparator == "orchestrator":
        if res["findings"]:
            return "finding"
        return "incomplete" if res["unobserved"] else "pass"
    return {0: "pass", 1: "finding", 3: "incomplete"}.get(res["exit"], f"error({res['exit']})")


def x0_findings(comparator, res):
    """The sides ("RTL"/"ISS") the result names as having written x0 non-zero."""
    if comparator == "orchestrator":
        texts = [f for f in res["findings"] if f.startswith("register_mismatch: ")]
        return {side for side in ("RTL", "ISS")
                for f in texts if f"[{side}] x0 written with" in f}
    return {side for side in ("RTL", "ISS")
            for m in res.get("mismatches", [])
            if m.startswith("X0WRITTEN ") and f"[{side}] x0 written with" in m}


def _swap_sides(rtl, iss):
    """The same mutant, applied to the ISS side instead."""
    return iss, rtl


# ── the new rows, on the recorded Spike logs and the recorded Ibex run ──────

@pytest.mark.parametrize("comparator", COMPARATORS)
@pytest.mark.parametrize("row", ROWS)
@pytest.mark.parametrize("side", ("RTL", "ISS"))
def test_x0_nonzero_is_a_finding_on_the_spike_table(row, comparator, side):
    rtl, iss = table._mutant(row)
    if side == "ISS":
        rtl, iss = _swap_sides(rtl, iss)
    res = run(comparator, rtl, iss)
    assert outcome(comparator, res) == "finding", (row, side, comparator, res)
    assert x0_findings(comparator, res) == {side}, (row, side, comparator, res)


@pytest.mark.parametrize("comparator", COMPARATORS)
@pytest.mark.parametrize("row", ROWS)
@pytest.mark.parametrize("side", ("RTL", "ISS"))
def test_x0_nonzero_is_a_finding_on_the_ibex_table(row, comparator, side):
    rtl, iss = ibex.mutant(row)
    if side == "ISS":
        rtl, iss = _swap_sides(rtl, iss)
    res = run(comparator, rtl, iss, ibex.AGENT_D_EXTRA)
    assert outcome(comparator, res) == "finding", (row, side, comparator, res)
    assert x0_findings(comparator, res) == {side}, (row, side, comparator, res)


def test_the_rows_put_x0_first_and_not_first_beside_a_real_write():
    for row, first in (("x0_nonzero_first", True), ("x0_nonzero_not_first", False)):
        rtl, iss = table._mutant(row)
        (r, s), = [(a, b) for a, b in zip(rtl, iss) if a != b]
        names = list(r["regs"])
        assert len(names) == 2 and set(names) - {"x0"} == set(s["regs"]), (row, r["regs"])
        assert (names[0] == "x0") is first, (row, names)


# ── fabricated pairs: both comparators, one rule ─────────────────────────────

N = 4
AT = 2
A = "0x0000000a"
ABSENT = object()       # the record carries no `regs`: register writes not reported


def _rec(i, regs):
    r = {"schema_version": "2.1.0", "seq": i, "hart": 0,
         "pc": f"0x{0x80000000 + 4 * i:08x}", "instr": "0x00a00513",
         "priv": "M", "trap": None, "csrs": {}, "mem_writes": []}
    if regs is not ABSENT:
        r["regs"] = copy.deepcopy(regs)
    return r


def _pair(rtl_regs, iss_regs):
    rtl = [_rec(i, {"x5": f"0x{i:08x}"}) for i in range(N)]
    iss = copy.deepcopy(rtl)
    rtl[AT], iss[AT] = _rec(AT, rtl_regs), _rec(AT, iss_regs)
    return with_ending(rtl, iss)


#: name -> (rtl regs, iss regs, expected outcome, sides named as writing x0 non-zero)
CASES = {
    "rtl_x0_alone":            ({"x0": X0}, {}, "finding", {"RTL"}),
    "rtl_x0_first":            ({"x0": X0, "x10": A}, {"x10": A}, "finding", {"RTL"}),
    "rtl_x0_not_first":        ({"x10": A, "x0": X0}, {"x10": A}, "finding", {"RTL"}),
    "rtl_zero_abi_not_first":  ({"x10": A, "zero": X0}, {"x10": A}, "finding", {"RTL"}),
    "rtl_x0_short_hex":        ({"x10": A, "x0": "0x5"}, {"x10": A}, "finding", {"RTL"}),
    "iss_x0_alone":            ({}, {"x0": X0}, "finding", {"ISS"}),
    "iss_x0_not_first":        ({"x10": A}, {"x10": A, "x0": X0}, "finding", {"ISS"}),
    "both_x0_equal":           ({"x10": A, "x0": X0}, {"x10": A, "x0": X0}, "finding", {"RTL", "ISS"}),
    # one-sided: the other side reports no register writes on this record
    "rtl_x0_iss_unreported":   ({"x10": A, "x0": X0}, ABSENT, "finding", {"RTL"}),
    "iss_x0_rtl_unreported":   (ABSENT, {"x10": A, "x0": X0}, "finding", {"ISS"}),
    # x0 written with zero stays ignored
    "rtl_x0_zero_first":       ({"x0": "0x00000000", "x10": A}, {"x10": A}, "pass", set()),
    "rtl_x0_zero_not_first":   ({"x10": A, "x0": "0x00000000"}, {"x10": A}, "pass", set()),
    "iss_x0_zero_not_first":   ({"x10": A}, {"x10": A, "x0": "0x0"}, "pass", set()),
    "no_x0":                   ({"x10": A}, {"x10": A}, "pass", set()),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_both_comparators_agree_on_x0(name):
    rtl_regs, iss_regs, expect, sides = CASES[name]
    rtl, iss = _pair(rtl_regs, iss_regs)
    for c in COMPARATORS:
        res = run(c, rtl, iss)
        assert outcome(c, res) == expect, (name, c, res)
        assert x0_findings(c, res) == sides, (name, c, res)


def test_the_cases_are_not_vacuous():
    assert {e for _, _, e, _ in CASES.values()} == {"pass", "finding"}
    assert len(CASES) >= 14, "cases were deleted"
    # without the x0 entry, each finding case is clean: x0 is the only defect
    for name, (r, i, expect, _) in CASES.items():
        if expect != "finding":
            continue
        strip = lambda regs: regs if regs is ABSENT else {k: v for k, v in regs.items()
                                                          if k not in ("x0", "zero")}
        rtl, iss = _pair(strip(r), strip(i))
        for c in COMPARATORS:
            assert outcome(c, run(c, rtl, iss)) in ("pass", "incomplete"), (name, c)


# ── the orchestrator's real-run shape: COMMIT text ───────────────────────────

@pytest.mark.parametrize("val,expect", [("0x00000005", True), ("0x00000000", False)])
def test_the_orchestrator_flags_x0_in_commit_text(val, expect):
    import AGENT_F.coverage_pipeline as cp
    from ava_patched import CommitLogComparator
    rtl = cp.parse_dut_commit_log(f"COMMIT pc=0x80000008 instr=0x00000067 rd=x0 val={val}")
    iss = [{"pc": "0x80000008", "instr": "0x00000067", "regs": {}}]
    bugs, _ = CommitLogComparator().compare_with_report(rtl, iss)
    assert bool(bugs) is expect, [b.description for b in bugs]
    assert all("[RTL] x0 written with" in b.description for b in bugs)


# ── producers keep a non-zero x0 write; they drop x0 written with zero ───────

def _ibex_trace_with_x0(val):
    """arith_branch's trace with its first `jalr x0` showing x0 written `val`."""
    lines = (FIX / "arith_branch.ibex.log").read_text(encoding="utf-8").splitlines(True)
    i = next(k for k, line in enumerate(lines) if "x0=0x00000000" in line)
    lines[i] = lines[i].replace("x0=0x00000000", f"x0={val}")
    return lines, i


def test_the_ibex_converter_keeps_a_nonzero_x0_write():
    tr = _load("ibex_trace_to_commitlog", VAL / "trace_to_commitlog.py")
    lines, _ = _ibex_trace_with_x0(X0)
    recs = tr.convert_lines(lines)
    kept = [r for r in recs if "x0" in r["regs"]]
    assert len(kept) == 1 and kept[0]["regs"] == {"x0": X0}, kept
    clean = tr.convert_lines(_ibex_trace_with_x0("0x00000000")[0])
    assert not any("x0" in r["regs"] for r in clean)


@pytest.mark.parametrize("comparator", COMPARATORS)
def test_a_converted_ibex_trace_with_x0_nonzero_is_a_finding(comparator):
    """End to end: the trace line reaches the comparator and is reported."""
    tr = _load("ibex_trace_to_commitlog", VAL / "trace_to_commitlog.py")
    rtl = tr.declared_log(tr.convert_lines(_ibex_trace_with_x0(X0)[0]))
    _, iss = ibex.pair("arith_branch", "raw")
    with tempfile.TemporaryDirectory() as td:
        if comparator == "orchestrator":
            res = cmp_.orchestrator(rtl, iss, Path(td) / "o", cmp_.IBEX_RTL_ENDED)
        else:
            res = cmp_.agent_d(rtl, iss, Path(td), ibex.AGENT_D_EXTRA, cmp_.IBEX_RTL_ENDED)
    assert outcome(comparator, res) == "finding", res
    assert x0_findings(comparator, res) == {"RTL"}, res


def _spike_text_with_x0(val):
    text = (FIX / "arith_branch.spike.log").read_text(encoding="utf-8")
    first, rest = text.split("\n", 1)
    assert first.endswith("x10 0x12345000"), first
    return f"{first} x0  {val}\n{rest}"


def test_the_spike_readers_keep_a_nonzero_x0_write():
    import AGENT_F.coverage_pipeline as cp
    s2c = _load("ibex_spike_to_commitlog", VAL / "spike_to_commitlog.py")
    text = _spike_text_with_x0(X0)
    assert cp.parse_spike_log(text).entries[0]["regs"] == {"x10": "0x12345000", "x0": X0}
    assert cp.parse_spike_commit_log(text)[0]["regs"] == {"x10": "0x12345000", "x0": X0}
    recs = s2c.convert(text, FIX / "arith_branch.elf")
    assert any(r["regs"].get("x0") == X0 for r in recs)


# ── run_iss (AGENT_C): its log is written by spike_to_commitlog since #197 ──

SPIKE_FIX = REPO_ROOT / "tests" / "fixtures" / "spike"
#: csr_trap.log, the first commit at the ELF entry; a real write to x5.
CSR_TRAP_LINE = "core   0: 3 0x80000000 (0x00000297) x5  0x80000000"


def _run_iss(tmp_path, monkeypatch, log, entry):
    """run_iss on `log` as if Spike had printed it, from either entry point."""
    agent_c = str(REPO_ROOT / "AGENT_C")
    if agent_c not in sys.path:
        sys.path.insert(0, agent_c)
    import run_iss
    monkeypatch.setattr(run_iss, "probe_spike", lambda spike_bin: {
        "found": True, "version": "Spike RISC-V ISA Simulator 1.1.1-dev",
        "has_log_commits": True, "has_commit_log": False, "has_l_flag": True,
        "spike_path": spike_bin})
    monkeypatch.setattr(run_iss, "run_spike_process", lambda cmd, log_path, timeout_s: (0, log))
    elf = SPIKE_FIX / "csr_trap.elf"
    tmp_path.mkdir(parents=True, exist_ok=True)
    if entry == "legacy":
        out = tmp_path / "run"
        rc = run_iss.main(["--isa", "RV32IM", "--elf", str(elf), "--out", str(out),
                           "--spike", "spike"])
        path = out / run_iss.COMMITLOG_FILENAME
    else:
        manifest = tmp_path / "manifest.json"
        manifest.write_text(json.dumps({"rundir": str(tmp_path / "run"), "binary": str(elf),
                                        "isa": "rv32im", "spikebin": "spike"}),
                            encoding="utf-8")
        rc = run_iss.run_iss_manifest(manifest)
        path = tmp_path / "run" / "outputs" / "iss_commitlog.jsonl"
    log_records = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()
                   if l.strip()] if path.exists() else None
    return rc, log_records


@pytest.mark.parametrize("comparator", COMPARATORS)
@pytest.mark.parametrize("entry", ("legacy", "manifest"))
def test_run_iss_on_a_real_spike_log_with_x0_nonzero_is_a_finding(tmp_path, monkeypatch,
                                                                    entry, comparator):
    """csr_trap.log with x0 written non-zero beside a real write, through run_iss
    (which delegates to validation/ibex/spike_to_commitlog): the write is kept,
    run_iss does not error, and both comparators report it on the ISS side."""
    text = (SPIKE_FIX / "csr_trap.log").read_text(encoding="utf-8")
    assert text.count(CSR_TRAP_LINE + "\n") == 1
    mutant = text.replace(CSR_TRAP_LINE + "\n", f"{CSR_TRAP_LINE} x0  {X0}\n")
    rc_ref, ref = _run_iss(tmp_path / "ref", monkeypatch, text, entry)
    rc, iss = _run_iss(tmp_path / "mut", monkeypatch, mutant, entry)
    assert (rc_ref, rc) == (0, 0) and ref and iss
    kept = [r for r in iss if (r.get("regs") or {}).get("x0") == X0]
    assert [(r["pc"], r["regs"]) for r in kept] == [
        ("0x80000000", {"x5": "0x80000000", "x0": X0})], kept
    assert len(iss) == len(ref)
    res = run(comparator, ref, iss)
    assert outcome(comparator, res) == "finding", res
    assert x0_findings(comparator, res) == {"ISS"}, res
    # Not vacuous: the unmutated run_iss log against itself passes.
    assert outcome(comparator, run(comparator, ref, copy.deepcopy(ref))) == "pass"
