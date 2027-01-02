"""A run whose program end was never observed is incomplete, never a pass (#283).

Two logs that end together, with no terminal self-loop (`j .`) on either side
and no halt the DUT declared and the logs bear out, may both have been cut at
the same point: a timeout, an instruction limit, a truncated file.  Whatever
was compared agreed, but the program was not seen to finish, so both
comparators say incomplete (exit 3, `program_end_not_observed`).  Two empty
logs are the limiting case.

What still holds: a finding outranks incomplete; a self-loop on both sides and
a declared halt the logs bear out still pass; a declaration the logs
contradict is still a finding; an RTL interrupt is still incomplete for its own
reason (#191) and for nothing else.

Each case runs both comparators the way validation/ibex/compare.py runs them:
the orchestrator through `SpikeISS._compare_results`, AGENT_D through its CLI.
"""
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from log_ending import with_ending  # noqa: E402

REASON = "program_end_not_observed"
IRQ_REASON = "interrupt_timing_not_modelled"
HALT = "0x00020008"
DECLARED = {"reason": "halt_write", "addr": HALT}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cmp_ = _load("program_end_ibex_compare", REPO_ROOT / "validation" / "ibex" / "compare.py")


def _r(i, **over):
    e = dict(schema_version="2.1.0", hart=0, seq=i, pc=f"0x{0x80000000 + 4 * i:08x}",
             instr="0x00000013", priv="M", trap=None, regs={}, csrs={}, mem_writes=[])
    e.update(over)
    return e


def _log(n=5):
    return [_r(i) for i in range(n)]


def _halt_store(i):
    return _r(i, instr="0x00a02423", mem_writes=[{"addr": HALT, "size": 4, "data": "0x00000001"}])


def _both(tmp_path, rtl, iss, rtl_ended=None):
    o = cmp_.orchestrator(copy.deepcopy(rtl), copy.deepcopy(iss), tmp_path / "o", rtl_ended)
    a = cmp_.agent_d(copy.deepcopy(rtl), copy.deepcopy(iss), tmp_path, rtl_ended=rtl_ended)
    return o, a


def _incomplete_for(o, a, reason):
    assert (o["verdict"], o["findings"]) == ("incomplete", []), o
    assert reason in o["unobserved"], o
    assert (a["exit"], a.get("n_mismatches")) == (3, 0), a
    assert reason in a["incomplete_reasons"], a


# ── no ending: incomplete ────────────────────────────────────────────────────

def test_logs_cut_at_the_same_point_are_incomplete(tmp_path):
    _incomplete_for(*_both(tmp_path, _log(), _log()), REASON)


def test_a_passing_run_cut_short_on_both_sides_is_incomplete(tmp_path):
    rtl, iss = with_ending(_log(8), _log(8))
    _incomplete_for(*_both(tmp_path, rtl[:5], iss[:5]), REASON)


def test_two_empty_logs_are_incomplete(tmp_path):
    _incomplete_for(*_both(tmp_path, [], []), REASON)


def test_a_false_declaration_with_no_loop_is_not_an_ending(tmp_path):
    """A declaration that names a store the last RTL entry is not: a finding, never a pass."""
    o, a = _both(tmp_path, _log(), _log(), DECLARED)
    assert o["verdict"] == "mismatch", o
    assert a["exit"] == 1, a


def test_a_declared_halt_the_iss_does_not_end_on_is_not_an_ending(tmp_path):
    """The RTL ends on the halt store, the ISS log does not report stores at all
    and has no loop: the ISS side never showed the program ending."""
    rtl = _log(4) + [_halt_store(4)]
    iss = [{k: v for k, v in e.items() if k != "mem_writes"} for e in rtl]
    o, a = _both(tmp_path, rtl, iss, DECLARED)
    _incomplete_for(o, a, REASON)


# ── a real ending: pass ─────────────────────────────────────────────────────

def test_a_terminal_self_loop_on_both_sides_passes(tmp_path):
    o, a = _both(tmp_path, *with_ending(_log(), _log()))
    assert (o["verdict"], o["unobserved"]) == ("pass", []), o
    assert a["exit"] == 0, a


def test_a_declared_halt_both_logs_end_on_passes(tmp_path):
    rtl = _log(4) + [_halt_store(4)]
    o, a = _both(tmp_path, rtl, copy.deepcopy(rtl), DECLARED)
    assert (o["verdict"], o["unobserved"]) == ("pass", []), o
    assert a["exit"] == 0, a


def test_the_helper_gives_the_iss_the_loop_pc_twice():
    rtl, iss = with_ending(_log(), _log())
    assert iss[-1]["pc"] == iss[-2]["pc"] == rtl[-1]["pc"] == rtl[-2]["pc"]
    assert iss[-1]["instr"] == "0x0000006f"
    assert with_ending(_log(3), _log(4)) == (_log(3), _log(4)), "unequal pairs are not completed"


# ── what outranks or replaces the rule ──────────────────────────────────────

def test_a_finding_in_logs_with_no_ending_is_still_a_finding(tmp_path):
    rtl, iss = _log(), _log()
    rtl[2]["regs"] = {"x5": "0x00000001"}
    iss[2]["regs"] = {"x5": "0x00000002"}
    o, a = _both(tmp_path, rtl, iss)
    assert o["verdict"] == "mismatch", o
    assert a["exit"] == 1, a


def test_an_rtl_interrupt_is_incomplete_for_the_interrupt_only(tmp_path):
    rtl = _log(2) + [_r(2, instr="", trap={"cause": "0x80000007", "epc": "0x80000008"})]
    o, a = _both(tmp_path, rtl, _log(3))
    _incomplete_for(o, a, IRQ_REASON)
    assert REASON not in o["unobserved"] and REASON not in a["incomplete_reasons"], (o, a)


@pytest.mark.parametrize("n", [1, 3])
def test_short_clean_runs_pass_once_they_end(tmp_path, n):
    o, a = _both(tmp_path, *with_ending(_log(n), _log(n)))
    assert o["verdict"] == "pass" and a["exit"] == 0, (o, a)


# ── validation/ibex/compare.py's views of the recorded Ibex runs ─────────────

PROGRAMS = ("arith_branch", "csr", "loadstore", "muldiv")
#: The fields the Ibex trace cannot report, skipped as the validation runs them.
IBEX_SKIPS = ("--skip-fields", "privilege", "csr_writes", "trap")


def _ibex_pair(prog):
    val = REPO_ROOT / "validation" / "ibex"
    ibex = _load(f"pe_trace_{prog}", val / "trace_to_commitlog.py")
    spike = _load(f"pe_spike_{prog}", val / "spike_to_commitlog.py")
    fix = val / "fixtures"
    return (ibex.declared_log(ibex.convert_file(str(fix / f"{prog}.ibex.log"))),
            spike.declared_log(spike.convert((fix / f"{prog}.spike.log").read_text(encoding="utf-8"),
                                             fix / f"{prog}.elf")))


@pytest.mark.parametrize("prog", PROGRAMS)
def test_every_cut_view_of_a_recorded_ibex_run_passes(prog):
    """The view cut at the ISS loop and the view cut at the halt store both end
    with no loop left; the Ibex declared halt is what shows the program ended."""
    res = cmp_.compare_pair(*_ibex_pair(prog), IBEX_SKIPS)
    for view in ("agent_d_raw", "agent_d_cut", "agent_d_at_halt"):
        assert res[view]["exit"] == 0, (prog, view, res[view])


@pytest.mark.parametrize("prog", PROGRAMS)
def test_the_cut_view_does_not_pass_an_rtl_log_that_misses_the_halt_store(prog):
    """The RTL log stops one record before its halt store.  No view may pass."""
    rtl, iss = _ibex_pair(prog)
    res = cmp_.compare_pair(rtl[:-1], iss, IBEX_SKIPS)
    for view in ("orchestrator", "agent_d_raw", "agent_d_cut"):
        v = res[view]
        assert v.get("verdict", {0: "pass"}.get(v.get("exit"))) != "pass", (prog, view, v)


# ── one log empty: never a pass (the orchestrator) ───────────────────────────

@pytest.mark.parametrize("side", ["rtl", "iss"])
def test_the_orchestrator_calls_one_empty_log_incomplete(tmp_path, side):
    rtl, iss = with_ending(_log(), _log())
    if side == "rtl":
        rtl = []
    else:
        iss = []
    o = cmp_.orchestrator(rtl, iss, tmp_path / "o")
    assert (o["verdict"], o["findings"]) == ("incomplete", []), o
    assert REASON in o["unobserved"], o


# ── a repeat mid-log is not the program's end ───────────────────────────────

def _repeat_at(k, n=8):
    """n records where record k+1 repeats record k's PC (say, a retried
    instruction), and the log then runs on to other PCs and stops."""
    log = _log(n)
    for e in log[k + 1:]:
        e["pc"] = f"0x{int(e['pc'], 16) - 4:08x}"
    return log


@pytest.mark.parametrize("k", [0, 2, 5])
def test_a_mid_log_repeat_then_a_cut_is_incomplete(tmp_path, k):
    """Two records at one PC that the log then leaves are not a terminal loop."""
    log = _repeat_at(k)
    assert log[k]["pc"] == log[k + 1]["pc"] != log[-1]["pc"]
    _incomplete_for(*_both(tmp_path, log, copy.deepcopy(log)), REASON)


def test_a_loop_the_log_then_leaves_is_not_an_ending(tmp_path):
    """The loop PC twice, then one record at another PC: the log did not end in the loop."""
    rtl, iss = with_ending(_log(), _log())
    tail = _r(len(rtl))
    rtl, iss = rtl + [copy.deepcopy(tail)], iss + [copy.deepcopy(tail)]
    _incomplete_for(*_both(tmp_path, rtl, iss), REASON)


def test_the_orchestrator_rule_on_its_own():
    import ava_patched as ap
    log = _repeat_at(2)
    assert ap.program_end_not_observed(log, copy.deepcopy(log)) is True
    rtl, iss = with_ending(_log(), _log())
    assert ap.program_end_not_observed(rtl, iss) is False
