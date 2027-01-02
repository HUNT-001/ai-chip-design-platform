"""A Spike run that did not end normally is incomplete, never an RTL bug (#287).

`SpikeISS._simulate_iss` accepted any Spike exit status.  It only logged a
warning for codes other than 0 and 1, and said nothing at all for 1 or for a
signal.  Spike exits with the program's tohost code (tohost=1 exits 0, tohost=3
exits 1, as AGENT_C/run_iss.py says), so 0 is the only normal end.  A run killed
by a signal, or one that exited with anything else, may have stopped part way
through its log.  Comparing that partial log against the RTL then reported the
missing tail as an RTL length mismatch.

Spike here is a script that prints a real recorded `--log-commits -l` log
(tests/fixtures/spike/csr_trap) to stderr, all of it or the first part, then
exits with a chosen code or kills itself with a signal.  So `_simulate_iss`
starts a real process and reads its real exit status.
"""
import asyncio
import os
import signal
import stat
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import ava_patched  # noqa: E402

FIX = REPO_ROOT / "tests" / "fixtures" / "spike"
ELF = FIX / "csr_trap.elf"
LOG = (FIX / "csr_trap.log").read_text(encoding="utf-8")

#: Log lines Spike prints before it stops: 15 records, short of the
#: program's `j .` at record 27 (the rest of the recording is Spike spinning there).
PARTIAL_LINES = 40

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stub Spike is a shebang script")


def _stub(tmp_path, *, exit_code=0, kill=None, lines=None):
    text = LOG if lines is None else "".join(LOG.splitlines(keepends=True)[:lines])
    end = (f"import os, signal\nos.kill(os.getpid(), signal.{kill})\n" if kill
           else f"sys.exit({exit_code})\n")
    path = tmp_path / f"spike_{kill or exit_code}_{lines}.py"
    path.write_text(f"#!{sys.executable}\nimport sys\nsys.stderr.write({text!r})\nsys.stderr.flush()\n{end}",
                    encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _iss(tmp_path, stub):
    sim = ava_patched.SpikeISS(timeout=60, run_dir=tmp_path / "run", spike_binary=str(stub))
    (tmp_path / "run").mkdir(exist_ok=True)
    return asyncio.run(sim._simulate_iss(None, None, {"elf_path": str(ELF)}))


def _tandem(tmp_path, rtl_log, stub):
    """run_tandem with the RTL side stubbed to `rtl_log`, the ISS side a real (stub) Spike."""
    sim = ava_patched.SpikeISS(timeout=60, run_dir=tmp_path / "run", spike_binary=str(stub))
    (tmp_path / "run").mkdir(exist_ok=True)

    async def _rtl(self, tb_suite, semantic_map):
        return {"cycles": 1, "instructions": len(rtl_log), "commit_log": list(rtl_log),
                "state_snapshots": [], "seed": 1, "returncode": 0}

    sim._simulate_rtl = _rtl.__get__(sim)
    return asyncio.run(sim.run_tandem({"elf_path": str(ELF), "seed": 1},
                                      ava_patched.SemanticMap(dut_module="riscv_core")))


def _full_log(tmp_path):
    res = _iss(tmp_path / "full", _stub(tmp_path, exit_code=0))
    assert res["commit_log"] and not res.get("incomplete_reasons"), res.get("incomplete_reasons")
    return res["commit_log"]


# ── what _simulate_iss reports ───────────────────────────────────────────────

def test_a_normal_exit_reports_nothing(tmp_path):
    """The control: the same stub with exit 0 is a clean ISS run."""
    res = _iss(tmp_path, _stub(tmp_path, exit_code=0))
    assert res["commit_log"] and res.get("incomplete_reasons") == [], res.get("incomplete_reasons")


@pytest.mark.parametrize("code", [1, 2, 3, 255])
def test_a_nonzero_exit_is_named(tmp_path, code):
    res = _iss(tmp_path, _stub(tmp_path, exit_code=code))
    assert f"iss_simulation:exit_{code}" in res["incomplete_reasons"], res["incomplete_reasons"]


@pytest.mark.parametrize("sig", ["SIGKILL", "SIGSEGV", "SIGABRT"])
def test_a_spike_killed_by_a_signal_is_named(tmp_path, sig):
    res = _iss(tmp_path, _stub(tmp_path, kill=sig))
    n = int(getattr(signal, sig))
    assert f"iss_simulation:killed_by_signal_{n}" in res["incomplete_reasons"], res["incomplete_reasons"]


# ── the run: incomplete, and the partial log is not an RTL bug ───────────────

def test_control_a_full_spike_log_against_the_same_rtl_log_is_clean(tmp_path):
    r = _tandem(tmp_path, _full_log(tmp_path), _stub(tmp_path, exit_code=0))
    assert r.bugs == [] and r.metadata["unobserved"] == [], (r.bugs, r.metadata["unobserved"])


@pytest.mark.parametrize("end", [{"exit_code": 1}, {"exit_code": 2}, {"kill": "SIGKILL"}, {"kill": "SIGSEGV"}],
                         ids=["exit_1", "exit_2", "SIGKILL", "SIGSEGV"])
def test_a_partial_spike_log_is_incomplete_not_an_rtl_bug(tmp_path, end):
    """Spike stops before the program's end, in a log the RTL ran to its end."""
    rtl = _full_log(tmp_path)
    partial = _iss(tmp_path / "partial", _stub(tmp_path, lines=PARTIAL_LINES))["commit_log"]
    assert 0 < len(partial) < ava_patched.terminal_self_loop(rtl), "the cut must fall before `j .`"
    r = _tandem(tmp_path, rtl, _stub(tmp_path, lines=PARTIAL_LINES, **end))
    assert r.bugs == [], [b.get("description") for b in r.bugs][:3]
    reasons = r.metadata["unobserved"]
    assert any(u.startswith("iss_simulation:") for u in reasons), reasons
    status = ava_patched.verdict_from_reports(ava_patched.with_unobserved({}, reasons), r.bugs)
    assert ava_patched.exit_code_for_status(status) == 3, status


# ── the records both logs have are still compared ───────────────────────────
#
# Spike's last record may be partly written, so it is left out; everything
# before it that the RTL log also has is compared.  A mismatch there is a
# finding (failed/1) and the exit reason is still recorded.  Lengths and the
# program's end are not findings, since Spike may have stopped early.

WRONG = {"x6": "0x00000bad"}


def _status(r):
    reasons = r.metadata["unobserved"]
    return ava_patched.exit_code_for_status(
        ava_patched.verdict_from_reports(ava_patched.with_unobserved({}, reasons), r.bugs))


def _wrong_reg_at_3(rtl):
    rtl = [dict(e) for e in rtl]
    assert rtl[3]["regs"] == {"x6": "0x00006000"}
    rtl[3]["regs"] = dict(WRONG)
    return rtl


ENDS = [{"exit_code": 1}, {"kill": "SIGKILL"}]


@pytest.mark.parametrize("lines", [None, PARTIAL_LINES], ids=["full", "partial"])
@pytest.mark.parametrize("end", ENDS, ids=["exit_1", "SIGKILL"])
def test_a_wrong_register_before_spike_stops_is_a_finding(tmp_path, end, lines):
    rtl = _wrong_reg_at_3(_full_log(tmp_path))
    r = _tandem(tmp_path, rtl, _stub(tmp_path, lines=lines, **end))
    assert r.bugs, "the register mismatch at record 3 was not reported"
    assert all("x6" in str(b) or "reg" in str(b.get("type", "")).lower() for b in r.bugs), r.bugs
    assert not any("length" in str(b).lower() or "more entries" in str(b) for b in r.bugs), r.bugs
    assert any(u.startswith("iss_simulation:") for u in r.metadata["unobserved"]), r.metadata["unobserved"]
    assert _status(r) == 1


@pytest.mark.parametrize("end", ENDS, ids=["exit_1", "SIGKILL"])
def test_a_clean_partial_log_is_incomplete_after_it_is_compared(tmp_path, end):
    partial = _iss(tmp_path / "p", _stub(tmp_path, lines=PARTIAL_LINES))["commit_log"]
    r = _tandem(tmp_path, _full_log(tmp_path), _stub(tmp_path, lines=PARTIAL_LINES, **end))
    assert r.bugs == [] and _status(r) == 3, (r.bugs, r.metadata["unobserved"])
    said = [w for w in r.warnings if "Spike did not exit normally" in w]
    assert said and f"compared the {len(partial) - 1} records" in said[0], r.warnings


def test_spikes_last_record_is_not_compared(tmp_path):
    """The RTL differs only at the last record Spike printed: not a finding."""
    partial = _iss(tmp_path / "p", _stub(tmp_path, lines=PARTIAL_LINES))["commit_log"]
    rtl = [dict(e) for e in _full_log(tmp_path)]
    last = len(partial) - 1
    rtl[last]["regs"] = {"x31": "0x0000dead"}
    r = _tandem(tmp_path, rtl, _stub(tmp_path, lines=PARTIAL_LINES, exit_code=1))
    assert r.bugs == [] and _status(r) == 3, r.bugs
