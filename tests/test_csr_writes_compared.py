"""A record's CSR writes are compared by address and value, by both comparators (#159, #173).

The rule, written from AGENT_A/commitlog.schema.json (`csrs`: the CSR delta of
a record, keyed by CSR name), docs/dut_commit_log.md and the two issues, not
from either comparator:

* A CSR write is one entry of a record's `csrs` object (or of AGENT_D's legacy
  `csr_writes` list).  `{}` is "reported, none here"; an absent or null `csrs`
  on a headerless record is "not reported".
* A CSR is its 12-bit address.  A name is resolved through the privileged
  spec's table, and a key that is not a name may be the address in hex, so
  `mscratch` and `0x340` are one CSR.  A value is a number, so `0xa` and
  `0x0000000a` are one value.
* When both sides report CSRs on a record, they must write the same set of
  CSRs with the same values.  Order does not matter: the writes of one record
  are a set.  A different value, a CSR written on one side only, or a
  different CSR written with the same value is a finding.
* When exactly one side reports CSRs, nothing can be said: the run is
  incomplete (`field_not_reported:csrs:<side>`), never a pass and never a
  finding (#164).
* A name that is not a CSR the table knows, and is not an address, is never
  read as some other CSR.  Before #173 AGENT_D read every such name as address
  0, so `mscratch` and `mstatush` were the same CSR.  It is reported as
  unknown (`csr_name_unknown:<name>:<side>`), which makes the run incomplete;
  a finding elsewhere in the same run still outranks it.

Trap-entry CSR writes (`mepc`, `mcause`, ... on a trapping record) are #190 and
are not decided here: no case below puts a CSR on a trap record.
"""
import copy
import importlib.util
import re
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from log_ending import ended, with_ending  # noqa: E402,F401
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FIX = REPO_ROOT / "tests" / "fixtures" / "spike"


def _load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod     # dataclasses look their module up by name
    spec.loader.exec_module(mod)
    return mod


table = _load("comparator_mutation_table", REPO_ROOT / "tests" / "test_comparator_mutation_table.py")
cmp_ = _load("ibex_compare", REPO_ROOT / "validation" / "ibex" / "compare.py")

COMPARATORS = ("orchestrator", "agent_d")


def run(comparator, rtl, iss):
    with tempfile.TemporaryDirectory() as td:
        if comparator == "orchestrator":
            return cmp_.orchestrator(rtl, iss, Path(td) / "orch")
        return cmp_.agent_d(rtl, iss, Path(td))


def outcome(comparator, res):
    if comparator == "orchestrator":
        if res["findings"]:
            return "finding"
        return "incomplete" if res["unobserved"] else "pass"
    return {0: "pass", 1: "finding", 3: "incomplete"}.get(res["exit"], f"error({res['exit']})")


def reasons(comparator, res):
    """The 'could not compare' labels of a result."""
    return set(res["unobserved"] if comparator == "orchestrator" else res.get("incomplete_reasons", []))


def csr_finding(comparator, res):
    """True when the result is a mismatch, and every mismatch is a CSR one."""
    if comparator == "orchestrator":
        found = res["findings"]
        return bool(found) and all(f.startswith("csr_mismatch: ") for f in found)
    found = res.get("mismatches", [])
    return res["exit"] == 1 and bool(found) and all(m.startswith("CSRMISMATCH ") for m in found)


# ── the mutation-table rows, on the recorded Spike log ───────────────────────

ROWS = ("csr_value", "csr_name", "csr_missing_rtl")


@pytest.mark.parametrize("comparator", COMPARATORS)
@pytest.mark.parametrize("row", ROWS)
def test_a_csr_row_is_a_csr_finding_on_the_spike_table(row, comparator):
    rtl, iss = table._mutant(row)
    assert rtl != iss, f"{row}: the mutant changed nothing"
    res = run(comparator, rtl, iss)
    assert csr_finding(comparator, res), (row, comparator, res)


def test_no_csr_row_touches_a_trap_record():
    """Trap-entry CSR writes are #190.  These rows must not depend on them."""
    for row in ROWS:
        rtl, iss = table._mutant(row)
        changed = [k for k in range(len(rtl)) if rtl[k] != iss[k]]
        assert len(changed) == 1, (row, changed)
        assert not rtl[changed[0]]["trap"] and not iss[changed[0]]["trap"], row


# ── a CSR's name and its address are one CSR, as Spike prints them ───────────
#
# Spike prints every CSR write as `c<address in decimal>_<name> <value>`.  The
# parser keeps the name.  Each name it prints must be the CSR at that address,
# whichever spelling the other side uses: the address is evidence from Spike,
# not from a table in the code under test.

_SPIKE_CSR_TOKEN = re.compile(r"\bc(\d+)_([a-z][a-z0-9_]*)\s+0x[0-9a-f]+")


def _spike_csr_names():
    found = {}
    for log in sorted(FIX.glob("*.log")):
        for dec, name in _SPIKE_CSR_TOKEN.findall(log.read_text(encoding="utf-8")):
            found[name] = int(dec)
    return found


SPIKE_CSRS = _spike_csr_names()


def test_the_recorded_spike_logs_write_csrs():
    assert {"mtvec", "mscratch", "mstatus", "mstatush", "mepc"} <= set(SPIKE_CSRS), SPIKE_CSRS


N = 4
AT = 2
A, B = "0x0000000a", "0x0000000b"


def _rec(i, csrs):
    return {"schema_version": "2.1.0", "seq": i, "hart": 0,
            "pc": f"0x{0x80000000 + 4 * i:08x}", "instr": "0x34029073",
            "priv": "M", "trap": None, "regs": {}, "mem_writes": [], "csrs": csrs}


def _pair(rtl_csrs, iss_csrs):
    """Four records per side, equal except for the CSR writes of record AT.
    The other records write mscratch, so a comparator that reads no CSRs is
    not the same as one that reads them and finds them equal."""
    rtl = [_rec(i, {"mscratch": f"0x{i:08x}"}) for i in range(N)]
    iss = copy.deepcopy(rtl)
    rtl[AT]["csrs"], iss[AT]["csrs"] = copy.deepcopy(rtl_csrs), copy.deepcopy(iss_csrs)
    return with_ending(rtl, iss)


@pytest.mark.parametrize("comparator", COMPARATORS)
@pytest.mark.parametrize("name", sorted(SPIKE_CSRS))
def test_a_csr_spike_names_is_the_csr_at_the_address_spike_prints(name, comparator):
    addr = f"0x{SPIKE_CSRS[name]:03x}"
    same = run(comparator, *_pair({name: A}, {addr: A}))
    assert outcome(comparator, same) == "pass", (name, addr, comparator, same)
    other = run(comparator, *_pair({name: A}, {addr: B}))
    assert outcome(comparator, other) == "finding", (name, addr, comparator, other)


# ── both comparators on fabricated pairs: the rule, case by case ─────────────

#: name -> (rtl csrs, iss csrs, expected outcome), expectation from the rule.
CASES = {
    "one_write_equal":        ({"mscratch": A}, {"mscratch": A}, "pass"),
    "two_writes_equal":       ({"mstatus": A, "mepc": B}, {"mstatus": A, "mepc": B}, "pass"),
    "two_writes_reordered":   ({"mepc": B, "mstatus": A}, {"mstatus": A, "mepc": B}, "pass"),
    "none_either_side":       ({}, {}, "pass"),
    "value_differs":          ({"mscratch": B}, {"mscratch": A}, "finding"),
    "second_of_two_differs":  ({"mstatus": A, "mepc": A}, {"mstatus": A, "mepc": B}, "finding"),
    "missing_write_rtl":      ({}, {"mscratch": A}, "finding"),
    "missing_write_iss":      ({"mscratch": A}, {}, "finding"),
    "extra_csr_rtl":          ({"mscratch": A, "mepc": B}, {"mscratch": A}, "finding"),
    "other_csr_same_value":   ({"mstatush": A}, {"mscratch": A}, "finding"),
    "name_against_address":   ({"mscratch": A}, {"0x340": A}, "pass"),
    "name_against_other_address": ({"mscratch": A}, {"0x341": A}, "finding"),
    "upper_case_name":        ({"MSCRATCH": A}, {"mscratch": A}, "pass"),
    "short_hex_same_value":   ({"mscratch": "0xa"}, {"mscratch": A}, "pass"),
    # Declared logs: the side whose header leaves csrs out carries no csrs key.
    "unreported_rtl":         (None, {"mscratch": A}, "incomplete"),
    "unreported_iss":         ({"mscratch": A}, None, "incomplete"),
}

#: The cases whose pair is a declared log (a fields_reported header on each side).
DECLARED_CASES = frozenset({"unreported_rtl", "unreported_iss"})
FIELDS = ["csrs", "mem_writes", "priv", "regs", "trap"]


def _declared_pair(rtl_csrs, iss_csrs):
    """_pair as declared 2.2.0 logs.  A side whose csrs is None has a header
    without csrs and records without the key: an honest header."""
    out = []
    for log, csrs in zip(_pair(rtl_csrs or {}, iss_csrs or {}), (rtl_csrs, iss_csrs)):
        fields = [f for f in FIELDS if csrs is not None or f != "csrs"]
        recs = []
        for r in log:
            r = dict(r, schema_version="2.2.0", mem_writes=None)
            if csrs is None:
                del r["csrs"]
            recs.append(r)
        out.append([{"_header": {"schema_version": "2.2.0", "fields_reported": fields}}] + recs)
    return out


@pytest.mark.parametrize("name", sorted(CASES))
def test_both_comparators_apply_the_rule(name):
    rtl_csrs, iss_csrs, expect = CASES[name]
    rtl, iss = (_declared_pair if name in DECLARED_CASES else _pair)(rtl_csrs, iss_csrs)
    res = {c: run(c, rtl, iss) for c in COMPARATORS}
    got = {c: outcome(c, r) for c, r in res.items()}
    assert got == {c: expect for c in COMPARATORS}, (name, got, res)
    for c in COMPARATORS:
        if expect == "finding":
            assert csr_finding(c, res[c]), (name, c, res[c])
        if expect == "incomplete":
            side = "rtl" if rtl_csrs is None else "iss"
            assert f"field_not_reported:csrs:{side}" in reasons(c, res[c]), (name, c, res[c])


@pytest.mark.parametrize("side", ("rtl", "iss"))
def test_headerless_one_sided_csrs_is_unchanged(side):
    """Decided for #159: between two headerless (legacy) logs the orchestrator
    stays quiet on csrs reported by one side only, as it was before; AGENT_D
    names it, as it already did.  Under a header both name it (above)."""
    rtl, iss = _pair(None if side == "rtl" else {"mscratch": A},
                     None if side == "iss" else {"mscratch": A})
    orch, agent_d = run("orchestrator", rtl, iss), run("agent_d", rtl, iss)
    assert outcome("orchestrator", orch) == "pass", orch
    assert not any("csrs" in u for u in orch["unobserved"]), orch
    assert outcome("agent_d", agent_d) == "incomplete", agent_d
    assert f"field_not_reported:csrs:{side}" in reasons("agent_d", agent_d), agent_d


def test_the_cases_are_not_vacuous():
    outcomes = [e for *_, e in CASES.values()]
    assert set(outcomes) == {"pass", "finding", "incomplete"}
    assert len(CASES) >= 16, "cases were deleted"
    rtl, _ = _pair({}, {})
    assert sum(bool(r["csrs"]) for r in rtl) == N - 1


# ── #173: a name that is not a CSR is never some other CSR ───────────────────

UNKNOWN_CASES = {
    # Two names neither comparator knows, written with the same value.  Before
    # #173 AGENT_D read both as CSR 0 and passed.
    "two_different_unknown_names": ({"mfoo": A}, {"mbar": A}),
    # The same unknown name on both sides is still not a CSR it can compare.
    "same_unknown_name": ({"mfoo": A}, {"mfoo": A}),
    # An unknown name against a real CSR at address 0 (ustatus, retired from
    # the spec) must not read as that CSR either.
    "unknown_against_address_0": ({"mfoo": A}, {"0x000": A}),
}


@pytest.mark.parametrize("comparator", COMPARATORS)
@pytest.mark.parametrize("name", sorted(UNKNOWN_CASES))
def test_an_unknown_csr_name_is_reported_as_unknown(name, comparator):
    rtl, iss = _pair(*UNKNOWN_CASES[name])
    res = run(comparator, rtl, iss)
    assert outcome(comparator, res) in ("incomplete", "finding"), (name, comparator, res)
    assert "csr_name_unknown:mfoo:rtl" in reasons(comparator, res), (name, comparator, res)


@pytest.mark.parametrize("comparator", COMPARATORS)
def test_an_unknown_csr_name_does_not_hide_a_finding(comparator):
    """A finding outranks "could not compare": a real CSR mismatch on the same
    record as an unknown name is still a finding."""
    rtl, iss = _pair({"mfoo": A, "mscratch": B}, {"mfoo": A, "mscratch": A})
    res = run(comparator, rtl, iss)
    assert outcome(comparator, res) == "finding", (comparator, res)
    assert csr_finding(comparator, res), (comparator, res)


def test_agent_d_does_not_read_an_unknown_name_as_address_0():
    """The unit-level shape of #173's repro."""
    cc = _load("agent_d_compare_commitlogs", REPO_ROOT / "AGENT_D" / "compare_commitlogs.py")
    a =cc.CommitEntry.from_dict({"seq": 0, "pc": "0x0", "instr": "0x13", "csrs": {"mscratch": "0x5a"}})
    b = cc.CommitEntry.from_dict({"seq": 0, "pc": "0x0", "instr": "0x13", "csrs": {"mstatush": "0x5a"}})
    c = cc.CommitEntry.from_dict({"seq": 0, "pc": "0x0", "instr": "0x13", "csrs": {"mfoo": "0x5a"}})
    assert a.csr_writes != b.csr_writes
    assert all(w.csr != 0 for w in a.csr_writes + b.csr_writes)
    assert c.csr_writes == [], "an unknown name became a CSR"
