"""AGENT_C's Spike log handling, on real Spike logs (#197).

AGENT_C used to have its own Spike parser, spike_parser.py, the third one in
the repo.  It was tested only on hand-written snippets in the shape it
expected, and on a real `--log-commits -l` log it merged commits, put a trap
on the instruction before the trapping one, and wrote records the 2.2.0
schema rejects.  run_iss now writes its log through
validation/ibex/spike_to_commitlog, so there is one Spike parser
(AGENT_F.coverage_pipeline.parse_spike_log), and these tests hold run_iss to
it.  The file keeps its name because CI and run_tests.sh list it by path.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# ── #197: run_iss on real Spike logs ─────────────────────────────────────────
#
# These run run_iss itself, both entry points, on the committed Spike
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
    # The child's console text is in its locale encoding (cp1252 on Windows),
    # so decode leniently: the only line read here is RESULT, which json.dumps
    # keeps ASCII.
    proc = subprocess.run([sys.executable, str(script), str(_REPO), str(tmp_path / "run")],
                          cwd=_REPO, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    lines = [l for l in proc.stdout.splitlines() if l.startswith("RESULT ")]
    assert proc.returncode == 0 and lines, proc.stderr[-3000:]
    res = json.loads(lines[-1][len("RESULT "):])
    assert res == {"rc": 0, "valid": True, "records": len(_reference("csr_trap")),
                   "errors": []}

