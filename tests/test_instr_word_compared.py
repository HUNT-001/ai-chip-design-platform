"""The orchestrator compares the instruction word (#159, instruction-word group).

AGENT_D compares `instr` as a number once the PCs agree and reports
INSTRMISMATCH (compare_commitlogs.py, step 4 of the per-entry comparison); the
orchestrator did not read the field at all, so an RTL that fetched or decoded a
different instruction at the right PC passed whenever the register write
happened to come out equal.  tests/test_comparator_differential.py holds the two
comparators to the same outcome on shared pairs.  This file pins what only the
orchestrator decides: a word one side does not give.

`instr` is a required identity field in the schema, so a header cannot declare
it unreported.  A record without a readable word still exists in practice: the
Spike parser gives an interrupt record `instr: ""` (#191, docs/dut_commit_log.md).
With no word on one side nothing can be said about it, so it is named as
`field_not_reported:instr:<side>` and the run is incomplete: neither a pass nor
a finding.  With none on either side it is counted as not compared.
"""
import asyncio
import copy
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from log_ending import ended, with_ending  # noqa: E402,F401
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ava_patched import SpikeISS, exit_code_for_status, verdict_from_reports, with_unobserved

N = 6


def _e(i, instr="0x00a00293"):
    return {"schema_version": "2.1.0", "seq": i, "hart": 0, "priv": "M", "trap": None,
            "pc": f"0x{0x80000000 + 4 * i:08x}", "instr": instr,
            "regs": {"x5": f"0x{i:08x}"}, "csrs": {}}


def _run(tmp_path, rtl, iss):
    rtl, iss = with_ending(rtl, iss)
    sim = SpikeISS(timeout=30, run_dir=tmp_path / "orch")
    c = asyncio.run(sim._compare_results(
        {"commit_log": copy.deepcopy(rtl), "instructions": len(rtl)},
        {"commit_log": copy.deepcopy(iss), "instructions": len(iss)}))
    status = verdict_from_reports(with_unobserved({}, list(c.get("unobserved", []))), c["bugs"])
    return exit_code_for_status(status), c


def _without_word(e, how):
    if how == "absent":
        del e["instr"]
    else:
        e["instr"] = {"empty": "", "null": None}[how]


@pytest.mark.parametrize("at", [0, N // 2, N - 1])
def test_a_changed_word_is_a_finding_at_any_position(tmp_path, at):
    rtl, iss = [_e(i) for i in range(N)], [_e(i) for i in range(N)]
    rtl[at]["instr"] = "0x00b00293"     # addi x5, x0, 11 for addi x5, x0, 10
    rc, c = _run(tmp_path, rtl, iss)
    assert rc == 1, c
    assert [b["kind"] for b in c["bugs"]] == ["instr_mismatch"], c["bugs"]
    bug = c["bugs"][0]
    assert bug["pc"] == rtl[at]["pc"]
    assert (bug["rtl_value"], bug["iss_value"]) == ("0x00b00293", "0x00a00293")


@pytest.mark.parametrize("rtl_word,iss_word", [
    ("0x00A00293", "0x00a00293"),       # case
    ("00a00293", "0x00a00293"),         # no 0x prefix
    ("0xa00293", "0x00a00293"),         # leading zeros
    ("0x4501", "0x00004501"),           # compressed parcel, zero-padded on one side
])
def test_a_formatting_only_difference_is_no_finding(tmp_path, rtl_word, iss_word):
    rtl, iss = [_e(i) for i in range(N)], [_e(i) for i in range(N)]
    for e in rtl:
        e["instr"] = rtl_word
    for e in iss:
        e["instr"] = iss_word
    rc, c = _run(tmp_path, rtl, iss)
    assert (rc, c["bugs"], c["unobserved"]) == (0, [], []), c


@pytest.mark.parametrize("how", ["absent", "empty", "null"])
@pytest.mark.parametrize("side", ["rtl", "iss"])
def test_a_word_one_side_does_not_give_is_incomplete_not_a_pass(tmp_path, side, how):
    rtl, iss = [_e(i) for i in range(N)], [_e(i) for i in range(N)]
    _without_word((rtl if side == "rtl" else iss)[3], how)
    rc, c = _run(tmp_path, rtl, iss)
    assert rc == 3, c
    assert c["bugs"] == [] and c["unobserved"] == [f"field_not_reported:instr:{side}"], c


def test_a_finding_elsewhere_outranks_a_missing_word(tmp_path):
    rtl, iss = [_e(i) for i in range(N)], [_e(i) for i in range(N)]
    rtl[2]["instr"] = ""
    rtl[4]["instr"] = "0x00b00293"
    rc, c = _run(tmp_path, rtl, iss)
    assert rc == 1 and [b["kind"] for b in c["bugs"]] == ["instr_mismatch"], c


def test_no_word_on_either_side_is_counted_not_compared(tmp_path):
    rtl, iss = [_e(i) for i in range(N)], [_e(i) for i in range(N)]
    rtl[3]["instr"] = iss[3]["instr"] = ""
    rc, c = _run(tmp_path, rtl, iss)
    assert (rc, c["bugs"], c["unobserved"]) == (0, [], []), c
    assert c["fields_not_compared"].get("instr") == 1, c["fields_not_compared"]


def test_equal_logs_pass(tmp_path):
    """Anti-vacuity: the unmutated pair is clean, so the findings above are the word."""
    log = [_e(i) for i in range(N)]
    rc, c = _run(tmp_path, log, copy.deepcopy(log))
    assert (rc, c["bugs"], c["unobserved"]) == (0, [], []), c
    assert "instr" not in c["fields_not_compared"]
