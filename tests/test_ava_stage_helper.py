"""#10 (part): a pipeline stage that fails must not read as a pass (ava_patched).

``AVA._run_extended_pipeline`` runs about 55 stages, and each wraps its work in
``except Exception`` + ``logger.warning`` + carry on. A stage that could not run
leaves no report, and the verdict (#40, #43) is folded from reports and recorded
exit codes, so a stage that died looked exactly like a stage that found nothing.

The contract, from the issue and from the verdict convention #43 set up
(``status`` "completed"/0, "failed"/1, "incomplete"/3, where incomplete means
"could not verify"):

(a) a stage that fails for an environmental reason (OSError here) makes the run
    "incomplete" / exit 3, never "completed", and the stages after it still run;
(b) a programming error (TypeError) raised by a stage propagates; and
(c) a stage that works still passes.

Three stages of different shape are covered; the others follow in later PRs:

* ``agent_j``  -- Agents I-L, called through the ``_call`` wrapper;
* ``contracts`` -- a class-invoked gating verifier that writes a report;
* ``power``    -- one of the ten module verifiers in the shared loop.

Only the simulator and the commit-log source are stubbed. The failing input is
the one injected exception. Each (a) case also counts the stage after the one
that failed, and every injection counts its own calls and asserts it was
reached, so a setup that never gets there fails as a setup error.
"""
import asyncio
import importlib
import json
import logging
import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from log_ending import ended, with_ending  # noqa: E402,F401
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import ava_patched
from ava_patched import AVA, SpikeISS

RTL = """
module riscv_core (
    input  wire        clk,
    input  wire        rst,
    input  wire [31:0] instr_in,
    output reg  [31:0] data_out
);
    reg [31:0] fetch_pc;
    reg [31:0] decode_instr;
endmodule
"""

_COVERAGE_OK = {"lines_hit": 196, "total_lines": 200,
                "branches_hit": 94, "total_branches": 100}

REC = {"schema_version": "2.1.0", "seq": 0, "pc": "0x80000000",
       "insn": "0x00000013", "disasm": "addi x5,x0,1",
       "regs": {"x5": "0x1"}, "csrs": {}, "reads": [], "writes": [],
       "trap": None}


async def _good_sim(self, tb_suite, semantic_map):
    return {
        "cycles": 1000, "instructions": 900,
        "coverage_data": dict(_COVERAGE_OK),
        "performance": {"ipc": 0.9, "branch_predictions": 100, "branch_correct": 95},
        "commit_log": ended([dict(_OBSERVED)]), "state_snapshots": [], "seed": 1,
    }


# Both simulators must have observed something, or the run is `incomplete` (#138).
_OBSERVED = {"pc": "0x80000000", "instr": "0x00000013", "regs": {}}


async def _good_iss(self, semantic_map, stimulus, tb_suite):
    return {"instructions": 1, "commit_log": ended([dict(_OBSERVED)]), "seed": 1}


def _save_one_record(self, run_dir, results):
    """One identical record on both sides, so every log-gated stage is reached."""
    line = "".join(json.dumps(e) + "\n" for e in ended([dict(REC)]))
    rtl, iss = run_dir / "rtl_commit.jsonl", run_dir / "iss_commit.jsonl"
    rtl.write_text(line, encoding="utf-8")
    iss.write_text(line, encoding="utf-8")
    return rtl, iss


@pytest.fixture(autouse=True)
def _stubs(monkeypatch):
    monkeypatch.setattr(SpikeISS, "_simulate_rtl", _good_sim)
    monkeypatch.setattr(SpikeISS, "_simulate_iss", _good_iss)
    monkeypatch.setattr(AVA, "_save_commit_logs", _save_one_record)
    # The real contracts flag this one-record log, which would make every run
    # "failed" and hide the verdict under test; the stage is stubbed to a clean
    # result unless a case replaces it.
    if ava_patched._contract is not None:
        monkeypatch.setattr(ava_patched._contract, "ContractRunner",
                            lambda: _Contract(None, {"n": 0}))


def _run(tmp_path, label="r"):
    ava = AVA(enable_llm=False, timeout=30, target_coverage=90.0,
              run_base_dir=str(tmp_path / label), enable_database=False)
    return asyncio.run(ava.generate_suite(
        rtl_spec=RTL, microarch="in_order", seed=42, save_results=False))


def _exit_code(result):
    return ava_patched.exit_code_for_status(result["status"])


def _chain(exc):
    while exc is not None:
        yield exc
        exc = exc.__cause__ or exc.__context__


def _counting_module_fn(calls, rc=0):
    def fn(manifest_path, *a, **k):
        calls["n"] += 1
        return rc
    return fn


def _raiser(exc, calls):
    def raiser(*a, **k):
        calls["n"] += 1
        raise exc("injected by test")
    return raiser


class _Contract:
    """Stands in for ContractRunner."""
    def __init__(self, exc=None, calls=None):
        self.exc, self.calls = exc, calls

    def check(self, rtl_log, iss_log):
        self.calls["n"] += 1
        if self.exc:
            raise self.exc("injected by test")
        return {"total_violations": 0, "pass": True}


def _inject(monkeypatch, stage, exc):
    """Make `stage` raise `exc`; return (its call counter, the counter of the
    stage that runs after it)."""
    hit, after = {"n": 0}, {"n": 0}
    if stage == "agent_j":
        if ava_patched._agent_j is None or ava_patched._agent_k is None:
            pytest.skip("Agents J/K not importable")
        monkeypatch.setattr(ava_patched._agent_j, "run_from_manifest", _raiser(exc, hit))
        monkeypatch.setattr(ava_patched._agent_k, "run_from_manifest",
                            _counting_module_fn(after))
    elif stage == "contracts":
        if ava_patched._contract is None or ava_patched._temporal is None:
            pytest.skip("contract/temporal checkers not importable")
        monkeypatch.setattr(ava_patched._contract, "ContractRunner",
                            lambda: _Contract(exc, hit))
        monkeypatch.setattr(ava_patched._temporal, "TemporalChecker",
                            lambda *a, **k: type("T", (), {"run": lambda s: (
                                after.__setitem__("n", after["n"] + 1) or
                                {"total_violations": 0, "pass": True})})())
    elif stage == "power":
        if ava_patched._power is None or ava_patched._cdc is None:
            pytest.skip("power/cdc verifiers not importable")
        monkeypatch.setattr(ava_patched._power, "run_from_manifest", _raiser(exc, hit))
        monkeypatch.setattr(ava_patched._cdc, "run_from_manifest",
                            _counting_module_fn(after))
    else:                                                   # pragma: no cover
        raise AssertionError(stage)
    return hit, after


STAGES = ["agent_j", "contracts", "power"]


def test_clean_run_still_passes(tmp_path):
    """(c) The control: with the one-record logs every stage is reached and the
    run is still a pass, so a verdict that fails everything cannot satisfy (a)."""
    result = _run(tmp_path)
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("stage", STAGES)
def test_stage_that_works_still_passes(tmp_path, monkeypatch, stage):
    """(c) per stage: the same stub that will raise below, here returning cleanly."""
    hit, after = {"n": 0}, {"n": 0}
    if stage == "agent_j":
        monkeypatch.setattr(ava_patched._agent_j, "run_from_manifest",
                            _counting_module_fn(hit))
    elif stage == "contracts":
        monkeypatch.setattr(ava_patched._contract, "ContractRunner",
                            lambda: _Contract(None, hit))
    else:
        monkeypatch.setattr(ava_patched._power, "run_from_manifest",
                            _counting_module_fn(hit))
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("stage", STAGES)
def test_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, stage):
    hit, after = _inject(monkeypatch, stage, OSError)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert result["status"] == "incomplete", (
        f"stage {stage!r} raised OSError and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    assert after["n"] >= 1, "the stage after the failure did not run"


@pytest.mark.parametrize("stage", STAGES)
def test_stage_failing_with_a_programming_error_propagates(tmp_path, monkeypatch, stage):
    hit, _ = _inject(monkeypatch, stage, TypeError)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)


# ── batch 1: the next eight stages ────────────────────────────────────────────
#
# Each is a class-invoked verifier: `Cls(rtl_log, iss_log).run()` returns a report
# dict.  The stage that runs after it (`after`) is stubbed to count its calls.

class _RunStub:
    """Stands in for a verifier class: `Cls(...).run()`."""
    def __init__(self, calls, exc=None):
        self.calls, self.exc = calls, exc

    def __call__(self, *a, **k):
        return self

    def run(self):
        self.calls["n"] += 1
        if self.exc:
            raise self.exc("injected by test")
        return {"total_violations": 0, "pass": True, "band": "CLEAN"}


BATCH1 = [  # (module attr, class, stage that runs after it)
    ("_intent",    "IntentChecker",     ("_temporal",  "TemporalChecker")),
    ("_temporal",  "TemporalChecker",   ("_atomics",   "AtomicsVerifier")),
    ("_atomics",   "AtomicsVerifier",   ("_csr",       "CSRVerifier")),
    ("_csr",       "CSRVerifier",       ("_rvc",       "RVCVerifier")),
    ("_rvc",       "RVCVerifier",       ("_fp",        "FPVerifier")),
    ("_fp",        "FPVerifier",        ("_bitmanip",  "BitmanipVerifier")),
    ("_bitmanip",  "BitmanipVerifier",  ("_privilege", "PrivilegeVerifier")),
    ("_privilege", "PrivilegeVerifier", ("_pipeline",  "PipelineVerifier")),
]
BATCH1_IDS = [b[0].lstrip("_") for b in BATCH1]


def _stub_pair(monkeypatch, spec, exc):
    attr, cls, (after_attr, after_cls) = spec
    mod, after_mod = getattr(ava_patched, attr), getattr(ava_patched, after_attr)
    if mod is None or after_mod is None:
        pytest.skip(f"{attr}/{after_attr} not importable")
    hit, after = {"n": 0}, {"n": 0}
    monkeypatch.setattr(mod, cls, _RunStub(hit, exc))
    monkeypatch.setattr(after_mod, after_cls, _RunStub(after))
    return hit, after


@pytest.mark.parametrize("spec", BATCH1, ids=BATCH1_IDS)
def test_batch1_stage_that_works_still_passes(tmp_path, monkeypatch, spec):
    hit, after = _stub_pair(monkeypatch, spec, None)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("spec", BATCH1, ids=BATCH1_IDS)
def test_batch1_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, spec):
    hit, after = _stub_pair(monkeypatch, spec, OSError)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert result["status"] == "incomplete", (
        f"stage {spec[0]!r} raised OSError and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    assert after["n"] >= 1, "the stage after the failure did not run"


@pytest.mark.parametrize("spec", BATCH1, ids=BATCH1_IDS)
def test_batch1_stage_failing_with_a_programming_error_propagates(
        tmp_path, monkeypatch, spec):
    hit, _ = _stub_pair(monkeypatch, spec, TypeError)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)


# ── batch 2: the next fourteen stages ─────────────────────────────────────────
#
# Eleven are class-invoked (`Cls(rtl_log, ...).run()`), three are modules driven
# through `run_from_manifest` (vaes, vsha, vsm3).  `after` is the stage that runs
# next; it is stubbed to count its calls.

def _stub_stage(monkeypatch, target, calls, exc):
    attr, kind, name = target
    mod = getattr(ava_patched, attr)
    if mod is None:
        pytest.skip(f"{attr} not importable")
    if kind == "cls":
        monkeypatch.setattr(mod, name, _RunStub(calls, exc))
    else:
        monkeypatch.setattr(mod, name, _raiser(exc, calls) if exc
                            else _counting_module_fn(calls))


BATCH2 = [  # (stage, the stage that runs after it)
    (("_vm",        "cls", "VMVerifier"),            ("_tlb",       "cls", "TLBVerifier")),
    (("_tlb",       "cls", "TLBVerifier"),           ("_pipeline",  "cls", "PipelineVerifier")),
    (("_pipeline",  "cls", "PipelineVerifier"),      ("_branchp",   "cls", "BranchPredictorVerifier")),
    (("_branchp",   "cls", "BranchPredictorVerifier"), ("_vector",  "cls", "VectorVerifier")),
    (("_vector",    "cls", "VectorVerifier"),        ("_perfcnt",   "cls", "PerfCounterVerifier")),
    (("_perfcnt",   "cls", "PerfCounterVerifier"),   ("_ooo",       "cls", "OOOVerifier")),
    (("_ooo",       "cls", "OOOVerifier"),           ("_lsq",       "cls", "LSQVerifier")),
    (("_lsq",       "cls", "LSQVerifier"),           ("_crypto",    "cls", "CryptoVerifier")),
    (("_crypto",    "cls", "CryptoVerifier"),        ("_aes",       "cls", "AESVerifier")),
    (("_aes",       "cls", "AESVerifier"),           ("_sm4",       "cls", "SM4Verifier")),
    (("_sm4",       "cls", "SM4Verifier"),           ("_vaes",      "fn", "run_from_manifest")),
    (("_vaes",      "fn",  "run_from_manifest"),     ("_vsha",      "fn", "run_from_manifest")),
    (("_vsha",      "fn",  "run_from_manifest"),     ("_vsm3",      "fn", "run_from_manifest")),
    (("_vsm3",      "fn",  "run_from_manifest"),     ("_vaeskf",    "fn", "run_from_manifest")),
]
BATCH2_IDS = [b[0][0].lstrip("_") for b in BATCH2]


def _stub_pair2(monkeypatch, spec, exc):
    stage, after_stage = spec
    hit, after = {"n": 0}, {"n": 0}
    _stub_stage(monkeypatch, stage, hit, exc)
    _stub_stage(monkeypatch, after_stage, after, None)
    return hit, after


@pytest.mark.parametrize("spec", BATCH2, ids=BATCH2_IDS)
def test_batch2_stage_that_works_still_passes(tmp_path, monkeypatch, spec):
    hit, after = _stub_pair2(monkeypatch, spec, None)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("spec", BATCH2, ids=BATCH2_IDS)
def test_batch2_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, spec):
    hit, after = _stub_pair2(monkeypatch, spec, OSError)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert result["status"] == "incomplete", (
        f"stage {spec[0][0]!r} raised OSError and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    assert after["n"] >= 1, "the stage after the failure did not run"


@pytest.mark.parametrize("spec", BATCH2, ids=BATCH2_IDS)
def test_batch2_stage_failing_with_a_programming_error_propagates(
        tmp_path, monkeypatch, spec):
    hit, _ = _stub_pair2(monkeypatch, spec, TypeError)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)


# ── batch 3: the next fourteen stages ─────────────────────────────────────────
#
# Eleven modules driven through `run_from_manifest`, then the cache, bus and
# fault-injection stages, which are class-invoked.  The bus stage only runs a
# verifier if `_extract_bus` finds transactions, so that is stubbed to find one;
# the fault campaign's `run` takes an argument.  `after` is the stage that runs
# next; it is stubbed to count its calls.

class _RunAnyStub(_RunStub):
    def run(self, *a, **k):
        return _RunStub.run(self)


def _stub_stage3(monkeypatch, target, calls, exc):
    attr, kind, name = target
    mod = getattr(ava_patched, attr)
    if mod is None:
        pytest.skip(f"{attr} not importable")
    if kind == "fn":
        monkeypatch.setattr(mod, name, _raiser(exc, calls) if exc
                            else _counting_module_fn(calls))
        return
    if kind == "bus":
        monkeypatch.setattr(mod, "_extract_bus", lambda rtl_log: ["txn"])
    monkeypatch.setattr(mod, name, _RunAnyStub(calls, exc))


_FN = "run_from_manifest"
BATCH3 = [  # (stage, the stage that runs after it)
    (("_vaeskf",    "fn", _FN), ("_vsm4",      "fn", _FN)),
    (("_vsm4",      "fn", _FN), ("_vghash",    "fn", _FN)),
    (("_vghash",    "fn", _FN), ("_cas",       "fn", _FN)),
    (("_cas",       "fn", _FN), ("_coherence", "fn", _FN)),
    (("_coherence", "fn", _FN), ("_memmodel",  "fn", _FN)),
    (("_memmodel",  "fn", _FN), ("_interrupt", "fn", _FN)),
    (("_interrupt", "fn", _FN), ("_debug",     "fn", _FN)),
    (("_debug",     "fn", _FN), ("_reset",     "fn", _FN)),
    (("_reset",     "fn", _FN), ("_hyp",       "fn", _FN)),
    (("_hyp",       "fn", _FN), ("_aia",       "fn", _FN)),
    (("_aia",       "fn", _FN), ("_cache",     "cls", "CacheVerifier")),
    (("_cache",     "cls", "CacheVerifier"), ("_bus", "bus", "BusVerifier")),
    (("_bus",       "bus", "BusVerifier"), ("_faultinj", "cls", "FaultCampaign")),
    (("_faultinj",  "cls", "FaultCampaign"), ("_rv64", "cls", "RV64Verifier")),
]
BATCH3_IDS = [b[0][0].lstrip("_") for b in BATCH3]


def _stub_pair3(monkeypatch, spec, exc):
    stage, after_stage = spec
    hit, after = {"n": 0}, {"n": 0}
    _stub_stage3(monkeypatch, stage, hit, exc)
    _stub_stage3(monkeypatch, after_stage, after, None)
    return hit, after


@pytest.mark.parametrize("spec", BATCH3, ids=BATCH3_IDS)
def test_batch3_stage_that_works_still_passes(tmp_path, monkeypatch, spec):
    hit, after = _stub_pair3(monkeypatch, spec, None)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("spec", BATCH3, ids=BATCH3_IDS)
def test_batch3_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, spec):
    hit, after = _stub_pair3(monkeypatch, spec, OSError)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert result["status"] == "incomplete", (
        f"stage {spec[0][0]!r} raised OSError and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    assert after["n"] >= 1, "the stage after the failure did not run"


@pytest.mark.parametrize("spec", BATCH3, ids=BATCH3_IDS)
def test_batch3_stage_failing_with_a_programming_error_propagates(
        tmp_path, monkeypatch, spec):
    hit, _ = _stub_pair3(monkeypatch, spec, TypeError)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)


# ── batch 4: the last thirteen same-shape stages ──────────────────────────────
#
# Nine are reached by an ordinary run and are driven end to end like the earlier
# batches.  Four (root cause, causal, knowledge graph, explainer) run only when
# the comparator found a bug, and a run with a bug is "failed" whatever a stage
# does (a finding outranks "could not verify", #44).  Those four therefore call
# `_run_extended_pipeline` directly with one bug and read the verdict from the
# reports alone: the stage's own contribution to the run, with the bug set aside.
# `after` is the stage that runs next; it is stubbed to count its calls.

class _MethodStub:
    """Stands in for `Cls(...)`; `method` returns `result` or raises."""
    def __init__(self, calls, exc, method, result):
        self.calls, self.exc, self.method, self.result = calls, exc, method, result

    def __call__(self, *a, **k):
        return self

    def _go(self, *a, **k):
        self.calls["n"] += 1
        if self.exc:
            raise self.exc("injected by test")
        return self.result

    def __getattr__(self, name):
        if name == self.method:
            return self._go
        raise AttributeError(name)


class _KGStub(_MethodStub):
    """KnowledgeGraph: record_bug() is where the work is, then stats()."""
    def __init__(self, calls, exc):
        super().__init__(calls, exc, "record_bug", None)

    def stats(self):
        return {"total_bugs": 0}


_FN = "run_from_manifest"
_OK = {"total_violations": 0, "pass": True, "band": "CLEAN"}
# key -> (module attr, kind, name, method, result)
S4 = {
    "rv64":       ("_rv64",      "cls", "RV64Verifier",          "run",     _OK),
    "svmmu":      ("_svmmu",     "cls", "SvMMUVerifier",         "run",     _OK),
    "rv64atom":   ("_rv64atom",  "cls", "RV64AtomicsVerifier",   "run",     _OK),
    "security":   ("_security",  "cls", "SecurityIntelligence",  "run",     {"total_findings": 0}),
    "economics":  ("_economics", "cls", "EconomicsEngine",       "compute",
                   {"roi_score": 1.0, "roi_band": "GOOD", "bugs_per_hour": 0.0}),
    "confidence": ("_confidence", "cls", "ConfidenceScorer",     "compute", {"score": 0.5, "band": "MEDIUM"}),
    "covcoll":    ("_covcoll",   "cls", "CoverageCollector",     "collect",
                   {"coverage_summary": {}, "coverage_pct": 1.0, "holes_count": 0, "band": "CLEAN"}),
    "selfevolve": ("_selfevolve", "fn", _FN, None, None),
    "stimgen":    ("_stimgen",   "fn", _FN, None, None),
    "dashboard":  ("AGENT_H.dashboard", "dash", "write_dashboards", None, None),
    "rootcause":  ("_rc",        "cls", "RootCauseLocalizer",    "to_report", {"top_candidate": "x", "candidates": []}),
    "causal":     ("_causal",    "cls", "CausalGeneticEngine",   "evolve_causal", {}),
    "kg":         ("_kg",        "kg",  "KnowledgeGraph",        None,      None),
    "explainer":  ("_explainer", "cls", "BugExplainer",          "explain", {"summary": ""}),
}


def _stub4(monkeypatch, key, calls, exc):
    attr, kind, name, method, result = S4[key]
    mod = importlib.import_module(attr) if kind == "dash" else getattr(ava_patched, attr)
    if mod is None:
        pytest.skip(f"{attr} not importable")
    if kind == "fn":
        monkeypatch.setattr(mod, name, _raiser(exc, calls) if exc
                            else _counting_module_fn(calls))
    elif kind == "dash":
        assert exc is None
        monkeypatch.setattr(mod, name, lambda *a, **k: (
            calls.__setitem__("n", calls["n"] + 1) or []))
    elif kind == "kg":
        monkeypatch.setattr(mod, name, _KGStub(calls, exc))
    else:
        monkeypatch.setattr(mod, name, _MethodStub(calls, exc, method, result))


E2E4 = [("rv64", "svmmu"), ("svmmu", "rv64atom"), ("rv64atom", "security"),
        ("security", "economics"), ("economics", "confidence"),
        ("confidence", "covcoll"), ("covcoll", "selfevolve"),
        ("selfevolve", "stimgen"), ("stimgen", "dashboard")]
DIRECT4 = [("rootcause", "causal"), ("causal", "kg"), ("kg", "explainer"),
           ("explainer", "economics")]
LABELS4 = {"rv64": "RV64 verifier", "svmmu": "Sv-MMU verifier",
           "rv64atom": "RV64 atomics verifier", "security": "Security intel",
           "rootcause": "Root-cause localizer", "causal": "Causal engine",
           "kg": "Knowledge graph", "explainer": "Explainer",
           "economics": "Economics engine", "confidence": "Confidence scorer",
           "covcoll": "Coverage collector", "selfevolve": "Self-evolving planner",
           "stimgen": "Stimulus generator"}


def _pair4(monkeypatch, spec, exc):
    hit, after = {"n": 0}, {"n": 0}
    _stub4(monkeypatch, spec[0], hit, exc)
    _stub4(monkeypatch, spec[1], after, None)
    return hit, after


def _direct(tmp_path):
    """Run the extended pipeline over one comparator bug; return its reports."""
    ava = AVA(enable_llm=False, timeout=30, target_coverage=90.0,
              run_base_dir=str(tmp_path / "d"), enable_database=False)
    ava.rtl_sources = ["module m; endmodule"]
    run_dir = tmp_path / "direct"
    run_dir.mkdir()
    results = ava_patched.VerificationResult(
        bugs=[{"severity": "critical", "kind": "pc_mismatch"}])
    return ava._run_extended_pipeline(
        run_dir, results, ava_patched.SemanticMap(dut_module="riscv_core"))


def _verdict_of(reports):
    return ava_patched.verdict_from_reports(reports)     # the bug itself set aside


@pytest.mark.parametrize("spec", E2E4, ids=[s[0] for s in E2E4])
def test_batch4_stage_that_works_still_passes(tmp_path, monkeypatch, spec):
    hit, after = _pair4(monkeypatch, spec, None)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("spec", E2E4, ids=[s[0] for s in E2E4])
def test_batch4_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, spec):
    hit, after = _pair4(monkeypatch, spec, OSError)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert result["status"] == "incomplete", (
        f"stage {spec[0]!r} raised OSError and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    assert after["n"] >= 1, "the stage after the failure did not run"


@pytest.mark.parametrize("spec", E2E4, ids=[s[0] for s in E2E4])
def test_batch4_stage_failing_with_a_programming_error_propagates(
        tmp_path, monkeypatch, spec):
    hit, _ = _pair4(monkeypatch, spec, TypeError)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)


@pytest.mark.parametrize("spec", DIRECT4, ids=[s[0] for s in DIRECT4])
def test_batch4_bug_stage_that_works_still_passes(tmp_path, monkeypatch, spec):
    hit, after = _pair4(monkeypatch, spec, None)
    reports = _direct(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert _verdict_of(reports) == "completed"


@pytest.mark.parametrize("spec", DIRECT4, ids=[s[0] for s in DIRECT4])
def test_batch4_bug_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, spec):
    hit, after = _pair4(monkeypatch, spec, OSError)
    reports = _direct(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert _verdict_of(reports) == "incomplete", (
        f"stage {spec[0]!r} raised OSError and the reports still say "
        f"{_verdict_of(reports)!r}")
    assert LABELS4[spec[0]] in reports[ava_patched.VERDICT_KEY]["incomplete"]
    assert after["n"] >= 1, "the stage after the failure did not run"


@pytest.mark.parametrize("spec", DIRECT4, ids=[s[0] for s in DIRECT4])
def test_batch4_bug_stage_failing_with_a_programming_error_propagates(
        tmp_path, monkeypatch, spec):
    hit, _ = _pair4(monkeypatch, spec, TypeError)
    with pytest.raises(TypeError, match="injected by test"):
        _direct(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"


# ── final batch: the nested-try stages and the manifest update ────────────────
#
# RTL graph analysis and testbench generation run only when the manifest names an
# `rtl_dir`, which a run does not write by itself, so the manifest is given one.
# The shared analyzer is stubbed; the failing input is, per stage, the one call
# that raises.  `after` is the stage that runs next, stubbed to count its calls.
# Dashboards is the last stage, so what runs after it is the manifest update, and
# the case reads the status that update wrote.

class _Graph:
    """RTLGraphAnalyzer.from_dir(...) result: run() and .modules."""
    def __init__(self, calls, exc, modules):
        self.calls, self.exc, self.modules = calls, exc, modules

    def run(self):
        self.calls["n"] += 1
        if self.exc:
            raise self.exc("injected by test")
        return {"metrics": {"modules": 0, "fsms_found": 0, "clone_pairs": 0},
                "fsm_defs": [], "pass": True}


class _Analyzer:
    def __init__(self, graph):
        self.graph = graph

    def from_dir(self, path):
        return self.graph


class _TBG:
    """TestbenchGenerator(module).write(out)."""
    calls, exc = {"n": 0}, None

    def __init__(self, module):
        pass

    def write(self, out):
        type(self).calls["n"] += 1
        if type(self).exc:
            raise type(self).exc("injected by test")
        return []


class _Twin:
    calls, exc = {"n": 0}, None

    def __init__(self, *a, **k):
        pass

    def run(self, goal):
        type(self).calls["n"] += 1
        if type(self).exc:
            raise type(self).exc("injected by test")
        return {"tapeout_readiness": {"band": "READY"},
                "live_status": {"overall_health": 0.9}, "pass": True}


def _with_rtl_dir(monkeypatch, tmp_path):
    """The manifest the pipeline writes, plus an rtl_dir that exists."""
    rtl_dir = tmp_path / "rtl_src"
    rtl_dir.mkdir()
    orig = AVA._write_run_manifest

    def write(self, *a, **k):
        mp = orig(self, *a, **k)
        d = json.loads(pathlib.Path(mp).read_text(encoding="utf-8"))
        d["rtl_dir"] = str(rtl_dir)
        pathlib.Path(mp).write_text(json.dumps(d), encoding="utf-8")
        return mp
    monkeypatch.setattr(AVA, "_write_run_manifest", write)


class _Counter:
    """A tiny stand-in with a call count."""
    def __init__(self, exc=None):
        self.calls, self.exc = {"n": 0}, exc


def _final(monkeypatch, tmp_path, stage, exc):
    """Stub everything the final stages touch, make `stage` raise `exc`.
    Returns {'stage': calls-of-the-failing-call, 'after': calls-of-the-next-stage}."""
    _with_rtl_dir(monkeypatch, tmp_path)
    rg = importlib.import_module("AGENT_H.rtl_graph")
    tb = importlib.import_module("AGENT_B.testbench_generator")
    vt = importlib.import_module("AGENT_H.verification_twin")
    db = importlib.import_module("AGENT_H.dashboard")
    for name in ("_rtlgraph", "_tbgen", "_vtwin", "_dashboard"):
        if getattr(ava_patched, name) is None:
            pytest.skip(f"{name} not importable")
    graph = _Graph({"n": 0}, exc if stage == "rtlgraph" else None,
                   [type("M", (), {"name": "m", "ports": [1]})()])
    monkeypatch.setattr(rg, "RTLGraphAnalyzer", _Analyzer(graph))
    tbg = type("TBG", (_TBG,), {"calls": {"n": 0},
                                "exc": exc if stage == "tbgen" else None})
    twin = type("Twin", (_Twin,), {"calls": {"n": 0},
                                   "exc": exc if stage == "vtwin" else None})
    monkeypatch.setattr(tb, "TestbenchGenerator", tbg)
    monkeypatch.setattr(vt, "VerificationTwin", twin)
    dash = {"n": 0}

    def write_dashboards(*a, **k):
        dash["n"] += 1
        if stage == "dashboard" and exc:
            raise exc("injected by test")
        return []
    monkeypatch.setattr(db, "write_dashboards", write_dashboards)
    return {"rtlgraph": (graph.calls, tbg.calls), "tbgen": (tbg.calls, twin.calls),
            "vtwin": (twin.calls, dash), "dashboard": (dash, None)}[stage]


FINAL = ["rtlgraph", "tbgen", "vtwin", "dashboard"]


def _manifest_status(tmp_path):
    found = list(tmp_path.glob("**/run_manifest.json"))
    assert found, "setup: no run manifest was written"
    return json.loads(found[0].read_text(encoding="utf-8"))["status"]


@pytest.mark.parametrize("stage", FINAL)
def test_final_stage_that_works_still_passes(tmp_path, monkeypatch, stage):
    hit, _ = _final(monkeypatch, tmp_path, stage, None)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the stage was never reached"
    assert result["status"] == "completed"
    assert _exit_code(result) == 0


@pytest.mark.parametrize("stage", FINAL)
def test_final_stage_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, stage):
    hit, after = _final(monkeypatch, tmp_path, stage, OSError)
    result = _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert result["status"] == "incomplete", (
        f"stage {stage!r} raised OSError and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    if after is not None:
        assert after["n"] >= 1, "the stage after the failure did not run"
    else:
        assert _manifest_status(tmp_path) == "incomplete", \
            "the manifest update after the last stage did not record it"


@pytest.mark.parametrize("stage", FINAL)
def test_final_stage_failing_with_a_programming_error_propagates(
        tmp_path, monkeypatch, stage):
    hit, _ = _final(monkeypatch, tmp_path, stage, TypeError)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert hit["n"] >= 1, "setup: the failing stage was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)


# The manifest update is not a stage: it writes the verdict.  A write that fails
# must not leave a run that reads as a pass.  The first verdict_from_reports call
# is the one inside that update, so that is where the failure is injected.

def _fail_manifest_update(monkeypatch, exc, calls):
    real = ava_patched.verdict_from_reports

    def once(*a, **k):
        if calls["n"] == 0:
            calls["n"] += 1
            raise exc("injected by test")
        return real(*a, **k)
    monkeypatch.setattr(ava_patched, "verdict_from_reports", once)


def test_manifest_update_that_works_still_passes(tmp_path):
    result = _run(tmp_path)
    assert result["status"] == "completed"
    assert result["extended_reports"][ava_patched.VERDICT_KEY]["incomplete"] == []


def test_manifest_update_failing_with_an_environment_error_makes_the_run_incomplete(
        tmp_path, monkeypatch, caplog):
    calls = {"n": 0}
    _fail_manifest_update(monkeypatch, OSError, calls)
    with caplog.at_level(logging.WARNING, logger="AVA"):
        result = _run(tmp_path)
    assert calls["n"] == 1, "setup: the manifest update was never reached"
    assert result["status"] == "incomplete", (
        "the manifest update failed and the run still says "
        f"status={result['status']!r}")
    assert _exit_code(result) == 3
    assert any("run_manifest.json" in r.getMessage() and r.levelno >= logging.WARNING
               for r in caplog.records), "the warning does not name the manifest path"


def test_manifest_update_failing_with_a_programming_error_propagates(tmp_path, monkeypatch):
    calls = {"n": 0}
    _fail_manifest_update(monkeypatch, TypeError, calls)
    with pytest.raises(Exception) as ei:
        _run(tmp_path)
    assert calls["n"] == 1, "setup: the manifest update was never reached"
    assert any(isinstance(e, TypeError) and "injected by test" in str(e)
               for e in _chain(ei.value)), repr(ei.value)
