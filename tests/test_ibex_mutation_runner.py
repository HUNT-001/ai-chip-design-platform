"""The C2 mutation runner for Ibex validation round 2 (#203).

validation/ibex/run_mutations.py applies every row of the mutation table to a
real Ibex/Spike pair and runs both comparators on each mutant, the way
validation/ibex/compare.py runs them, with Ibex's declared halt and no
--skip-fields.  #203 fixes what the runner must report: detected is exit 1
only, exit 0 or 3 is a miss, an INEXPRESSIBLE row is never counted as detected,
a pair that cannot be run is neither, and two runs give byte-identical JSON.

Every pair here is synthetic, built from the recorded Spike smoke log the way
tests/test_comparator_mutation_table.py builds its base: the RTL side is shaped
like trace_to_commitlog's output (its header, no csrs/priv/trap) and stops at
the halt store, the ISS side like spike_to_commitlog's and runs on into `j .`.
The smoke program's tohost store is moved to Ibex's halt address so the
declaration has something to check.  No Ibex program is run here: round 2's
C2 data must not exist before its setup is recorded.
"""
import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
VAL = REPO_ROOT / "validation" / "ibex"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


runner = _load("ibex_run_mutations", VAL / "run_mutations.py")
ibex = _load("ibex_trace_to_commitlog_r", VAL / "trace_to_commitlog.py")
spike = _load("ibex_spike_to_commitlog_r", VAL / "spike_to_commitlog.py")
cmp_ = _load("ibex_compare_r", VAL / "compare.py")
table = _load("comparator_mutation_table_r", REPO_ROOT / "tests" / "test_comparator_mutation_table.py")
val = _load("ibex_comparator_validation_r", REPO_ROOT / "tests" / "test_ibex_comparator_validation.py")

HALT = cmp_.IBEX_RTL_ENDED["addr"]
SMOKE = table.BASE["smoke"]
SMOKE_END = table.PROGRAM_END["smoke"]          # the terminal `j .`
SMOKE_TOHOST = "0x80001000"
COMPARATORS = ("agent_d", "orchestrator")


def _record(e, side, regs=True):
    rec = {"schema_version": "2.2.0", "hart": 0, "seq": e["seq"], "pc": e["pc"],
           "instr": e["instr"], "instr_width": 4, "_src": side,
           "mem_writes": [dict(w, addr=HALT if w["addr"] == SMOKE_TOHOST else w["addr"])
                          for w in e["mem_writes"]] or None}
    if regs:
        rec["regs"] = dict(e["regs"])
    if side == "rtl":
        rec.update(cycle=2 * e["seq"], disasm="")
    else:
        rec.update(priv=e["priv"], trap=e["trap"], csrs=dict(e["csrs"]))
    return rec


def _pair(iss_reports_regs=True):
    rtl = ibex.declared_log([_record(e, "rtl") for e in SMOKE[:SMOKE_END]])
    iss = spike.declared_log([_record(e, "iss", iss_reports_regs) for e in SMOKE])
    if not iss_reports_regs:
        iss[0]["_header"]["fields_reported"].remove("regs")
    return rtl, iss


def _write(d: Path, prog, rtl, iss):
    d.mkdir(parents=True, exist_ok=True)
    for suffix, log in (("ibex", rtl), ("spike", iss)):
        (d / f"{prog}.{suffix}.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in log), encoding="utf-8", newline="\n")


@pytest.fixture(scope="module")
def pairs(tmp_path_factory):
    """good: the Ibex shape.  blind: an ISS that reports no register writes,
    so no comparator can see a register mutant (exit 3, a miss).  broken: a
    log that is not JSON.  nolog: the Spike log is missing."""
    d = tmp_path_factory.mktemp("pairs")
    _write(d, "good", *_pair())
    _write(d, "blind", *_pair(iss_reports_regs=False))
    _write(d, "broken", *_pair())
    with open(d / "broken.ibex.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write("{not json\n")
    _write(d, "nolog", *_pair())
    (d / "nolog.spike.jsonl").unlink()
    spike_bin = d / "spike"
    spike_bin.write_bytes(b"a stand-in for the Spike binary; only its sha256 is read\n")
    return d, spike_bin


def run(pairs, programs, *extra, out_name="out.json", rows=None, directory=None):
    d, spike_bin = pairs
    out = d / out_name
    if out.exists():
        out.unlink()
    rc = runner.main([*programs, "--dir", str(directory or d), "--spike", str(spike_bin),
                      "-o", str(out), *extra], rows=rows)
    return rc, (json.loads(out.read_text(encoding="utf-8")) if out.exists() else None), out


@pytest.fixture(scope="module")
def full(pairs, tmp_path_factory):
    """Every row, as #203's command runs it, twice, from two directories
    holding the same pairs (run 1 and run 2 live in different directories)."""
    d, _ = pairs
    other = tmp_path_factory.mktemp("run2")
    for p in d.glob("*.jsonl"):
        shutil.copyfile(p, other / p.name)
    rc1, doc1, out1 = run(pairs, ["good", "broken"], out_name="run1.json")
    rc2, _, out2 = run(pairs, ["good", "broken"], out_name="run2.json", directory=other)
    return rc1, doc1, out1.read_bytes(), rc2, out2.read_bytes()


# ── the full run ─────────────────────────────────────────────────────────────

def test_two_runs_write_byte_identical_json(full):
    rc1, _, b1, rc2, b2 = full
    assert rc1 == rc2
    assert b1 == b2


def test_every_table_row_is_applied_to_the_pair(full):
    _, doc, *_ = full
    rows = doc["pairs"]["good"]["rows"]
    assert set(rows) == set(table.ROWS) and len(rows) >= 25
    for row, per in rows.items():
        assert set(per) == set(COMPARATORS), row
    # `broken` makes this run exit 3 anyway, so an error here would hide.
    assert not [e for e in doc["errors"] if e.startswith("good/")], doc["errors"]


def test_a_detected_row_is_exit_1(full):
    _, doc, *_ = full
    for c in COMPARATORS:
        got = doc["pairs"]["good"]["rows"]["instr_word"][c]
        assert got["exit"] == 1 and got["class"] == "detected", (c, got)
    for row, per in doc["pairs"]["good"]["rows"].items():
        for c, got in per.items():
            assert (got["class"] == "detected") == (got.get("exit") == 1), (row, c, got)


def test_an_inexpressible_row_is_named_and_never_detected(full):
    _, doc, *_ = full
    rows = doc["pairs"]["good"]["rows"]
    for row in val.INEXPRESSIBLE:
        for c in COMPARATORS:
            assert rows[row][c]["class"] == "inexpressible", (row, c, rows[row][c])
            assert "exit" not in rows[row][c], "an inexpressible row was run"
    assert {r for r, per in rows.items()
            if any(g["class"] == "inexpressible" for g in per.values())} == set(val.INEXPRESSIBLE)


def test_the_base_pair_is_recorded_with_its_exit_and_reasons(full):
    """The unmutated pair (C1).  Exit 3, not 1: the declared halt reached
    both comparators, or the early end would be a finding."""
    _, doc, *_ = full
    base = doc["pairs"]["good"]["base"]
    assert base["orchestrator"]["exit"] == 3 and base["agent_d"]["exit"] == 3, base
    assert set(base["orchestrator"]["unobserved"]) == {
        "field_not_reported:trap:rtl", "field_not_reported:csrs:rtl",
        "field_not_reported:privilege:rtl"}
    assert base["orchestrator"]["findings"] == []
    assert set(base["agent_d"]["incomplete_reasons"]) == {
        "field_not_reported:trap:rtl", "field_not_reported:csrs:rtl",
        "field_not_reported:privilege:rtl"}
    assert base["agent_d"]["n_mismatches"] == 0


def test_the_setup_is_recorded(full, pairs):
    _, doc, *_ = full
    _, spike_bin = pairs
    import hashlib
    assert doc["spike_sha256"] == hashlib.sha256(spike_bin.read_bytes()).hexdigest()
    assert len(doc["setup_sha"]) == 40 and int(doc["setup_sha"], 16) >= 0
    assert doc["programs"] == ["good", "broken"]
    assert doc["rtl_ended"] == cmp_.IBEX_RTL_ENDED


def test_an_unreadable_pair_is_exit_3_and_never_a_miss_or_a_detection(full):
    rc, doc, *_ = full
    assert rc == 3 and doc["exit"] == 3
    broken = doc["pairs"]["broken"]
    assert broken["error"] and "rows" not in broken and "base" not in broken
    assert all(not m.startswith("broken/") for m in doc["missed"])


def test_rows_do_not_leak_into_each_other(full, pairs, tmp_path):
    """Each row starts from the unmutated pair: one row alone gives what it
    gives inside the full run."""
    _, doc, *_ = full
    for row in ("x0_nonzero_first", "store_data", "long_log_1"):
        rc, alone, _ = run(pairs, ["good"], out_name=f"alone_{row}.json", rows=[row])
        assert alone["pairs"]["good"]["rows"][row] == doc["pairs"]["good"]["rows"][row], row


# ── exit rules, on a few rows ────────────────────────────────────────────────

def test_exit_3_is_a_miss_not_a_detection(pairs):
    """The blind ISS reports no register writes: both comparators can only say
    "could not compare", which #203 does not count as detection."""
    rc, doc, _ = run(pairs, ["blind"], rows=["first_register_value"])
    got = doc["pairs"]["blind"]["rows"]["first_register_value"]
    for c in COMPARATORS:
        assert got[c]["exit"] == 3 and got[c]["class"] == "missed", (c, got[c])
    assert rc == 1 and doc["exit"] == 1
    assert sorted(doc["missed"]) == ["blind/first_register_value/agent_d",
                                     "blind/first_register_value/orchestrator"]


def test_only_detected_rows_exit_0(pairs):
    rc, doc, _ = run(pairs, ["good"], rows=["instr_word", "store_data"])
    assert rc == 0 and doc["missed"] == []


def test_an_allowed_miss_is_excused_by_row_and_comparator(pairs):
    both = ["--allowed-misses", "first_register_value:orchestrator", "first_register_value:agent_d"]
    rc, doc, _ = run(pairs, ["blind"], *both, rows=["first_register_value"])
    assert rc == 0, doc
    assert doc["missed"] == [] and len(doc["allowed_missed"]) == 2
    rc, doc, _ = run(pairs, ["blind"], "--allowed-misses", "first_register_value:orchestrator",
                     rows=["first_register_value"])
    assert rc == 1 and doc["missed"] == ["blind/first_register_value/agent_d"]


def test_an_allowed_miss_that_names_no_row_is_refused(pairs):
    with pytest.raises(SystemExit) as e:
        run(pairs, ["good"], "--allowed-misses", "no_such_row:orchestrator", rows=["instr_word"])
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        run(pairs, ["good"], "--allowed-misses", "instr_word:spike", rows=["instr_word"])


def test_an_inexpressible_row_does_not_fail_the_run(pairs):
    rc, doc, _ = run(pairs, ["good"], rows=["csr_value", "instr_word"])
    assert rc == 0
    assert doc["pairs"]["good"]["rows"]["csr_value"]["agent_d"]["class"] == "inexpressible"


def test_a_missing_log_is_exit_3(pairs):
    rc, doc, _ = run(pairs, ["nolog"], rows=["instr_word"])
    assert rc == 3 and "nolog.spike.jsonl" in doc["pairs"]["nolog"]["error"]
    assert "rows" not in doc["pairs"]["nolog"]


def test_an_unrunnable_pair_outranks_a_miss(pairs):
    rc, doc, _ = run(pairs, ["blind", "broken"], rows=["first_register_value"])
    assert rc == 3 and doc["missed"]


def test_a_comparator_that_cannot_run_is_neither_detected_nor_missed(pairs):
    """missing_write_iss gives the blind ISS a `regs` its header does not list:
    a malformed log, AGENT_D exit 2.  That is not a verdict on the mutant."""
    rc, doc, _ = run(pairs, ["blind"], rows=["missing_write_iss"])
    got = doc["pairs"]["blind"]["rows"]["missing_write_iss"]["agent_d"]
    assert got["exit"] == 2 and got["class"] == "error", got
    assert rc == 3
    assert "blind/missing_write_iss/agent_d" not in doc["missed"]


def test_the_cli_runs_every_row_and_offers_no_row_filter():
    """`rows=` exists for these tests only.  The command line cannot narrow it."""
    with pytest.raises(SystemExit):
        runner.parse_args(["good", "--dir", ".", "--spike", "x", "-o", "y", "--rows", "instr_word"])
    assert runner.all_rows() == list(table.ROWS)
