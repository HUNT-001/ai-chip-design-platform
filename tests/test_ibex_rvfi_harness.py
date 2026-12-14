"""The harness for the Ibex RVFI channel (Refs #203).

run_mutations.py takes the RVFI channel and has one new class, not_applicable:
the mutant cannot be applied because neither log of the pair holds a record of
the kind it changes.  run_spike_rvfi.sh runs Spike for the six programs under
the pin run_spike.sh uses.  build_programs.sh and run_ibex.sh --rvfi cover trap
and irq, and the four-program text path stays as it was.

Every pair here is hand-written and every tool is a stand-in: no Ibex program
is run.
"""
import copy
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
VAL = REPO_ROOT / "validation" / "ibex"
FOUR = ("arith_branch", "muldiv", "loadstore", "csr")
SIX = FOUR + ("trap", "irq")
COMPARATORS = ("agent_d", "orchestrator")
HALT = "0x00020008"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


runner = _load("ibex_run_mutations_rvfi", VAL / "run_mutations.py")

# -- hand-written pairs -------------------------------------------------------

STORE = {"addr": "0x00100100", "size": 4, "data": "0x0000002a"}
HALT_STORE = {"addr": HALT, "size": 4, "data": "0x00000001"}
TRAP = {"cause": "0x0000000b", "tval": "0x00000000", "tvec": "0x00100000", "epc": "0x00100094"}


def _rec(instr, regs=None, csrs=None, mem=None, trap=None):
    return {"instr": instr, "regs": regs or {}, "csrs": csrs or {},
            "mem_writes": mem, "trap": trap}


def _full():
    return [
        _rec("0x02a00513", regs={"x10": "0x0000002a"}),
        _rec("0x34051073", csrs={"mscratch": "0x0000002a"}),
        _rec("0x001005b7", regs={"x11": "0x00100000"}),
        _rec("0x10a5a023", mem=[dict(STORE)]),
        _rec("0x00000013"),
        _rec("0x00000073", trap=dict(TRAP)),
        _rec("0x00100613", regs={"x12": "0x00000001"}),
        _rec("0x00c2a023", mem=[dict(HALT_STORE)]),
    ]


def _log(records, side, fields=("csrs", "mem_writes", "priv", "regs", "trap"), spin=0):
    out = [{"_header": {"schema_version": "2.2.0", "fields_reported": list(fields)}}]
    recs = copy.deepcopy(records) + [_rec("0x0000006f") for _ in range(spin)]
    for seq, r in enumerate(recs):
        pc = 0x00100080 + 4 * min(seq, len(records))
        rec = {"schema_version": "2.2.0", "hart": 0, "seq": seq, "pc": f"0x{pc:08x}",
               "instr": r["instr"], "instr_width": 4, "priv": "M", "trap": r["trap"],
               "regs": r["regs"], "csrs": r["csrs"], "mem_writes": r["mem_writes"], "_src": side}
        out.append({k: v for k, v in rec.items()
                    if k in fields or k not in ("csrs", "mem_writes", "priv", "regs", "trap")})
    return out


def _write(d, prog, rtl, iss, suffixes=("rvfi", "spike_rvfi")):
    for suffix, log in zip(suffixes, (rtl, iss)):
        (d / f"{prog}.{suffix}.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in log), encoding="utf-8", newline="\n")


def _pair(records, **kw):
    return _log(records, "rtl", **kw), _log(records, "iss", spin=3, **kw)


def _stub(monkeypatch, verdict="mismatch"):
    """The comparators replaced: these tests are about the runner's own rules."""
    code = {"pass": 0, "mismatch": 1, "incomplete": 3}[verdict]
    monkeypatch.setattr(runner.cmp_, "orchestrator", lambda *a, **k: {
        "verdict": verdict, "findings": [], "unobserved": []})
    monkeypatch.setattr(runner.cmp_, "agent_d", lambda *a, **k: {
        "exit": code, "incomplete_reasons": [], "mismatches": [], "n_mismatches": 0})


def _main(d, programs, *extra, rows=None):
    spike = d / "spike"
    spike.write_bytes(b"stand-in\n")
    out = d / "out.json"
    rc = runner.main([*programs, "--dir", str(d), "--spike", str(spike), "-o", str(out), *extra],
                     rows=rows)
    return rc, json.loads(out.read_text(encoding="utf-8")), out


def _classes(doc, prog, cls):
    return {row for row, per in doc["pairs"][prog]["rows"].items()
            if any(g["class"] == cls for g in per.values())}


# -- the text channel is what it was ------------------------------------------

#: The rows round 2 ran, fixed here so a table that grows does not move the pin.
ROUND2_ROWS = (
    "instr_word", "register_name", "first_register_value", "later_register_write",
    "missing_write_rtl", "missing_write_iss", "extra_write", "x0_nonzero_first",
    "x0_nonzero_not_first", "csr_value", "csr_name", "csr_missing_rtl", "privilege",
    "trap_cause", "trap_missing_rtl", "store_address", "store_data", "store_missing_rtl",
    "store_missing_iss", "spurious_store_declared", "store_dropped_declared",
    "short_log_1", "short_log_20pct", "long_log_1", "long_log_20pct")

#: sha256 of the JSON the round-2 runner (44991e0) writes for the inputs below.
ROUND2_OUTPUT_SHA256 = "e14a1161a19d714fdaedb3f1276264fb8a87efebf6d5d13a28a0d92f1866ade7"


def test_the_text_channels_output_is_byte_identical_to_round_2s(tmp_path, monkeypatch, capsys):
    """Detections, inexpressible rows, errors (`nostore` has no store, so its
    store rows stay errors here) and an unrunnable pair."""
    _stub(monkeypatch)
    monkeypatch.setattr(runner, "_setup_sha", lambda: "0" * 40)
    fields = ("mem_writes", "regs")
    full = [r for r in _full() if not r["trap"]]
    _write(tmp_path, "good", *_pair(full, fields=fields), suffixes=("ibex", "spike"))
    nostore = [dict(r, mem_writes=None) for r in full]
    _write(tmp_path, "nostore", *_pair(nostore, fields=fields), suffixes=("ibex", "spike"))
    rc, doc, out = _main(tmp_path, ["good", "nostore", "absent"], rows=ROUND2_ROWS)
    assert rc == 3
    assert "store_data" in _classes(doc, "nostore", "error")
    assert hashlib.sha256(out.read_bytes()).hexdigest() == ROUND2_OUTPUT_SHA256
    summary = capsys.readouterr().out
    assert re.fullmatch(r"run_mutations: exit 3: 0 missed, 0 allowed, \d+ could not be run -> .*\n",
                        summary), summary


# -- the RVFI channel ----------------------------------------------------------

def test_the_rvfi_channel_runs_every_row_through_both_comparators(tmp_path):
    """The real comparators.  Under a header that lists csrs, priv and trap,
    the text trace's INEXPRESSIBLE list does not apply."""
    _write(tmp_path, "full", *_pair(_full()))
    rc, doc, _ = _main(tmp_path, ["full"], "--channel", "rvfi")
    rows = doc["pairs"]["full"]["rows"]
    assert set(rows) == set(runner.all_rows())
    assert doc["errors"] == [], {r: rows[r.split("/")[1]] for r in doc["errors"]}
    assert not _classes(doc, "full", "inexpressible")
    assert not _classes(doc, "full", "not_applicable")
    for row in ("csr_value", "csr_name", "trap_cause", "trap_missing_rtl", "store_data"):
        assert rows[row]["agent_d"]["class"] == "detected", (row, rows[row])
    assert doc["pairs"]["full"]["base"]["agent_d"]["exit"] == 0, doc["pairs"]["full"]["base"]
    assert doc["channel"] == "rvfi"
    assert set(doc["pairs"]["full"]["inputs"]) == {"rvfi.jsonl", "spike_rvfi.jsonl"}
    assert rc == (1 if doc["missed"] else 0)


def test_not_applicable_is_counted_and_does_not_fail_the_run(tmp_path, monkeypatch, capsys):
    _stub(monkeypatch)
    plain = [r for r in _full() if not r["trap"] and not r["csrs"]]
    _write(tmp_path, "plain", *_pair(plain))
    _write(tmp_path, "full", *_pair(_full()))
    rc, doc, _ = _main(tmp_path, ["plain", "full"], "--channel", "rvfi")
    want = {"csr_value", "csr_name", "csr_missing_rtl", "trap_cause", "trap_missing_rtl"}
    assert _classes(doc, "plain", "not_applicable") == want
    for row in want:
        for got in doc["pairs"]["plain"]["rows"][row].values():
            assert got["class"] == "not_applicable" and got["why"].startswith("no_record:")
            assert "exit" not in got, "a mutant that was never built was run"
    assert rc == 0 and doc["errors"] == [] and doc["missed"] == []
    assert doc["not_applicable"] == sorted(f"plain/{r}/{c}" for r in want for c in COMPARATORS)
    assert doc["not_applicable_counts"] == {"full": 0, "plain": 2 * len(want)}
    assert f"{2 * len(want)} not applicable" in capsys.readouterr().out


def _strip(records, field, value):
    return [dict(r, **{field: copy.deepcopy(value)}) for r in records]


#: row -> a pair with no record of the kind the row changes.
LACKING = {
    **{row: lambda: _strip(_full(), "regs", {}) for row in (
        "register_name", "first_register_value", "later_register_write", "missing_write_rtl",
        "missing_write_iss", "x0_nonzero_first", "x0_nonzero_not_first")},
    "extra_write": lambda: _strip(_full(), "regs", {"x5": "0x00000001"}),
    "csr_value": lambda: _strip(_full(), "csrs", {}),
    "csr_missing_rtl": lambda: _strip(_full(), "csrs", {}),
    "csr_name": lambda: _strip(_full(), "csrs", {"mtvec": "0x00100001"}),
    "trap_cause": lambda: _strip(_full(), "trap", None),
    "trap_missing_rtl": lambda: _strip(_full(), "trap", None),
    **{row: lambda: _strip(_full(), "mem_writes", None) for row in (
        "store_address", "store_data", "store_missing_rtl", "store_missing_iss",
        "store_dropped_declared")},
    "spurious_store_declared": lambda: _strip(_full(), "mem_writes", [dict(STORE)]),
}


def test_the_rows_that_can_be_not_applicable_are_named():
    assert set(runner.RECORD_KINDS) == set(LACKING)
    assert set(LACKING) <= set(runner.all_rows())


@pytest.mark.parametrize("row", sorted(LACKING))
def test_a_row_with_no_record_of_its_kind_is_not_applicable(row):
    records = LACKING[row]()
    rtl, iss = _log(records, "rtl"), _log(records, "iss")
    assert runner.no_record_of_kind(rtl, iss, row)
    # The rule excuses only what really cannot be built.
    with pytest.raises(ValueError):
        runner._mutant(rtl, iss, row)


@pytest.mark.parametrize("row", sorted(LACKING))
def test_a_row_with_a_record_of_its_kind_is_not_excused(row):
    assert runner.no_record_of_kind(*_pair(_full()), row) is None


@pytest.mark.parametrize("side", ["rtl-only", "iss-only"])
def test_a_record_on_one_side_only_is_an_error_not_not_applicable(tmp_path, monkeypatch, side):
    _stub(monkeypatch)
    with_, without = _full(), _strip(_full(), "trap", None)
    rtl, iss = (with_, without) if side == "rtl-only" else (without, with_)
    assert runner.no_record_of_kind(_log(rtl, "rtl"), _log(iss, "iss"), "trap_cause") is None
    if side == "iss-only":       # the mutant picks its record from the RTL log
        _write(tmp_path, "p", _log(rtl, "rtl"), _log(iss, "iss"))
        rc, doc, _ = _main(tmp_path, ["p"], "--channel", "rvfi", rows=["trap_cause"])
        assert rc == 3 and _classes(doc, "p", "error") == {"trap_cause"}


@pytest.mark.parametrize("row,records,fields", [
    # the log is too short for the record the mutant indexes
    ("privilege", lambda: _full()[:2], None),
    # the mutant changes nothing: the first trap is already cause 2
    ("trap_cause", lambda: _strip(_full(), "trap", dict(TRAP, cause="0x00000002")), None),
    # the header does not list the field: that is not "no record of that kind"
    ("trap_cause", _full, ("csrs", "mem_writes", "priv", "regs")),
], ids=["too-short", "changes-nothing", "unlisted-field"])
def test_any_other_inexpressible_case_stays_an_error(tmp_path, monkeypatch, row, records, fields):
    _stub(monkeypatch)
    _write(tmp_path, "p", *_pair(records(), **({"fields": fields} if fields else {})))
    rc, doc, _ = _main(tmp_path, ["p"], "--channel", "rvfi", rows=[row])
    assert rc == 3 and _classes(doc, "p", "error") == {row}, doc["pairs"]["p"]["rows"]
    assert doc["not_applicable"] == []


def test_the_rvfi_channel_reads_only_its_own_files(tmp_path, monkeypatch):
    _stub(monkeypatch)
    _write(tmp_path, "p", *_pair(_full()), suffixes=("ibex", "spike"))
    rc, doc, _ = _main(tmp_path, ["p"], "--channel", "rvfi", rows=["instr_word"])
    assert rc == 3 and "p.rvfi.jsonl" in doc["pairs"]["p"]["error"]


# -- the scripts ---------------------------------------------------------------

def _bash():
    if os.name != "nt":
        return "bash"
    # A bare "bash" resolves to the WSL stub in System32 on Windows runners.
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if "system32" not in d.lower() and (Path(d) / "bash.exe").is_file():
            return str(Path(d) / "bash.exe")
    return r"C:\Program Files\Git\bin\bash.exe"


def _tool(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("#!/usr/bin/env bash\n" + body).encode())
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _sh(script, *args, cwd=REPO_ROOT, **env):
    full = dict(os.environ, **env)
    full.pop("PROGRAMS", None)
    return subprocess.run([_bash(), (VAL / script).as_posix(), *args], cwd=cwd, env=full,
                          capture_output=True, text=True, timeout=120)


def _pin_in(script):
    return re.search(r"^PINNED_SPIKE_SHA256=([0-9a-f]{64})$",
                     (VAL / script).read_text(encoding="utf-8"), re.M).group(1)


def test_the_rvfi_spike_pin_is_the_one_provenance_records():
    page = (VAL / "PROVENANCE.md").read_text(encoding="utf-8")
    recorded = re.findall(r"^\| `/usr/local/bin/spike` \| `([0-9a-f]{64})` \|", page, re.M)
    assert recorded == [_pin_in("run_spike_rvfi.sh")]
    assert _pin_in("run_spike.sh") == _pin_in("run_spike_rvfi.sh")


def _fake_spike(tmp_path, exit_for=""):
    spike = _tool(tmp_path / "spike",
                  'printf "%s\\n" "$*" >&2\n'
                  f'case "${{!#}}" in */{exit_for or "none"}.elf) exit 7;; esac\n')
    return spike, hashlib.sha256(spike.read_bytes()).hexdigest()


def test_run_spike_rvfi_refuses_an_unpinned_binary(tmp_path):
    spike, sha = _fake_spike(tmp_path)
    out = tmp_path / "out"
    proc = _sh("run_spike_rvfi.sh", OUT=out.as_posix(), SPIKE=spike.as_posix())
    assert proc.returncode != 0 and sha in proc.stderr, proc.stderr
    assert not out.exists()


def test_run_spike_rvfi_runs_all_six_programs_with_l_and_the_timer_region(tmp_path):
    spike, sha = _fake_spike(tmp_path)
    out = tmp_path / "out"
    proc = _sh("run_spike_rvfi.sh", "--spike-sha", sha, OUT=out.as_posix(), SPIKE=spike.as_posix())
    assert proc.returncode == 0, proc.stderr
    for name in SIX:
        assert (out / f"{name}.spike_rvfi.log").read_text(encoding="utf-8").split() == [
            "--isa=rv32imc", "--priv=m", "-m0x20000:0x1000,0x30000:0x1000,0x100000:0x100000",
            "--pc=0x100080", "-l", "--log-commits", f"{out.as_posix()}/{name}.elf"]
    assert f"spike_sha256={sha}" in (out / "spike_rvfi.sha256").read_text(encoding="utf-8")
    assert not list(out.glob("*.spike.log")) and not (out / "spike.sha256").exists()


def test_run_spike_rvfi_fails_when_spike_fails_on_a_program(tmp_path):
    spike, sha = _fake_spike(tmp_path, exit_for="muldiv")
    out = tmp_path / "out"
    proc = _sh("run_spike_rvfi.sh", "--spike-sha", sha, OUT=out.as_posix(), SPIKE=spike.as_posix())
    assert proc.returncode != 0 and "muldiv spike rc=7" in proc.stdout, proc.stdout
    assert (out / "irq.spike_rvfi.log").exists(), "the other programs still run"


def test_build_programs_builds_the_four_as_before_and_then_trap_and_irq(tmp_path):
    bin_dir, calls = tmp_path / "bin", tmp_path / "calls"
    _tool(bin_dir / "riscv64-unknown-elf-gcc", 'echo "$*" >> "$CALLS"\n')
    out = (tmp_path / "out").as_posix()
    proc = _sh("build_programs.sh", OUT=out, CALLS=calls.as_posix(),
               PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    assert proc.returncode == 0, proc.stderr
    src = "validation/ibex/programs"
    where = {**{n: src for n in FOUR}, "trap": "validation/ibex/rvfi",
             "irq": "validation/ibex/rvfi"}
    assert calls.read_text(encoding="utf-8").splitlines() == [
        f"-march=rv32im_zicsr -mabi=ilp32 -nostdlib -static -I {src} -T {src}/link.ld "
        f"{where[n]}/{n}.S -o {out}/{n}.elf" for n in SIX]
    assert proc.stdout.splitlines() == [f"{out}/{n}.elf" for n in SIX]


def _sims(tmp_path):
    sim = ("echo 'text trace' > trace_core_00000000.log\n"
           "cat \"$EVENTS\" > rvfi_events.jsonl\n")
    base = tmp_path / "work/ibex/build/lowrisc_ibex_ibex_simple_system_0/sim-verilator"
    os.utime(_tool(base / "Vibex_simple_system", sim), (1, 1))
    _tool(tmp_path / "work/ibex_rvfi/Vibex_simple_system", sim)
    (tmp_path / "out").mkdir()
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps({
        "ev": "retire", "pc": "0x00100080", "insn": "0x00000013", "mode": 3, "trap": 0,
        "rd_addr": 0, "rd_wdata": "0x00000000", "mem_wmask": 0, "mem_addr": "0x00000000",
        "mem_wdata": "0x00000000"}) + "\n", encoding="utf-8")
    return {"OUT": "out", "EVENTS": events.as_posix(), "PYTHON": Path(sys.executable).as_posix()}


@pytest.mark.parametrize("args,names,suffix", [
    (("--rvfi",), SIX, ".rvfi.jsonl"),
    ((), FOUR, ".ibex.log"),
], ids=["rvfi-six", "text-four"])
def test_run_ibex_default_programs(tmp_path, args, names, suffix):
    env = _sims(tmp_path)
    proc = _sh("run_ibex.sh", *args, cwd=tmp_path, **env)
    assert proc.returncode == 0, proc.stderr
    assert [line.split()[0] for line in proc.stdout.splitlines()] == list(names)
    assert sorted(p.name for p in (tmp_path / "out").glob(f"*{suffix}")) == sorted(
        f"{n}{suffix}" for n in names)
