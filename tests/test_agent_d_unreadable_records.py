"""A record AGENT_D cannot read makes the run incomplete, never a pass (#285).

AGENT_D skips a line it cannot parse (bad JSON, or a record it rejects, such as
one with no `instr`) and warns, up to `max_parse_errors`.  The skipped record is
then not compared.  When the gap it leaves keeps `seq` continuous (the first
records, on both sides) the run exited 0 with fewer steps compared than the
logs hold.

Every case here is a pair of logs that match and end properly (`j .` at one PC
twice), with unreadable lines on one side or both.  None may pass, and each
side with a skipped line is named with its count.

The logs are compared only up to the first unreadable record on either side.
A mismatch before it is a finding (exit 1).  Nothing after it is reported as a
bug, since the two logs may no longer line up there: not the `seq` gap the skip
leaves, not a length difference, not a field mismatch.  Otherwise the run is
incomplete (exit 3).
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / "AGENT_D" / "compare_commitlogs.py"
N = 8


def _rec(i, pc=None, instr="0x00000013"):
    return {"schema_version": "2.1.0", "hart": 0, "seq": i, "pc": pc or f"0x{0x80000000 + 4 * i:08x}",
            "instr": instr, "priv": "M", "trap": None, "regs": {}, "csrs": {}, "mem_writes": []}


def _log():
    loop = f"0x{0x80000000 + 4 * N:08x}"
    return [_rec(i) for i in range(N)] + [_rec(N, loop, "0x0000006f"), _rec(N + 1, loop, "0x0000006f")]


UNREADABLE = {
    "not_json": lambda e: '{"seq": %d, "pc": "0x8000' % e["seq"],
    "no_instr": lambda e: json.dumps({k: v for k, v in e.items() if k != "instr"}),
    "insn_key": lambda e: json.dumps({**{k: v for k, v in e.items() if k != "instr"}, "insn": "0x13"}),
}
WHERE = {"first": {0}, "first_two": {0, 1}, "one_mid": {3}, "several_mid": {2, 3, 5},
         "last": {N + 1}}


def _text(bad, kind, log=None):
    return "".join((UNREADABLE[kind](e) if i in bad else json.dumps(e)) + "\n"
                   for i, e in enumerate(log or _log()))


def _reg_at(k, value):
    log = _log()
    log[k]["regs"] = {"x5": value}
    return log


def _run(tmp_path, rtl_text, iss_text):
    r, i, rep = tmp_path / "rtl.jsonl", tmp_path / "iss.jsonl", tmp_path / "report.json"
    r.write_text(rtl_text, encoding="utf-8")
    i.write_text(iss_text, encoding="utf-8")
    proc = subprocess.run([sys.executable, str(CLI), str(r), str(i), "--quiet", "--bug-report", str(rep)],
                          cwd=REPO_ROOT, capture_output=True, text=True, timeout=120)
    assert rep.exists(), (proc.stdout + proc.stderr)[-800:]
    return proc.returncode, json.loads(rep.read_text(encoding="utf-8"))


def test_the_clean_pair_passes(tmp_path):
    """The control: without it, a comparator that fails everything passes every case below."""
    rc, rep = _run(tmp_path, _text(set(), "not_json"), _text(set(), "not_json"))
    assert rc == 0 and rep["incomplete_reasons"] == [], rep


@pytest.mark.parametrize("sides", ["rtl", "iss", "both"])
@pytest.mark.parametrize("where", sorted(WHERE))
@pytest.mark.parametrize("kind", sorted(UNREADABLE))
def test_an_unreadable_record_is_never_a_pass(tmp_path, kind, where, sides):
    bad = WHERE[where]
    rtl = _text(bad if sides in ("rtl", "both") else set(), kind)
    iss = _text(bad if sides in ("iss", "both") else set(), kind)
    rc, rep = _run(tmp_path, rtl, iss)
    assert (rc, rep["mismatches"], rep["status"]) == (3, [], "incomplete"), (kind, where, sides, rep)
    for side in (("rtl", "iss") if sides == "both" else (sides,)):
        assert f"records_unreadable:{side}:{len(bad)}" in rep["incomplete_reasons"], rep["incomplete_reasons"]


@pytest.mark.parametrize("where", ["first", "first_two"])
@pytest.mark.parametrize("kind", sorted(UNREADABLE))
def test_a_skip_that_leaves_the_logs_aligned_is_incomplete(tmp_path, kind, where):
    """The false pass: the same leading records unreadable on both sides.  The
    rest compares equal, so the skip is the only thing to report: exit 3."""
    bad = WHERE[where]
    rc, rep = _run(tmp_path, _text(bad, kind), _text(bad, kind))
    assert (rc, rep["mismatches"], rep["status"]) == (3, [], "incomplete"), rep


@pytest.mark.parametrize("sides", ["rtl", "iss", "both"])
def test_a_mismatch_before_the_first_skip_is_a_finding(tmp_path, sides):
    """A register differs at record 1; the first unreadable record is at 3."""
    bad = WHERE["one_mid"]
    rtl = _text(bad if sides in ("rtl", "both") else set(), "not_json", _reg_at(1, "0x00000bad"))
    iss = _text(bad if sides in ("iss", "both") else set(), "not_json", _reg_at(1, "0x00000001"))
    rc, rep = _run(tmp_path, rtl, iss)
    assert rc == 1, rep
    assert [m["mismatch_type"] for m in rep["mismatches"]] == ["REGMISMATCH"], rep["mismatches"]
    assert rep["mismatches"][0]["step"] == 1, rep["mismatches"]


@pytest.mark.parametrize("sides", ["rtl", "iss", "both"])
def test_nothing_after_the_first_skip_is_reported(tmp_path, sides):
    """The first unreadable record is at 3; a register differs at record 6."""
    bad = WHERE["one_mid"]
    rtl = _text(bad if sides in ("rtl", "both") else set(), "not_json", _reg_at(6, "0x00000bad"))
    iss = _text(bad if sides in ("iss", "both") else set(), "not_json", _reg_at(6, "0x00000001"))
    rc, rep = _run(tmp_path, rtl, iss)
    assert (rc, rep["mismatches"]) == (3, []), rep


def test_the_skip_on_one_side_stops_the_comparison_on_both(tmp_path):
    """Records before the skip are compared on both sides; none after it."""
    rc, rep = _run(tmp_path, _text({3}, "not_json"), _text(set(), "not_json"))
    assert (rc, rep["total_steps"] if "total_steps" in rep else rep["stats"]["total_steps"]) == (3, 3), rep
