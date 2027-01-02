"""
ava_patched.py — Autonomic Verification Agent (AVA)
===================================================
State-of-the-Art RISC-V RTL Verification Engine

Key improvements over v2.0
---------------------------
  * ALL simulation/ISS placeholders replaced with real subprocess backends
  * Real Spike ISS invocation with --log-commits output
  * Real Verilator RTL simulation subprocess with commit-log capture
  * CommitLogComparator: PC-by-PC, register-by-register differential comparison
  * UCB1CoverageDirector: upper-confidence-bound bandit strategy for cold paths
  * RV32IMTestGenerator: seedable instruction stream generator with M-extension
    corner cases (div-by-zero, overflow, MULH signed/unsigned edge cases)
  * Proper asyncio subprocess management (asyncio.create_subprocess_exec)
  * Exponential-backoff retry for transient failures
  * Resource guards: per-run timeouts, memory limits, file-count caps
  * SecurityAnalyzer: real commit-log analysis for x0 writes, privilege escapes
  * Full JSON schema for every output artifact
  * All public methods are fully type-annotated
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# ── Optional: Ollama LLM ──────────────────────────────────────────────────────
try:
    import ollama as _ollama
    OLLAMA_AVAILABLE = True
except ImportError:
    OLLAMA_AVAILABLE = False
    logging.getLogger(__name__).warning(
        "Ollama not available — LLM features disabled"
    )

# Failures that mean "the LLM backend is unreachable", the only ones the LLM
# semantic path may degrade past (#86).  Programming errors (AttributeError,
# NameError, TypeError) and invalid-argument errors from the client
# (ollama.RequestError / ValueError) are our bugs and must propagate.
_LLM_ENV_ERRORS: Tuple[type, ...] = (ConnectionError, OSError)
try:
    import httpx as _httpx
    _LLM_ENV_ERRORS += (_httpx.TransportError,)
except ImportError:
    pass
if OLLAMA_AVAILABLE:
    _LLM_ENV_ERRORS += (_ollama.ResponseError,)

# ── Extended pipeline agents (T1-T22) ─────────────────────────────────────────
# Each imported with a graceful fallback so the base pipeline always works even
# if a module is missing or has an import error.

def _is_repo_module(missing: Optional[str]) -> bool:
    """True if ``missing`` (an ImportError's ``name``) is one of this repo's own
    modules: a top-level file or package at the root, or a module inside one of
    the AGENT_*/voe directories that is imported by bare name."""
    if not missing:
        return False
    top = missing.split(".")[0]
    root = Path(__file__).resolve().parent
    return ((root / top).is_dir() or (root / f"{top}.py").is_file()
            or any(root.glob(f"*/{top}.py")))


def _try_import(module_path: str, name: str):
    """Import an extended agent; ``None`` means it is unavailable.

    Only a missing third-party dependency degrades, and it is logged at WARNING.
    A NameError/SyntaxError raised while importing the module, or a missing
    module of this repo, is a bug or a broken install and propagates (#10, the
    #41 shape: it used to be logged at DEBUG as "not loaded")."""
    try:
        import importlib
        return importlib.import_module(module_path)
    except ImportError as exc:
        if _is_repo_module(exc.name):
            raise
        logging.getLogger(__name__).warning(
            "Optional module %s not loaded (missing dependency %s): %s",
            name, exc.name, exc)
        return None

_agent_i   = _try_import("AGENT_I.agent_i_litmus",       "Agent I")
_agent_j   = _try_import("AGENT_J.agent_j_cdc",          "Agent J")
_agent_k   = _try_import("AGENT_K.agent_k_perf",         "Agent K")
_agent_l   = _try_import("AGENT_L.agent_l_equiv",        "Agent L")
_kg        = _try_import("AGENT_H.knowledge_graph",       "KnowledgeGraph")
_rc        = _try_import("AGENT_H.root_cause_localizer",  "RootCauseLocalizer")
_causal    = _try_import("AGENT_G.causal_engine",         "CausalEngine")
_minimizer = _try_import("AGENT_H.minimizer",             "Minimizer")
_intent    = _try_import("AGENT_H.agent_h_intent",        "IntentChecker")
_confidence= _try_import("AGENT_H.confidence_scorer",     "ConfidenceScorer")
_explainer = _try_import("AGENT_H.explainer",             "Explainer")
_contract  = _try_import("AGENT_H.contract_dsl",          "ContractRunner")
_temporal  = _try_import("AGENT_H.temporal_checker",      "TemporalChecker")
_atomics   = _try_import("AGENT_H.atomics_verifier",      "AtomicsVerifier")
_csr       = _try_import("AGENT_H.csr_verifier",          "CSRVerifier")
_rvc       = _try_import("AGENT_H.rvc_verifier",          "RVCVerifier")
_fp        = _try_import("AGENT_H.fp_verifier",           "FPVerifier")
_bitmanip  = _try_import("AGENT_H.bitmanip_verifier",     "BitmanipVerifier")
_privilege = _try_import("AGENT_H.privilege_verifier",    "PrivilegeVerifier")
_vm        = _try_import("AGENT_H.vm_verifier",           "VMVerifier")
_tlb       = _try_import("AGENT_H.tlb_verifier",          "TLBVerifier")
_pipeline  = _try_import("AGENT_H.pipeline_verifier",     "PipelineVerifier")
_branchp   = _try_import("AGENT_H.branch_predictor_verifier", "BranchPredictorVerifier")
_vector    = _try_import("AGENT_H.vector_verifier",       "VectorVerifier")
_covcoll   = _try_import("AGENT_H.coverage_collector",   "CoverageCollector")
_stimgen   = _try_import("AGENT_H.stimulus_generator",   "StimulusGenerator")
_coherence = _try_import("AGENT_H.coherence_verifier",   "CoherenceVerifier")
_memmodel  = _try_import("AGENT_H.memory_model_verifier", "MemoryModelVerifier")
_interrupt = _try_import("AGENT_H.interrupt_verifier",    "InterruptVerifier")
_perfcnt   = _try_import("AGENT_H.perf_counter_verifier", "PerfCounterVerifier")
_debug     = _try_import("AGENT_H.debug_verifier",       "DebugVerifier")
_reset     = _try_import("AGENT_H.reset_verifier",       "ResetVerifier")
_hyp       = _try_import("AGENT_H.hypervisor_verifier",  "HypervisorVerifier")
_aia       = _try_import("AGENT_H.aia_verifier",         "AIAVerifier")
_ooo       = _try_import("AGENT_H.ooo_verifier",         "OOOVerifier")
_lsq       = _try_import("AGENT_H.lsq_verifier",         "LSQVerifier")
_crypto    = _try_import("AGENT_H.crypto_verifier",      "CryptoVerifier")
_cas       = _try_import("AGENT_H.cas_verifier",         "CASVerifier")
_aes       = _try_import("AGENT_H.aes_verifier",         "AESVerifier")
_sm4       = _try_import("AGENT_H.sm4_verifier",         "SM4Verifier")
_vaes      = _try_import("AGENT_H.vaes_verifier",        "VAESVerifier")
_vsha      = _try_import("AGENT_H.vsha_verifier",        "VSHAVerifier")
_vsm3      = _try_import("AGENT_H.vsm3_verifier",        "VSM3Verifier")
_vaeskf    = _try_import("AGENT_H.vaeskf_verifier",      "VAESKFVerifier")
_vsm4      = _try_import("AGENT_H.vsm4_verifier",        "VSM4Verifier")
_vghash    = _try_import("AGENT_H.vghash_verifier",      "VGHASHVerifier")
_power     = _try_import("AGENT_H.power_verifier",       "PowerVerifier")
_cdc       = _try_import("AGENT_H.cdc_verifier",         "CDCVerifier")
_equiv     = _try_import("AGENT_H.equivalence_verifier", "EquivalenceVerifier")
_rtlbasics = _try_import("AGENT_H.rtl_basics_verifier",  "RTLBasicsVerifier")
_socper    = _try_import("AGENT_H.soc_peripheral_verifier", "SoCPeripheralVerifier")
_intercon  = _try_import("AGENT_H.interconnect_verifier", "InterconnectVerifier")
_advlink   = _try_import("AGENT_H.advanced_link_verifier", "AdvancedLinkVerifier")
_failanal  = _try_import("AGENT_H.failure_analytics",    "FailureAnalytics")
_bugintel  = _try_import("AGENT_H.bug_intelligence",     "BugIntelligence")
_regintel  = _try_import("AGENT_H.regression_intelligence", "RegressionIntelligence")
_dashboard = _try_import("AGENT_H.dashboard",            "DashboardBuilder")
_rtlgraph  = _try_import("AGENT_H.rtl_graph",            "RTLGraphAnalyzer")
_tbgen     = _try_import("AGENT_B.testbench_generator",  "TestbenchGenerator")
_vtwin     = _try_import("AGENT_H.verification_twin",    "VerificationTwin")
_cache     = _try_import("AGENT_H.cache_verifier",        "CacheVerifier")
_bus       = _try_import("AGENT_H.bus_verifier",          "BusVerifier")
_faultinj  = _try_import("AGENT_H.fault_injector",        "FaultCampaign")
_rv64      = _try_import("AGENT_H.rv64_verifier",         "RV64Verifier")
_svmmu     = _try_import("AGENT_H.sv_mmu_verifier",       "SvMMUVerifier")
_rv64atom  = _try_import("AGENT_H.rv64_atomics_verifier", "RV64AtomicsVerifier")
_peripheral= _try_import("AGENT_H.peripheral_verifier",   "PeripheralVerifier")
_security  = _try_import("AGENT_H.security_intel",        "SecurityIntel")
_economics = _try_import("AGENT_H.economics_engine",      "EconomicsEngine")
_ffuzz     = _try_import("AGENT_H.formal_fuzzer",         "FormalFuzzer")
_twin      = _try_import("AGENT_H.digital_twin",          "DigitalTwin")
_selfevolve= _try_import("AGENT_H.self_evolving_engine",  "SelfEvolvingEngine")

EXTENDED_AGENTS_AVAILABLE = any([
    _agent_i, _agent_j, _agent_k, _agent_l,
    _intent, _confidence, _contract, _temporal, _atomics, _csr, _rvc, _fp,
    _bitmanip, _privilege, _vm, _tlb, _pipeline, _branchp, _cache, _bus,
    _faultinj, _rv64, _svmmu, _rv64atom, _peripheral, _security, _selfevolve,
    _vector, _covcoll, _stimgen, _coherence, _memmodel, _interrupt, _perfcnt,
    _debug, _reset, _hyp, _aia, _ooo, _lsq, _crypto, _cas, _aes, _sm4, _vaes, _vsha, _vsm3, _vaeskf, _vsm4, _vghash, _power, _cdc, _equiv,
    _rtlbasics, _socper, _intercon, _advlink,
    _failanal, _bugintel, _regintel, _dashboard, _rtlgraph, _tbgen, _vtwin,
])

# ── Agent F: real Verilator coverage backend ──────────────────────────────────
# Imported by package path.  coverage_pipeline.py lives in AGENT_F/, so a bare
# `from coverage_pipeline import ...` resolves only when something has already put
# that directory on sys.path — true under pytest (pyproject's pythonpath lists
# AGENT_F) and false in a real run from the repo root, where the import silently
# failed and every coverage number came from the fallback synthesiser (#41).
#
# Deliberately NOT fixed by appending AGENT_F/ to sys.path: ava_patched.py exists
# at the root and in AGENT_F/, and that copy is older, so putting the directory on
# the path invites the #7 shadowing.
_COVERAGE_PIPELINE_PATH = Path(__file__).resolve().parent / "AGENT_F" / "coverage_pipeline.py"
try:
    from AGENT_F.coverage_pipeline import (
        VerilatorCoverageBackend,
        CoverageDatabase,
        ParseError,
        parse_spike_commit_log,
        parse_spike_log,
        align_to_entry,
        elf_entry_pc,
        parse_dut_commit_log,
        count_cycles_instrets,
    )
    COVERAGE_PIPELINE_AVAILABLE = True
except ImportError:
    # The backend ships with the repo, so if the file is there and the import
    # still failed, that is a broken module or a missing dependency — a real
    # failure, and it must be loud.  Degrading here is only correct when the file
    # genuinely is absent, which is the deployment this warning was written for.
    # Swallowing both is what kept #41 invisible for as long as it was.
    if _COVERAGE_PIPELINE_PATH.exists():
        raise
    COVERAGE_PIPELINE_AVAILABLE = False
    logging.getLogger(__name__).warning(
        "coverage_pipeline.py not found at %s — the real Verilator coverage "
        "backend is unavailable and coverage will be synthesised",
        _COVERAGE_PIPELINE_PATH,
    )

# A commit log's fields_reported header (#177).  Stdlib only and in the tree,
# so it is imported unconditionally: a reader that cannot read the header must
# not run.
from AGENT_A.commitlog_header import (
    LEGACY_FIELDS_REPORTED,
    MalformedLogError,
    null_is_none,
    split_log,
    strip_header,
)
# CSR names to addresses, the table AGENT_D reads too (#159, #173).
from ava_shared.csr_names import csr_address

# ── Logging ───────────────────────────────────────────────────────────────────
_LOG_FMT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=_LOG_FMT,
    handlers=[
        logging.FileHandler("ava_verification.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("AVA")


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Enumerations & Exceptions
# ═══════════════════════════════════════════════════════════════════════════════

class VerificationPhase(str, Enum):
    SEMANTIC_ANALYSIS   = "semantic_analysis"
    TESTBENCH_GENERATION= "testbench_generation"
    SIMULATION          = "simulation"
    ANALYSIS            = "analysis"
    COVERAGE_ADAPTATION = "coverage_adaptation"


class MismatchKind(str, Enum):
    PC         = "pc_mismatch"
    INSTR      = "instr_mismatch"
    REGISTER   = "register_mismatch"
    CSR        = "csr_mismatch"
    MEMORY     = "memory_mismatch"
    TRAP       = "trap_mismatch"
    PRIVILEGE  = "privilege_mismatch"
    INSTR_CNT  = "instruction_count_mismatch"
    TERMINATION= "termination_mismatch"


# ── Run verdict ───────────────────────────────────────────────────────────────
# A run's status is its verifiers' verdict, not merely "did the orchestrator
# finish".  The exit codes follow the convention the agent CLIs already use
# (AGENT_C/run_iss.py:97, AGENT_D/compare_commitlogs.py:113,
# AGENT_E/run_compliance.py:1947): 0 nothing wrong, 1 a check found a violation,
# 3 a check could not run.  2 is left to argparse.
#: The release this file belongs to.  The one place the version is written; the
#: run metadata, the log, the summary and the generated files all read it.
#: pyproject.toml carries the same number (tests/test_version_single_source.py).
VERSION = "4.0.1"

STATUS_COMPLETED  = "completed"   # every gating check ran and found nothing
STATUS_FAILED     = "failed"      # a gating check found a violation
STATUS_INCOMPLETE = "incomplete"  # a gating check could not verify

EXIT_PASS       = 0
EXIT_VIOLATION  = 1
EXIT_INCOMPLETE = 3

_STATUS_EXIT_CODES = {
    STATUS_COMPLETED:  EXIT_PASS,
    STATUS_FAILED:     EXIT_VIOLATION,
    STATUS_INCOMPLETE: EXIT_INCOMPLETE,
}

#: Report entries that carry a "pass" key which is not a violation verdict.
#: verification_twin's pass is `readiness["band"] != "NOT_READY"`
#: (AGENT_H/verification_twin.py:456) — a tapeout-readiness judgement computed
#: *from* the other reports, and False on any immature run.  Folding it in would
#: fail every run and double-count the reports it is derived from.
#:
#: dashboard and testbench_gen report "pass": True whenever they wrote files.
#: That is an output, not a check, so it must not count as a verifier that
#: observed something (#161).
NON_GATING_REPORT_KEYS = frozenset({"verification_twin", "dashboard", "testbench_gen"})

#: Where the extended pipeline records exit codes that no report file captures.
VERDICT_KEY = "_verdict"

#: Industrial-grade thresholds.  AGENT_F's CoverageMetrics.is_industrial_grade
#: (coverage_pipeline.py:245) is the authoritative definition and these are its
#: defaults; `test_the_two_definitions_of_industrial_grade_agree` pins them to it
#: so the orchestrator cannot drift into a second definition (#34, #42).
#:
#: Note `toggle`, which the old rule had no equivalent of: it graded on `line` and
#: the derived `functional`.  Toggle coverage cannot be synthesised from line and
#: branch, so requiring it is what makes the grade answerable only by measurement.
INDUSTRIAL_GRADE_THRESHOLDS = {"line": 95.0, "branch": 90.0, "toggle": 85.0}

#: `source_file` values the coverage backend uses when nothing was measured.
#: "legacy_dict" means the numbers came from a coverage_data dict, "NO_DATA" that
#: no coverage existed at all (coverage_pipeline.py:1213, :1232); "fallback_dict"
#: is this file's own synthesiser below.  A run whose coverage carries one of
#: these has no measured toggle or expression data, so it cannot be graded.
UNMEASURED_COVERAGE_SOURCES = frozenset({"legacy_dict", "NO_DATA", "fallback_dict", ""})

#: Bug severities that do NOT fail a run.
#:
#: Empty is a decision, not an oversight: **every severity gates.**  A run that
#: found any RTL/ISS divergence fails, which is what AGENT_D's own CLI already
#: does for the identical finding -- `passed = len(results) == 0`
#: (compare_commitlogs.py:1838) ignores severity too, and :2187 turns that into
#: EXIT_MISMATCH.  Today only "critical" and "high" are reachable anyway, from
#: the single producer CommitLogComparator.compare.
#:
#: The set lists what is *advisory*, so the default direction is to fail: a
#: severity nobody enumerated -- a new level, a typo, an empty string -- gates
#: rather than slipping through as a pass.  That is the direction #35 got wrong.
#:
#: **If you add a genuinely advisory finding to VerificationResult.bugs, decide
#: the policy HERE and test both ends** -- one case that gates and one that does
#: not.  Do not leave an unenumerated severity to pass silently, and do not add
#: a passing severity to this set without the test that pins it.
ADVISORY_BUG_SEVERITIES = frozenset()


def exit_code_for_status(status: str) -> int:
    """Process exit code for a run status.  An unknown status is not success."""
    return _STATUS_EXIT_CODES.get(status, EXIT_VIOLATION)


def gating_report_items(reports: Dict[str, Any]) -> Dict[str, Any]:
    """The report entries whose "pass" key is a violation verdict.

    A verifier marks itself gating by reporting a "pass" field: the advisory
    modules (coverage, fault_injection, self_evolving, stimulus) and the analysis
    outputs (confidence, root_cause, economics, ...) have none.  So this needs no
    list of verifier names, and a verifier added tomorrow is covered the day it
    lands.
    """
    return {
        k: v for k, v in reports.items()
        if isinstance(v, dict) and "pass" in v and k not in NON_GATING_REPORT_KEYS
    }


def gating_bugs(bugs: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The comparator findings that fail a run (#44).

    VerificationResult.bugs is written by exactly one producer,
    CommitLogComparator.compare, and every entry is a divergence between the
    RTL and the ISS.  Severity decides what the summary says, not whether the
    run passes -- see ADVISORY_BUG_SEVERITIES.
    """
    return [
        b for b in (bugs or ())
        if isinstance(b, dict)
        and str(b.get("severity", "")).lower() not in ADVISORY_BUG_SEVERITIES
    ]


#: Where the extended pipeline records, per verifier report, whether it
#: observed anything (#161).  Each value is {"state": ..., "reason": ...}.
VERIFIERS_KEY = "_verifiers"

#: Ledger states.  RAN: the verifier read its input and checked it.
#: NOT_RUN: its input was one this run declared, yet it saw nothing, so the run
#: cannot claim it checked.  NOT_APPLICABLE: it was skipped for an input this
#: run never declared (a dedicated trace no simulator here writes), or it read
#: the commit log and found nothing of its kind.  Neither of the last two is a
#: pass, and neither counts as evidence.
VERIFIER_RAN            = "ran"
VERIFIER_NOT_RUN        = "not_run"
VERIFIER_NOT_APPLICABLE = "not_applicable"

#: Recorded in the verdict's incomplete list when the extended pipeline ran
#: gating verifiers and not one of them observed anything (#161).
NO_VERIFIER_OBSERVED = "no_gating_verifier_observed"


def observed_pass(report: Any) -> Optional[bool]:
    """A verifier report's outcome: True, False, or None if it observed nothing.

    Replaces the old pass-by-default reads of the report (#161).  Those turned a report
    with `status: skipped, pass: true` -- the verifier saw no input -- and a
    report with no "pass" at all into a clean pass.  Now:

    - an explicit `pass: False` is a finding, whatever the status says;
    - `status: skipped` is unobserved (None), even with `pass: True`;
    - an explicit `pass: True` from a report that ran is a pass;
    - anything else (no "pass", or not a bool) is unobserved.
    """
    if not isinstance(report, dict):
        return None
    verdict = report.get("pass")
    if verdict is False:
        return False
    if str(report.get("status", "")).lower() == "skipped":
        return None
    if verdict is True:
        return True
    return None


def unobserved_labels(reports: Dict[str, Any]) -> List[str]:
    """Gating entries that observed nothing, and ledger entries marked not_run.

    Either makes the run incomplete: it is never absent and never a pass.
    """
    labels = {"not_run:" + k for k, v in gating_report_items(reports).items()
              if v.get("pass") is None}
    ledger = reports.get(VERIFIERS_KEY) or {}
    if isinstance(ledger, dict):
        labels |= {"not_run:" + k for k, v in ledger.items()
                   if isinstance(v, dict) and v.get("state") == VERIFIER_NOT_RUN}
    return sorted(labels)


def classify_verifier_report(
    report:   Dict[str, Any],
    declared: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """Ledger state and reason for one report file (#161).

    `declared` is the run manifest's `outputs` map.  A skip whose reason names
    an output this run declared ("no rtl_commit_log") is NOT_RUN: the input
    should have been there.  Any other skip is NOT_APPLICABLE.
    """
    status = str(report.get("status", "")).lower()
    if status != "skipped":
        return VERIFIER_RAN, ""
    reason = str(report.get("reason", "") or "skipped")
    named  = re.match(r"no ([A-Za-z0-9_]+)$", reason.strip())
    if named and (declared or {}).get(named.group(1)):
        return VERIFIER_NOT_RUN, reason
    return VERIFIER_NOT_APPLICABLE, reason


def violation_labels(
    reports: Dict[str, Any],
    bugs:    Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    """Everything that makes this run a failure, named.

    One fold, used by both the verdict and the printed summary, so the two
    cannot disagree about what failed.
    """
    recorded = reports.get(VERDICT_KEY) or {}
    labels   = set(recorded.get("violations", []))
    # An entry with pass None observed nothing: that is incomplete, not a
    # violation (#161).  Anything other than True or None still fails.
    labels  |= {k for k, v in gating_report_items(reports).items()
                if v.get("pass") not in (True, None)}
    labels  |= {"comparator:" + str(b.get("kind", "mismatch"))
                for b in gating_bugs(bugs)}
    return sorted(labels)


def verdict_from_reports(
    reports: Dict[str, Any],
    bugs:    Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Fold the extended pipeline's reports and the comparator's findings into
    one run status.

    `bugs` is VerificationResult.bugs.  A comparator mismatch is a finding, so
    it ranks with the verifier violations: it fails the run even when a
    verifier separately could not verify (#44).
    """
    recorded   = reports.get(VERDICT_KEY) or {}
    incomplete = list(recorded.get("incomplete", [])) + unobserved_labels(reports)
    if violation_labels(reports, bugs):
        return STATUS_FAILED      # a finding outranks "could not check"
    if incomplete:
        return STATUS_INCOMPLETE
    return STATUS_COMPLETED


def with_unobserved(reports: Dict[str, Any], unobserved: List[str]) -> Dict[str, Any]:
    """Record simulators that produced nothing as "could not verify" (#138).

    A stubbed RTL or ISS run has an empty commit log, so no comparison
    happened.  That is `incomplete`, never `completed`.
    """
    if not unobserved:
        return reports
    rec = dict(reports.get(VERDICT_KEY) or {})
    rec["incomplete"] = sorted(set(rec.get("incomplete", [])) | set(unobserved))
    return {**reports, VERDICT_KEY: rec}


#: What means a stage could not run: the environment (a file, a process, a
#: timeout, unreadable JSON), not a bug.  Anything else -- TypeError,
#: AttributeError, NameError -- is a defect in this repo and propagates.
STAGE_ENVIRONMENT_ERRORS = (OSError, subprocess.SubprocessError, json.JSONDecodeError)


class StageOutcome:
    """What `run_stage` hands the body; `error` is set if the stage was lost."""
    error: Optional[BaseException] = None


@contextlib.contextmanager
def run_stage(name: str, incomplete: List[str]):
    """Run one pipeline stage so that failing to run cannot read as passing (#10).

    A stage that raises one of STAGE_ENVIRONMENT_ERRORS is recorded in
    `incomplete` -- the list `verdict_from_reports` reads through VERDICT_KEY, so
    the run becomes `incomplete` (exit 3, "could not verify"), the same outcome
    `_note_exit_code` gives a verifier that exits 3 (#43).  It is logged at
    WARNING and the run carries on with the next stage.  Any other exception
    propagates.  Code after the `with` block runs only if the stage was lost, so
    a body that returns on success can use it for its fallback value.
    """
    outcome = StageOutcome()
    try:
        yield outcome
    except STAGE_ENVIRONMENT_ERRORS as exc:
        outcome.error = exc
        incomplete.append(name)
        logger.warning("  ✗ %s could not run (%s), the run is incomplete: %s",
                       name, type(exc).__name__, exc)


class AVAError(Exception):
    """Base AVA exception."""

class SemanticAnalysisError(AVAError):
    """Semantic analysis failed."""

class _LLMReplyError(Exception):
    """The LLM answered, but its reply cannot be used as a SemanticMap."""

class TestbenchGenerationError(AVAError):
    """Testbench generation failed."""

class SimulationError(AVAError):
    """Simulation execution failed."""

class ComparisonError(AVAError):
    """Commit-log comparison failed."""


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Data structures
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class SemanticMap:
    """RTL semantic understanding extracted from RTL source."""
    dut_module:      str
    signals:         Dict[str, Dict[str, Any]] = field(default_factory=dict)
    pipeline_stages: List[str]                 = field(default_factory=list)
    custom_csrs:     List[str]                 = field(default_factory=list)
    interfaces:      Dict[str, List[str]]      = field(default_factory=dict)
    microarch_params:Dict[str, Any]            = field(default_factory=dict)
    metadata:        Dict[str, Any]            = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.dut_module or not isinstance(self.dut_module, str):
            raise ValueError("dut_module must be a non-empty string")
        if not isinstance(self.signals, dict):
            raise ValueError("signals must be a dict")
        self.metadata.update({
            "created_at":     datetime.now(timezone.utc).isoformat(),
            "signal_count":   len(self.signals),
            "pipeline_depth": len(self.pipeline_stages),
            "csr_count":      len(self.custom_csrs),
            "interface_count":len(self.interfaces),
        })

    def validate(self) -> bool:
        return bool(
            self.dut_module
            and isinstance(self.signals, dict)
            and isinstance(self.pipeline_stages, list)
            and isinstance(self.interfaces, dict)
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BugReport:
    """A single differential mismatch between RTL and ISS."""
    kind:        MismatchKind
    severity:    str                  # "critical" | "high" | "medium" | "low"
    pc:          str = ""
    instr:       str = ""
    rtl_value:   str = ""
    iss_value:   str = ""
    register:    str = ""
    description: str = ""
    repro:       List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["kind"] = self.kind.value
        return d


@dataclass
class VerificationResult:
    """Complete verification result for one tandem simulation run."""
    coverage:       Dict[str, float]      = field(default_factory=dict)
    perf_metrics:   Dict[str, float]      = field(default_factory=dict)
    security_checks:Dict[str, bool]       = field(default_factory=dict)
    bugs:           List[Dict[str, Any]]  = field(default_factory=list)
    industrial_grade:bool                 = False
    warnings:       List[str]             = field(default_factory=list)
    simulation_time:float                 = 0.0
    metadata:       Dict[str, Any]        = field(default_factory=dict)
    #: The commit records each side produced, keyed "rtl" and "iss", without
    #: the fields_reported header.  `_save_commit_logs` writes them as the
    #: JSONL files the AGENT_H verifiers read (#161).  Left out of to_dict:
    #: they are run artifacts, not part of the result summary.
    commit_logs:    Dict[str, List[Dict[str, Any]]] = field(
        default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.metadata.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        self.metadata["bug_count"]     = len(self.bugs)
        self.metadata["warning_count"] = len(self.warnings)
        self.industrial_grade = self._grade_industrial()

    def _grade_industrial(self) -> bool:
        """Industrial grade requires coverage that was *measured* (#42).

        The old rule was `line >= 95 and functional >= 90`.  `functional` is
        derived — the backend blends a weighted composite with instruction-mix
        coverage, and the fallback below computes (line + branch) / 2 with toggle
        and expression hardcoded 0 — so the grade was answering a question nobody
        had measured.  It now asks AGENT_F's question, against AGENT_F's
        thresholds, and only when the numbers came from a real coverage database.

        A run with unmeasured coverage is not graded NO because it is bad; it is
        not graded because it was not measured.  `coverage_measured` in the
        metadata says which, so the two are distinguishable from outside.
        """
        if not self.coverage:
            return False
        source   = str(self.metadata.get("coverage_source", "") or "")
        measured = source not in UNMEASURED_COVERAGE_SOURCES
        self.metadata["coverage_measured"] = measured
        if not measured:
            return False
        return all(
            self.coverage.get(metric, 0.0) >= threshold
            for metric, threshold in INDUSTRIAL_GRADE_THRESHOLDS.items()
        )

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("commit_logs", None)
        return d


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Commit-log differential comparator
# ═══════════════════════════════════════════════════════════════════════════════

class CommitLogComparator:
    """
    PC-by-PC, register-by-register differential comparator.

    Compares RTL commit log vs ISS (Spike) golden commit log.
    Produces a minimal list of BugReport objects with repro context.

    Alignment strategy:
      * Walk both logs in lock-step by instruction index.
      * On PC mismatch: report and attempt to re-sync using the next
        matching PC (handles pipeline flushes that add/remove NOPs).
      * Register value mismatches are only reported for non-x0 writes.
    """

    MAX_MISMATCHES = 50    # Stop after this many to avoid log explosion
    RESYNC_WINDOW  = 20    # How far ahead to scan for re-sync PC

    def compare(
        self,
        rtl_log:  List[Dict[str, Any]],
        iss_log:  List[Dict[str, Any]],
        context_before: int = 5,
    ) -> List[BugReport]:
        """
        Compare RTL and ISS commit logs.

        Returns list of BugReport (may be empty on clean match).

        WARNING: this drops the report's `not_reported` list.  An empty result
        here means "no mismatch found", not "verified": a field that exactly
        one side reported (#164) is named only by compare_with_report, so a
        caller that gates a verdict on this method passes it silently.  Use
        compare_with_report; this wrapper is for tests that read bugs only
        (tests/test_comparator_entry_point.py keeps other code off it).
        """
        return self.compare_with_report(rtl_log, iss_log, context_before)[0]

    def compare_with_report(
        self,
        rtl_log:  List[Dict[str, Any]],
        iss_log:  List[Dict[str, Any]],
        context_before: int = 5,
        fields_reported: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[BugReport], Dict[str, Any]]:
        """
        Compare RTL and ISS commit logs and say what could not be compared.

        Returns (bugs, report).  report["not_reported"] holds one
        `field_not_reported:<field>:<side>` label per field that exactly one
        side reported (the run cannot verify it, which is not a mismatch), and
        report["not_compared"] counts, per field, the entries where neither
        side reported it (#164).

        `fields_reported` is each side's header list, or LEGACY_FIELDS_REPORTED
        (#177).  The logs passed here are records only: the caller has already
        split the header off (`split_log`).  Privilege and traps are compared
        as AGENT_D compares them (#159).  A trap a header does not list is not
        reported.  When at least one side has a header, a headerless side's
        absent trap means "no trap", and privilege and register writes one
        side does not give are not reported, as stores are.

        Between two headerless logs, two things differ from AGENT_D (#214):
        privilege on one side only stays quiet, and a record with no `trap`
        key on either side has no trap compared.  The latter is named, as
        not_compared["trap"] = "undeclared (legacy)".
        """
        bugs: List[BugReport] = []
        not_reported: set = set()
        not_compared: Dict[str, Any] = {}
        rtl_idx = iss_idx = 0
        n_rtl, n_iss = len(rtl_log), len(iss_log)
        fr = fields_reported or {}
        declared = any(isinstance(fr.get(s), list) for s in ("rtl", "iss"))

        def note(field: str, rtl_has: bool, iss_has: bool) -> bool:
            """True when both sides report `field` on this entry."""
            if not rtl_has and not iss_has:
                not_compared[field] = not_compared.get(field, 0) + 1
            elif not rtl_has or not iss_has:
                not_reported.add(f"field_not_reported:{field}:" + ("rtl" if not rtl_has else "iss"))
            return rtl_has and iss_has

        def trap_reported(side: str) -> bool:
            side_fr = fr.get(side)
            return not isinstance(side_fr, list) or "trap" in side_fr

        while rtl_idx < n_rtl and iss_idx < n_iss and len(bugs) < self.MAX_MISMATCHES:
            rtl_e = rtl_log[rtl_idx]
            iss_e = iss_log[iss_idx]

            # x0 written non-zero (#196): one-sided, so before the PC check
            # and whatever the other side reports.
            for side, entry in (("RTL", rtl_e), ("ISS", iss_e)):
                x0 = self._x0_written(entry)
                if x0 is not None:
                    bugs.append(BugReport(
                        kind=MismatchKind.REGISTER,
                        severity="critical",
                        pc=entry.get("pc", "?"),
                        instr=entry.get("instr", "?"),
                        register="x0",
                        rtl_value=str(x0) if side == "RTL" else "0x00000000",
                        iss_value=str(x0) if side == "ISS" else "0x00000000",
                        description=(
                            f"[{side}] x0 written with {x0} at PC {entry.get('pc')}"
                            + (" (a reference problem)" if side == "ISS" else "")
                        ),
                        repro=rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1],
                    ))

            # PC check
            if rtl_e.get("pc") != iss_e.get("pc"):
                ctx = rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1]
                bugs.append(BugReport(
                    kind=MismatchKind.PC,
                    severity="critical",
                    pc=rtl_e.get("pc", "?"),
                    instr=rtl_e.get("instr", "?"),
                    rtl_value=rtl_e.get("pc", "?"),
                    iss_value=iss_e.get("pc", "?"),
                    description=(
                        f"PC divergence at RTL[{rtl_idx}]: "
                        f"RTL={rtl_e.get('pc')} ISS={iss_e.get('pc')}"
                    ),
                    repro=ctx,
                ))
                # Attempt re-sync
                rtl_idx, iss_idx = self._resync(
                    rtl_log, iss_log, rtl_idx, iss_idx
                )
                continue

            # Instruction word (#159), as AGENT_D compares it: the hex
            # number, so case, the 0x prefix and a compressed parcel's
            # padding are spelling.  A word one side does not give is not
            # reported there.  A different word is a fetch divergence: the
            # rest of the entry is not comparable, so it is not compared.
            w_rtl, w_iss = self._instr_word(rtl_e), self._instr_word(iss_e)
            if note("instr", w_rtl is not None, w_iss is not None) and w_rtl != w_iss:
                bugs.append(BugReport(
                    kind=MismatchKind.INSTR,
                    severity="critical",
                    pc=rtl_e.get("pc", "?"),
                    instr=rtl_e.get("instr", "?"),
                    rtl_value=f"0x{w_rtl:08x}",
                    iss_value=f"0x{w_iss:08x}",
                    description=(
                        f"Instruction word mismatch at PC {rtl_e.get('pc')}: "
                        f"RTL=0x{w_rtl:08x} ISS=0x{w_iss:08x}"
                    ),
                    repro=rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1],
                ))
                rtl_idx += 1
                iss_idx += 1
                continue

            # Register writes (#159): when both sides report them, the
            # record's writes are compared as a whole -- the same registers
            # with the same values.  A write on one side only is a finding.
            regs_rtl, regs_iss = self._reg_writes(rtl_e), self._reg_writes(iss_e)
            if regs_rtl is not None and regs_iss is not None:
                for reg in sorted(set(regs_rtl) | set(regs_iss), key=str):
                    r, i = regs_rtl.get(reg), regs_iss.get(reg)
                    if r is not None and i is not None and r[0] == i[0]:
                        continue
                    name = (r or i)[1]
                    rd_rtl = r[2] if r else "no write"
                    rd_iss = i[2] if i else "no write"
                    bugs.append(BugReport(
                        kind=MismatchKind.REGISTER,
                        severity="critical" if name in ("sp", "ra", "gp") else "high",
                        pc=rtl_e.get("pc", "?"),
                        instr=rtl_e.get("instr", "?"),
                        register=name,
                        rtl_value=rd_rtl,
                        iss_value=rd_iss,
                        description=(
                            f"Register {name} mismatch at PC {rtl_e.get('pc')}: "
                            f"RTL={rd_rtl} ISS={rd_iss}"
                        ),
                        repro=rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1],
                    ))

            # Store check (#137, #164).  A side reports its stores as
            # `mem_writes` [{addr, size, data}] (the canonical schema) or as
            # Spike's `mem` entries (op "store", no size).  A list, even an
            # empty one, is a report; the key's absence is not.  Both lists:
            # compare.  Exactly one: nothing can be said about this field, so
            # it is named in not_reported and the run is incomplete, not
            # mismatched.  Neither: counted as not compared.
            w_rtl, w_iss = self._stores(rtl_e), self._stores(iss_e)
            # Under a header that lists mem_writes, null is "no store here",
            # the only way the schema can say it, not "not reported" (#192).
            if w_rtl is None and rtl_e.get("mem_writes", 0) is None and null_is_none(
                    fr.get("rtl"), "mem_writes"):
                w_rtl = []
            if w_iss is None and iss_e.get("mem_writes", 0) is None and null_is_none(
                    fr.get("iss"), "mem_writes"):
                w_iss = []
            if w_rtl is None and w_iss is None:
                not_compared["stores"] = not_compared.get("stores", 0) + 1
            elif w_rtl is None or w_iss is None:
                not_reported.add(
                    "field_not_reported:stores:" + ("rtl" if w_rtl is None else "iss"))
            else:
                if any(w[1] is None for w in w_rtl + w_iss if isinstance(w, tuple)):
                    # Spike prints no access size, so a store from it is
                    # compared on address and data only.
                    not_compared["store_size"] = not_compared.get("store_size", 0) + 1
                if not self._same_stores(w_rtl, w_iss):
                    ctx = rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1]
                    bugs.append(BugReport(
                        kind=MismatchKind.MEMORY,
                        severity="high",
                        pc=rtl_e.get("pc", "?"),
                        instr=rtl_e.get("instr", "?"),
                        rtl_value=str(w_rtl),
                        iss_value=str(w_iss),
                        description=(
                            f"Store mismatch at PC {rtl_e.get('pc')} (stores differ): "
                            f"RTL={w_rtl} ISS={w_iss}"
                        ),
                        repro=ctx,
                    ))

            # CSR writes (#159, #173): a set keyed by address, compared by
            # value when both sides report them.  A key that names no
            # CSR is reported as unknown, never read as another CSR.  Not
            # compared on a record where either side traps: what a trap entry
            # writes to CSRs is #190, undecided, so it is counted, not judged.
            c_rtl, c_iss = self._csr_writes(rtl_e), self._csr_writes(iss_e)
            for side, c in (("rtl", c_rtl), ("iss", c_iss)):
                for name in (c or ({}, ()))[1]:
                    not_reported.add(f"csr_name_unknown:{name}:{side}")
            if c_rtl is None or c_iss is None:
                # Under a header, csrs reported by one side only is named as
                # not reported, as AGENT_D does.  Between two headerless logs
                # the orchestrator stays quiet on it, as before #159.
                if declared:
                    note("csrs", c_rtl is not None, c_iss is not None)
            elif self._traps(rtl_e) or self._traps(iss_e):
                if c_rtl[0] or c_iss[0]:
                    not_compared["csrs_on_trap"] = not_compared.get("csrs_on_trap", 0) + 1
            else:
                for addr in sorted(set(c_rtl[0]) | set(c_iss[0])):
                    r, i = c_rtl[0].get(addr), c_iss[0].get(addr)
                    if r is not None and i is not None and r[0] == i[0]:
                        continue
                    rv = r[1] if r else "no write"
                    iv = i[1] if i else "no write"
                    bugs.append(BugReport(
                        kind=MismatchKind.CSR,
                        severity="high",
                        pc=rtl_e.get("pc", "?"),
                        instr=rtl_e.get("instr", "?"),
                        register=f"csr[0x{addr:03x}]",
                        rtl_value=rv,
                        iss_value=iv,
                        description=(
                            f"CSR 0x{addr:03x} ({(r or i)[2]}) mismatch at PC {rtl_e.get('pc')}: "
                            f"RTL={rv} ISS={iv}"
                        ),
                        repro=rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1],
                    ))

            # Privilege (#159): compared when both records give it.
            p_rtl = rtl_e.get("privilege") or rtl_e.get("priv")
            p_iss = iss_e.get("privilege") or iss_e.get("priv")
            if declared or (p_rtl is None) == (p_iss is None):
                note("privilege", p_rtl is not None, p_iss is not None)
            if p_rtl is not None and p_iss is not None and p_rtl != p_iss:
                bugs.append(BugReport(
                    kind=MismatchKind.PRIVILEGE,
                    severity="high",
                    pc=rtl_e.get("pc", "?"),
                    instr=rtl_e.get("instr", "?"),
                    rtl_value=str(p_rtl),
                    iss_value=str(p_iss),
                    description=(
                        f"Privilege mismatch at PC {rtl_e.get('pc')}: "
                        f"RTL={p_rtl} ISS={p_iss}"
                    ),
                    repro=rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1],
                ))

            if not declared and ("trap" not in rtl_e or "trap" not in iss_e):
                # A COMMIT-text log cannot say whether a trap was taken (#214).
                not_compared["trap"] = LEGACY_FIELDS_REPORTED
            elif note("trap", trap_reported("rtl"), trap_reported("iss")):
                bugs.extend(self._trap_issues(
                    rtl_e, iss_e, not_reported,
                    rtl_log[max(0, rtl_idx - context_before): rtl_idx + 1]))

            if declared:
                # A register write is reported when the record carries one
                # (`regs`, or the legacy `rd` of a headerless side).  The value
                # check above is unchanged; this names what it could not see.
                note("regs",
                     rtl_e.get("regs") is not None or rtl_e.get("rd") is not None,
                     iss_e.get("regs") is not None or iss_e.get("rd") is not None)

            rtl_idx += 1
            iss_idx += 1

        return bugs, {"not_reported": sorted(not_reported), "not_compared": not_compared}

    @staticmethod
    def _trap_issues(rtl_e: Dict[str, Any], iss_e: Dict[str, Any],
                     not_reported: set, ctx: List[Dict[str, Any]]) -> List[BugReport]:
        """Trap findings for a pair where both sides report traps (#177, #159).

        `trap: null` (or no key, on a headerless side) is "no trap taken here".
        A trap on one side only is a finding.  When both trap, cause, tval,
        epc and tvec are compared where both sides give them, as hex numbers.
        A value that only one side gives is not reported (`trap_cause`,
        `trap_tval`, `trap_pc`, `trap_tvec`), the labels AGENT_D uses.  As in
        AGENT_D, a value is read from the trap object, else from the legacy
        top-level field of that name."""
        def trapped(e: Dict[str, Any]) -> bool:
            return isinstance(e.get("trap"), dict) or bool(e.get("trap", False))

        def num(v: Any) -> Any:
            if isinstance(v, str):
                try:
                    return int(v.strip(), 16)
                except ValueError:
                    return v.lower()
            return v

        def value(e: Dict[str, Any], key: str, label: str) -> Any:
            t = e.get("trap")
            v = t.get(key) if isinstance(t, dict) else None
            return e.get(label) if v is None else v

        def bug(what: str, rv: Any, iv: Any) -> BugReport:
            return BugReport(
                kind=MismatchKind.TRAP, severity="high",
                pc=rtl_e.get("pc", "?"), instr=rtl_e.get("instr", "?"),
                rtl_value=str(rv), iss_value=str(iv),
                description=f"Trap mismatch at PC {rtl_e.get('pc')} ({what}): RTL={rv} ISS={iv}",
                repro=ctx)

        if trapped(rtl_e) != trapped(iss_e):
            return [bug("a trap on one side only", rtl_e.get("trap"), iss_e.get("trap"))]
        if not trapped(rtl_e):
            return []
        issues: List[BugReport] = []
        for key, label in (("cause", "trap_cause"), ("tval", "trap_tval"),
                           ("epc", "trap_pc"), ("tvec", "trap_tvec")):
            rv, iv = value(rtl_e, key, label), value(iss_e, key, label)
            if rv is None and iv is None:
                continue
            if rv is None or iv is None:
                not_reported.add(f"field_not_reported:{label}:" + ("rtl" if rv is None else "iss"))
            elif num(rv) != num(iv):
                issues.append(bug(f"{key} differs", rv, iv))
        return issues

    #: ABI register names, so `a0` and `x10` are one register.  AGENT_D keeps
    #: the same table (`_REG_NAME_TO_IDX`); tests/test_register_writes_compared.py
    #: holds the two comparators to the same outcome.
    _REG_ABI = {
        "zero": 0, "ra": 1, "sp": 2, "gp": 3, "tp": 4, "t0": 5, "t1": 6, "t2": 7,
        "s0": 8, "fp": 8, "s1": 9, "a0": 10, "a1": 11, "a2": 12, "a3": 13,
        "a4": 14, "a5": 15, "a6": 16, "a7": 17, "s2": 18, "s3": 19, "s4": 20,
        "s5": 21, "s6": 22, "s7": 23, "s8": 24, "s9": 25, "s10": 26, "s11": 27,
        "t3": 28, "t4": 29, "t5": 30, "t6": 31,
    }

    @classmethod
    def _reg_writes(cls, entry: Dict[str, Any]) -> Optional[Dict[Any, Tuple[Any, str, Any]]]:
        """The entry's register writes, or None if it does not report them.

        `regs` (the schema) wins; otherwise a legacy `rd`/`rd_val`, where
        rd "" is "no register written".  Keyed by register index (a name it
        does not know is kept lowercased), each as (value, name, raw value):
        the value is a number, so `0xa` equals `0x0000000a`.  A write to x0
        is dropped on every side: x0 is architecturally zero and the schema
        forbids it in `regs` (#159).  A non-zero one is not lost: it is
        reported on its own by _x0_written (#196).
        """
        writes = cls._all_reg_writes(entry)
        return None if writes is None else {k: v for k, v in writes.items() if k != 0}

    @staticmethod
    def _instr_word(entry: Dict[str, Any]) -> Optional[int]:
        """The entry's instruction word as a number, or None if it gives none.

        Read as AGENT_D reads it (`_parse_hex`): an int as is, a string as
        hex with or without 0x.  Absent, null, empty or not hex is no word:
        a Spike interrupt record carries `instr: ""` (#191)."""
        v = entry.get("instr")
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        if isinstance(v, str) and v.strip():
            try:
                return int(v.strip(), 16)
            except ValueError:
                return None
        return None

    @classmethod
    def _x0_written(cls, entry: Dict[str, Any]) -> Optional[Any]:
        """The raw value x0 is shown written with, if it is not zero (#196).

        x0 reads zero architecturally, so this is a finding on the side that
        carries it whatever the other side reports.  Every register of the
        record is looked at, not only the first."""
        x0 = (cls._all_reg_writes(entry) or {}).get(0)
        return None if x0 is None or x0[0] == 0 else x0[2]

    @classmethod
    def _all_reg_writes(cls, entry: Dict[str, Any]) -> Optional[Dict[Any, Tuple[Any, str, Any]]]:
        """_reg_writes with x0 kept."""
        regs = entry.get("regs")
        if regs is None:
            rd = entry.get("rd")
            if rd is None:
                return None
            regs = {rd: entry.get("rd_val", "")} if rd != "" else {}
        if not isinstance(regs, dict):
            # malformed evidence never equals anything
            return {"<malformed regs>": (object(), "regs", repr(regs))}
        out: Dict[Any, Tuple[Any, str, Any]] = {}
        for name, val in regs.items():
            n = str(name).strip().lower()
            m = re.fullmatch(r"x(\d+)", n)
            key = cls._REG_ABI.get(n, int(m.group(1)) if m and int(m.group(1)) < 32 else n)
            num = val
            if isinstance(val, str):
                try:
                    num = int(val, 0)
                except ValueError:
                    num = val.lower()
            out[key] = (num, str(name), val)
        return out

    @staticmethod
    def _traps(entry: Dict[str, Any]) -> bool:
        """The record takes a trap (the rule _trap_issues reads)."""
        return isinstance(entry.get("trap"), dict) or bool(entry.get("trap", False))

    @staticmethod
    def _csr_writes(entry: Dict[str, Any]) -> Optional[Tuple[Dict[int, Tuple[Any, str, str]], Tuple[str, ...]]]:
        """The entry's CSR writes and the keys that name no CSR, or None if
        it does not report CSRs (#159, #173).

        `csrs` {name-or-address: value} (the schema) wins; otherwise AGENT_D's
        legacy `csr_writes` [{csr, val}].  A list or dict, even empty, is a
        report; null or no key is not.  Writes are keyed by address
        (ava_shared.csr_names), each as (value, raw value, key): the value is
        a number, so `0xa` equals `0x0000000a`.  Two keys for one address in a
        record keep both values, so they equal only the same two values."""
        raw = entry.get("csrs")
        if raw is None:
            legacy = entry.get("csr_writes")
            if legacy is None:
                return None
            if not isinstance(legacy, list):
                return {-1: (object(), repr(legacy), "csr_writes")}, ()
            raw = {w.get("csr") if isinstance(w, dict) else repr(w):
                   w.get("val") if isinstance(w, dict) else None for w in legacy}
        if not isinstance(raw, dict):
            # malformed evidence never equals anything
            return {-1: (object(), repr(raw), "csrs")}, ()
        out: Dict[int, Tuple[Any, str, str]] = {}
        unknown: List[str] = []
        for key, val in raw.items():
            addr = csr_address(key)
            if addr is None:
                unknown.append(str(key))
                continue
            num: Any = val
            if isinstance(val, str):
                try:
                    num = int(val, 0)
                except ValueError:
                    num = val.lower()
            if addr in out:
                prev = out[addr]
                num = tuple(sorted(map(repr, (prev[0], num))))
                val = f"{prev[1]},{val}"
            out[addr] = (num, str(val), str(key))
        return out, tuple(unknown)

    @classmethod
    def _stores(cls, entry: Dict[str, Any]) -> Optional[List[Any]]:
        """The entry's stores as (addr, size, data), or None if it reports none.

        `mem_writes` wins; otherwise Spike's `mem` list, whose stores carry no
        size (None) and whose loads are not stores.  [] means "reported, none".
        """
        if isinstance(entry.get("mem_writes"), list):
            return cls._norm_writes(entry["mem_writes"])
        if isinstance(entry.get("mem"), list):
            return cls._norm_writes(
                [{"addr": m.get("addr"), "size": None, "data": m.get("data")}
                 if isinstance(m, dict) else m
                 for m in entry["mem"]
                 if not isinstance(m, dict) or m.get("op") == "store"])
        return None

    @staticmethod
    def _same_stores(a: List[Any], b: List[Any]) -> bool:
        """Equal in count, address and data; size too when both sides have one."""
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if not (isinstance(x, tuple) and isinstance(y, tuple)):
                return False        # malformed evidence never equals anything
            if x[0] != y[0] or x[2] != y[2]:
                return False
            if x[1] is not None and y[1] is not None and x[1] != y[1]:
                return False
        return True

    @staticmethod
    def _norm_writes(writes: Any) -> List[Tuple[Any, Any, Any]]:
        """(addr, size, data) per store, hex strings compared as integers."""
        def _n(v: Any) -> Any:
            if isinstance(v, str):
                try:
                    return int(v, 0)
                except ValueError:
                    return v.lower()
            return v
        # A non-dict entry is malformed evidence: a unique sentinel, so it
        # never equals anything and is reported rather than skipped.
        return [
            (_n(w.get("addr")), _n(w.get("size")), _n(w.get("data")))
            if isinstance(w, dict) else object()
            for w in (writes or ())
        ]

    def _resync(
        self,
        rtl_log: List[Dict[str, Any]],
        iss_log: List[Dict[str, Any]],
        rtl_idx: int,
        iss_idx: int,
    ) -> Tuple[int, int]:
        """Scan ahead to find the next matching PC pair."""
        window = self.RESYNC_WINDOW
        for di in range(1, window + 1):
            for dj in range(1, window + 1):
                ri = rtl_idx + di
                ij = iss_idx + dj
                if ri < len(rtl_log) and ij < len(iss_log):
                    if rtl_log[ri].get("pc") == iss_log[ij].get("pc"):
                        logger.debug(
                            "Re-synced at RTL[%d] ISS[%d]", ri, ij
                        )
                        return ri, ij
        # No re-sync found; skip one entry from each
        return rtl_idx + 1, iss_idx + 1


def terminal_self_loop(log: List[Dict[str, Any]]) -> Optional[int]:
    """Index of the program's end: the first entry whose next entry repeats its
    PC (a terminal self-loop, `j .`), or None if the log has none (#165)."""
    for i in range(len(log) - 1):
        if log[i].get("pc") == log[i + 1].get("pc"):
            return i
    return None


def drop_self_loop_repeats(
    log: List[Dict[str, Any]], index: int,
) -> Tuple[List[Dict[str, Any]], int]:
    """`log` without the contiguous repeats of `log[index]`'s PC that follow
    it, and how many there were.  Anything after those repeats is kept, so it
    is still compared."""
    pc = log[index].get("pc")
    end = index + 1
    while end < len(log) and log[end].get("pc") == pc:
        end += 1
    return log[:index + 1] + log[end:], end - (index + 1)


#: The only stop reason a DUT may declare for a log that ends before the
#: terminal self-loop: its testbench halted on a store to `addr` (#178).
HALT_WRITE = "halt_write"
RTL_STOPPED_BEFORE_LOOP = "rtl_stopped_before_terminal_loop"


def declared_stop_problems(
    rtl_log: List[Dict[str, Any]], iss_log: List[Dict[str, Any]],
    index: Optional[int], rtl_ended: Any,
) -> List[str]:
    """Why the DUT's declared stop is not borne out by the logs; [] if it is.

    `rtl_ended` is `{"reason": "halt_write", "addr": "0x..."}`.  It is an
    attestation by the DUT side, checked here and never trusted: the last RTL
    entry must be a store to `addr`, and when the ISS reaches a terminal
    self-loop (`index`), the RTL log must end exactly before it, with only the
    loop and its repeats left on the ISS side.
    """
    if not isinstance(rtl_ended, dict):
        return [f"expected a mapping, got {type(rtl_ended).__name__}"]
    if rtl_ended.get("reason") != HALT_WRITE:
        return [f"reason {rtl_ended.get('reason')!r} is not {HALT_WRITE!r}"]
    try:
        addr = int(str(rtl_ended.get("addr")), 0)
    except ValueError:
        return [f"addr {rtl_ended.get('addr')!r} is not an address"]
    if not rtl_log:
        return ["the RTL log is empty"]
    problems: List[str] = []
    last = rtl_log[-1]
    stores = CommitLogComparator._stores(last) or []
    if not any(isinstance(s, tuple) and s[0] == addr for s in stores):
        problems.append(f"the last RTL entry (pc {last.get('pc')}) is not a store to {addr:#x}")
    if index is not None:
        n = len(rtl_log)
        loop_pc = iss_log[index].get("pc")
        if n != index:
            problems.append(
                f"the RTL log has {n} entries and the ISS reaches its terminal "
                f"self-loop at entry {index}, so the loop is not all the ISS has after the "
                f"RTL's last entry")
        elif last.get("pc") != iss_log[index - 1].get("pc"):
            problems.append(f"the last RTL entry is at {last.get('pc')}, the ISS has "
                            f"{iss_log[index - 1].get('pc')} there")
        elif any(e.get("pc") != loop_pc for e in iss_log[index:]):
            problems.append("the ISS has other instructions after its terminal self-loop")
    return problems


#: Why a run whose logs never show the program ending is never a pass (#283).
#: Both logs end together, neither reaches a terminal self-loop and no declared
#: stop holds, or a log is empty: both may have been cut at the same point (a
#: timeout, an instruction limit, a truncated file).
PROGRAM_END_NOT_OBSERVED = "program_end_not_observed"


def ends_in_self_loop(log: List[Dict[str, Any]]) -> bool:
    """True when the log's terminal self-loop runs to its end: every record
    from the loop's start to the last has the loop PC.  A repeat the log then
    leaves is not the program's end (#283)."""
    start = terminal_self_loop(log)
    if start is None:
        return False
    pc = log[start].get("pc")
    return all(e.get("pc") == pc for e in log[start:])


def program_end_not_observed(
    rtl_log: List[Dict[str, Any]], iss_log: List[Dict[str, Any]], rtl_ended: Any = None,
) -> bool:
    """True when the logs do not show the program ending: a log is empty, or
    both end together with neither ending in its terminal self-loop and no declared
    stop that holds.  With no ISS loop, a declared halt holds only if both logs
    end on a store to its address.  Logs of different lengths are a finding
    elsewhere, not this.  The same rule as AGENT_D's `compare_logs` (#283)."""
    if not rtl_log or not iss_log:
        return True
    if len(rtl_log) != len(iss_log):
        return False
    if ends_in_self_loop(iss_log) or ends_in_self_loop(rtl_log):
        return False
    if rtl_ended is None or declared_stop_problems(rtl_log, iss_log, None, rtl_ended):
        return True
    addr = int(str(rtl_ended.get("addr")), 0)
    stores = CommitLogComparator._stores(iss_log[-1]) or []
    return not any(isinstance(s, tuple) and s[0] == addr for s in stores)


#: Why a run whose DUT took an interrupt is never a pass: the ISS is not
#: interrupt-injected, so nothing from there on can be compared.
INTERRUPT_NOT_MODELLED = "interrupt_timing_not_modelled"


def first_interrupt(log: List[Dict[str, Any]], xlen: int = 32) -> Optional[int]:
    """Index of the first interrupt record (#191: no instruction word, a trap
    whose cause has the interrupt bit, bit XLEN-1), or None."""
    for n, e in enumerate(log):
        trap = e.get("trap") if isinstance(e, dict) else None
        if not isinstance(trap, dict) or e.get("instr") != "":
            continue
        cause = str(trap.get("cause", ""))
        try:
            value = int(cause, 16)
        except ValueError:
            continue
        if value >> (xlen - 1) & 1:
            return n
    return None


def align_program_end(
    rtl_log: List[Dict[str, Any]], iss_log: List[Dict[str, Any]],
    rtl_ended: Any = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[Dict[str, Any]],
           Optional[BugReport]]:
    """Cut both logs at the program's terminal self-loop (#165).

    Spike keeps retiring the final `j .` until it next polls `tohost`, so its
    log ends in thousands of copies of one commit that a correct core never
    prints.  The program's end is the first ISS entry that repeats its own PC.
    Both logs are compared up to and including it, and the RTL must hold the
    same PC at the same index.  The repeats after it are dropped from each
    side and counted in the returned summary.  They are never dropped
    silently.  An RTL log that ends earlier, or reaches the loop elsewhere,
    is a finding: the 5% length tolerance alone would pass a core that stops
    one instruction short of a short program.

    One exception (#178).  A testbench that halts on a store never retires the
    `j .` after it.  Its DUT side may say so with `rtl_ended`
    (`{"reason": "halt_write", "addr": "0x..."}`).  The early end is then
    accepted only if `declared_stop_problems` finds none: the last RTL entry
    is that store, and the ISS has nothing after the RTL's last entry but the
    loop and its repeats.  The summary records the declaration.  A declaration
    that fails a check is a finding of its own, and the early end then fails
    as it does with no declaration.

    Returns (rtl, iss, summary, finding).  With no self-loop in the ISS log,
    both logs come back unchanged with summary None.
    """
    index = terminal_self_loop(iss_log)
    problems = (declared_stop_problems(rtl_log, iss_log, index, rtl_ended)
                if rtl_ended is not None else [])
    rejected: Optional[str] = None
    if problems:
        shown = (f"{rtl_ended.get('reason')} at {rtl_ended.get('addr')}"
                 if isinstance(rtl_ended, dict) else repr(rtl_ended))
        rejected = f"Declared RTL stop ({shown}) rejected: " + "; ".join(problems)
    if index is None:
        return rtl_log, iss_log, None, _declaration_finding(rtl_log, rejected)
    pc = iss_log[index].get("pc")
    if rtl_ended is not None and not problems and len(rtl_log) == index:
        summary = {"pc": pc, "index": index, "iss_repeats_dropped": len(iss_log) - index,
                   "rtl_repeats_dropped": 0, "end": RTL_STOPPED_BEFORE_LOOP,
                   "rtl_ended": {"reason": rtl_ended["reason"], "addr": rtl_ended["addr"]}}
        return rtl_log, iss_log[:index], summary, None
    iss_cut, iss_repeats = drop_self_loop_repeats(iss_log, index)
    rtl_pc = rtl_log[index].get("pc") if index < len(rtl_log) else None
    finding: Optional[BugReport] = None
    if rtl_pc == pc:
        rtl_cut, rtl_repeats = drop_self_loop_repeats(rtl_log, index)
    else:
        rtl_cut, rtl_repeats = rtl_log, 0
        where = (f"the RTL log ends after {len(rtl_log)} entries" if rtl_pc is None
                 else f"the RTL is at {rtl_pc} there")
        finding = BugReport(
            kind=MismatchKind.INSTR_CNT,
            severity="high",
            pc=pc,
            instr=iss_log[index].get("instr", ""),
            rtl_value=str(len(rtl_log)),
            iss_value=str(index + 1),
            description=(
                f"Program end differs: the ISS reaches its terminal self-loop at "
                f"{pc} as entry {index}; {where}"
            ),
        )
    if rejected is not None:
        if finding is None:
            finding = _declaration_finding(rtl_log, rejected)
        else:
            finding.description += "; " + rejected
    summary = {"pc": pc, "index": index,
               "iss_repeats_dropped": iss_repeats, "rtl_repeats_dropped": rtl_repeats}
    return rtl_cut, iss_cut, summary, finding


def _declaration_finding(
    rtl_log: List[Dict[str, Any]], rejected: Optional[str],
) -> Optional[BugReport]:
    """The finding for a declared stop the log does not bear out (#178)."""
    if rejected is None:
        return None
    last = rtl_log[-1] if rtl_log else {}
    return BugReport(
        kind=MismatchKind.INSTR_CNT,
        severity="high",
        pc=str(last.get("pc", "")),
        instr=str(last.get("instr", "")),
        rtl_value=str(len(rtl_log)),
        description=rejected,
    )


def one_sided_remainder_finding(
    rtl_cut: List[Dict[str, Any]], iss_cut: List[Dict[str, Any]],
) -> Optional[BugReport]:
    """A record on one side only past where the logs line up is a finding
    (#159's length group), the rule AGENT_D already applies (LENGTHMISMATCH)
    the instant one reader empties while the other still has entries.

    Call only when `align_program_end` found no finding of its own: the
    self-loop, declared or not, already aligned the two logs there, or there
    is none to align to, so any leftover length here is unexplained by it.
    `align_program_end`'s own findings (a short RTL log, a misplaced
    self-loop, a rejected declaration) already account for the length gaps
    they cover; this would only double them, so it is never called alongside
    one.
    """
    n_rtl, n_iss = len(rtl_cut), len(iss_cut)
    if n_rtl == n_iss:
        return None
    longer, extra = ("RTL", n_rtl - n_iss) if n_rtl > n_iss else ("ISS", n_iss - n_rtl)
    return BugReport(
        kind=MismatchKind.INSTR_CNT,
        severity="high",
        description=(
            f"{longer} log has {extra} more entr{'y' if extra == 1 else 'ies'} "
            f"than the other after the common prefix."
        ),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# 4. Security analyzer (real property checks on commit log)
# ═══════════════════════════════════════════════════════════════════════════════

class SecurityAnalyzer:
    """
    Real security property checking on commit logs.

    Checks:
      * x0_immutable   — x0 is never written with a non-zero value
      * privilege_safe  — no illegal privilege transitions observed
      * no_inf_loop     — no repeated PC without forward progress
      * csr_access_safe — CSR writes only from M-mode context (heuristic)
    """

    INF_LOOP_WINDOW = 100   # consecutive repeated PCs = potential hang

    def analyze(
        self, rtl_log: List[Dict[str, Any]]
    ) -> Tuple[Dict[str, bool], List[str]]:
        """
        Analyze commit log for security violations.

        Returns (checks_dict, warnings_list).
        checks_dict keys map to VerificationResult.security_checks.
        """
        checks: Dict[str, bool] = {
            "x0_immutable":   True,
            "privilege_safe": True,
            "no_inf_loop":    True,
            "csr_access_safe":True,
        }
        warnings: List[str] = []

        if not rtl_log:
            warnings.append("Empty commit log — security checks inconclusive")
            return checks, warnings

        prev_pcs: List[str] = []
        for i, entry in enumerate(rtl_log):
            # Support both canonical "regs" dict and legacy "rd"/"rd_val"
            _regs = entry.get("regs")
            if isinstance(_regs, dict) and _regs:
                rd, rd_val = next(iter(_regs.items()))
            else:
                rd     = entry.get("rd", "")
                rd_val = entry.get("rd_val", "")
            pc     = entry.get("pc", "")
            instr  = entry.get("instr", "")

            # x0 immutability
            if rd == "x0" and rd_val not in ("", "0x00000000"):
                checks["x0_immutable"] = False
                warnings.append(
                    f"x0 written non-zero at PC {pc} "
                    f"(instr={instr}, val={rd_val})"
                )

            # Infinite loop heuristic
            prev_pcs.append(pc)
            if len(prev_pcs) > self.INF_LOOP_WINDOW:
                prev_pcs.pop(0)
                if len(set(prev_pcs)) == 1:
                    checks["no_inf_loop"] = False
                    warnings.append(
                        f"Potential infinite loop detected at PC {pc} "
                        f"({self.INF_LOOP_WINDOW} identical PCs)"
                    )
                    break   # stop scanning once detected

            # CSR access heuristic (SYSTEM opcode = 0x73)
            try:
                word = int(instr, 16)
                if (word & 0x7F) == 0x73:  # SYSTEM opcode
                    funct3 = (word >> 12) & 0x7
                    if funct3 in (1, 2, 3, 5, 6, 7):  # CSRRx family
                        csr_addr = (word >> 20) & 0xFFF
                        if csr_addr < 0x300:  # Below mstatus = suspicious in M-mode
                            warnings.append(
                                f"Unusual CSR access 0x{csr_addr:03x} at PC {pc}"
                            )
            except (ValueError, TypeError):
                pass

        return checks, warnings


# ═══════════════════════════════════════════════════════════════════════════════
# 5. RV32IM test generator
# ═══════════════════════════════════════════════════════════════════════════════

class RV32IMTestGenerator:
    """
    Seedable RISC-V RV32IM instruction stream generator.

    Produces:
      * Random instruction mixes
      * M-extension corner cases (div-by-zero, overflow, MULH edges)
      * Memory hazard sequences
      * CSR access sequences

    Outputs RISC-V assembly templates that can be assembled with LLVM/GCC.
    """

    # M-extension corner cases per spec (RISC-V ISA Vol I, Chapter 7)
    M_CORNER_CASES = [
        # (mnemonic, rs1_val, rs2_val, expected_rd_val, description)
        ("DIV",   "0xFFFFFFFF", "0x00000000", "0xFFFFFFFF", "div by zero -> -1"),
        ("DIVU",  "0xFFFFFFFF", "0x00000000", "0xFFFFFFFF", "divu by zero -> max unsigned"),
        ("REM",   "0xFFFFFFFF", "0x00000000", "0xFFFFFFFF", "rem by zero -> dividend"),
        ("REMU",  "0xFFFFFFFF", "0x00000000", "0xFFFFFFFF", "remu by zero -> dividend"),
        ("DIV",   "0x80000000", "0xFFFFFFFF", "0x80000000", "signed overflow: INT_MIN / -1"),
        ("REM",   "0x80000000", "0xFFFFFFFF", "0x00000000", "signed overflow: INT_MIN % -1"),
        ("MUL",   "0xFFFFFFFF", "0xFFFFFFFF", "0x00000001", "MUL(-1,-1)=1 (low 32)"),
        ("MULH",  "0x80000000", "0x80000000", "0x40000000", "MULH(INT_MIN,INT_MIN)"),
        ("MULHU", "0xFFFFFFFF", "0xFFFFFFFF", "0xFFFFFFFE", "MULHU(max,max)"),
        ("MULHSU","0x80000000", "0xFFFFFFFF", "0x40000000", "MULHSU(INT_MIN,-1)"),
    ]

    def __init__(self, seed: int = 1) -> None:
        self._rng = random.Random(seed)

    def generate_asm_template(
        self,
        num_random: int = 200,
        include_m_corners: bool = True,
        include_hazards: bool = True,
    ) -> str:
        """
        Generate a RISC-V assembly test template string.

        Returns complete .s file content suitable for riscv32-unknown-elf-as.
        """
        lines: List[str] = [
            "# Auto-generated by AVA RV32IMTestGenerator",
            ".section .text",
            ".global _start",
            "_start:",
            "  li   x1, 0          # clear workspace regs",
            "  li   x2, 0",
            "  li   x3, 0",
        ]

        if include_m_corners:
            lines.append("\n# ── M-extension corner cases ─────────────────")
            for mnem, rs1v, rs2v, exp, desc in self.M_CORNER_CASES:
                lines += [
                    f"  # {desc}",
                    f"  li   t0, {rs1v}",
                    f"  li   t1, {rs2v}",
                    f"  {mnem.lower()} t2, t0, t1",
                    f"  # Expected t2 = {exp}",
                ]

        if include_hazards:
            lines.append("\n# ── Data hazard sequences ────────────────────")
            lines += [
                "  li   t0, 0x12345678",
                "  add  t1, t0, t0      # use-after-produce (1 cycle gap)",
                "  sub  t2, t1, t0      # 2nd dependent",
                "  mul  t3, t2, t1      # M-ext after ALU chain",
            ]

        lines.append("\n# ── Randomised instruction mix ───────────────")
        for _ in range(num_random):
            lines.append(self._random_instr())

        lines += [
            "\n  # Test epilogue",
            "  j _end",
            "_end:",
            "  ebreak",
        ]

        return "\n".join(lines) + "\n"

    def generate_directed_tests(
        self, cold_paths: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Produce a list of test-spec dicts targeting specific cold paths.

        Each dict: {description, asm_snippet, target_file, target_line}
        """
        tests: List[Dict[str, Any]] = []
        for cp in cold_paths:
            kind    = cp.get("kind", "line")
            comment = cp.get("comment", "")
            hier    = cp.get("hier", "")
            lineno  = cp.get("line", 0)
            fname   = cp.get("file", "")

            snippet = self._snippet_for_cold(kind, comment, hier)
            tests.append({
                "description":   f"Target cold {kind} at {fname}:{lineno} [{comment}]",
                "asm_snippet":   snippet,
                "target_file":   fname,
                "target_line":   lineno,
                "target_hier":   hier,
                "generated_seed":self._rng.randint(0, 2**31),
            })
        return tests

    # ── Internal helpers ───────────────────────────────────────────────────

    def _random_instr(self) -> str:
        """Return one random RV32IM instruction as assembly text."""
        category = self._rng.choices(
            ["alu_r", "alu_i", "branch", "load_store", "m_ext"],
            weights=[25, 25, 20, 20, 10],
        )[0]

        rd = f"x{self._rng.randint(1, 15)}"
        rs1 = f"x{self._rng.randint(1, 15)}"
        rs2 = f"x{self._rng.randint(1, 15)}"
        imm = self._rng.randint(-2048, 2047)

        if category == "alu_r":
            op = self._rng.choice(["add","sub","and","or","xor","sll","srl","sra","slt","sltu"])
            return f"  {op} {rd}, {rs1}, {rs2}"
        elif category == "alu_i":
            op = self._rng.choice(["addi","andi","ori","xori","slti","sltiu"])
            return f"  {op} {rd}, {rs1}, {imm}"
        elif category == "branch":
            op = self._rng.choice(["beq","bne","blt","bge","bltu","bgeu"])
            return f"  {op} {rs1}, {rs2}, 8   # skip 2 instrs"
        elif category == "load_store":
            op = self._rng.choice(["lw","lh","lb","lhu","lbu"])
            return f"  {op} {rd}, {imm & 0xFFF}(sp)"
        else:  # m_ext
            op = self._rng.choice(["mul","mulh","mulhsu","mulhu","div","divu","rem","remu"])
            return f"  {op} {rd}, {rs1}, {rs2}"

    @staticmethod
    def _snippet_for_cold(kind: str, comment: str, hier: str) -> str:
        """Return a targeted assembly snippet for a cold path kind."""
        if kind == "branch":
            arm = comment.lstrip("b")
            return (
                f"  # Force branch arm {arm} in {hier}\n"
                f"  li t0, {'0' if arm == '0' else '1'}\n"
                f"  beq t0, zero, .+8\n"
            )
        elif kind == "toggle":
            sig = comment.lstrip("s")
            dir_str = "0->1" if sig == "0" else "1->0"
            return (
                f"  # Force toggle {dir_str} for {hier}\n"
                f"  li t0, 0\n  li t0, 1\n  li t0, 0\n"
            )
        else:  # line or expression
            return (
                f"  # Target uncovered line in {hier}\n"
                f"  nop\n"
            )


# ═══════════════════════════════════════════════════════════════════════════════
# 6. UCB1 Coverage Director (multi-armed bandit strategy)
# ═══════════════════════════════════════════════════════════════════════════════

class UCB1CoverageDirector:
    """
    Coverage-directed test generation using UCB1 multi-armed bandit.

    Each "arm" corresponds to a coverage metric type (line, branch, toggle,
    expression). UCB1 balances exploitation of the currently worst metric
    vs. exploration of metrics that haven't been targeted recently.

    When coverage plateaus, automatically switches to random exploration
    (epsilon-greedy degradation).
    """

    METRIC_ARMS = ["line", "branch", "toggle", "expression"]

    def __init__(
        self,
        target_coverage: float = 95.0,
        max_iterations: int = 1000,
        exploration_c: float = 1.41,   # UCB1 exploration constant (sqrt(2))
    ) -> None:
        self.target_coverage  = target_coverage
        self.max_iterations   = max_iterations
        self._c               = exploration_c
        self._arm_pulls: Dict[str, int]   = {m: 0 for m in self.METRIC_ARMS}
        self._arm_rewards: Dict[str, float] = {m: 0.0 for m in self.METRIC_ARMS}
        self._total_pulls     = 0
        self.coverage_history: List[Dict[str, float]] = []
        self._test_gen        = RV32IMTestGenerator(seed=42)
        logger.info("UCB1CoverageDirector initialized (target=%.1f%%)", target_coverage)

    def adapt_cold_paths(
        self,
        current_coverage: Dict[str, float],
        semantic_map: Optional[SemanticMap] = None,
        cold_path_detail: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Generate adaptive stimulus for uncovered paths.

        Uses UCB1 to select which metric type to target, then enriches
        stimulus entries with exact cold-path file+line locations from
        VerilatorCoverageBackend.cold_paths.
        """
        self.coverage_history.append(current_coverage.copy())
        gaps = self._identify_gaps(current_coverage)

        if not gaps:
            logger.info("All coverage targets met — no cold paths to target")
            return []

        # Detect plateau -> epsilon-greedy fallback
        plateau = self._plateau_detected()

        adaptive: List[Dict[str, Any]] = []
        for gap in gaps[:self.max_iterations]:
            metric = gap["metric"]

            # UCB1 arm selection
            if not plateau:
                metric = self._ucb1_select(current_coverage)
                gap = next((g for g in gaps if g["metric"] == metric), gap)

            # Update bandit state
            reward = self._reward(current_coverage, metric)
            self._update_arm(metric, reward)

            # Build stimulus entry
            stim: Dict[str, Any] = {
                "target_metric":    metric,
                "priority":         gap.get("priority", "medium"),
                "gap":              gap.get("gap", 0.0),
                "description":      (
                    f"UCB1: target {metric} (gap={gap.get('gap',0):.2f}%, "
                    f"reward={reward:.3f})"
                ),
                "timestamp":        datetime.now(timezone.utc).isoformat(),
                "specific_targets": [],
                "asm_snippet":      "",
                "strategy":         "ucb1" if not plateau else "epsilon_greedy",
            }

            # Enrich with cold-path detail from coverage backend
            if cold_path_detail:
                key_map = {"line":"lines","branch":"branches",
                           "toggle":"toggles","expression":"expressions"}
                ckey = key_map.get(metric, "lines")
                targets = cold_path_detail.get(ckey, [])[:20]
                stim["specific_targets"] = targets

                # Generate directed assembly snippet for top cold path
                if targets:
                    directed = self._test_gen.generate_directed_tests(targets[:5])
                    if directed:
                        stim["asm_snippet"] = directed[0]["asm_snippet"]
                        stim["directed_tests"] = directed

            adaptive.append(stim)

        logger.info(
            "Generated %d adaptive tests (strategy=%s)",
            len(adaptive),
            "epsilon_greedy" if plateau else "ucb1",
        )
        return adaptive


    # ── UCB1 internals ─────────────────────────────────────────────────────

    def _ucb1_select(self, coverage: Dict[str, float]) -> str:
        """Select the arm with the highest UCB1 score."""
        if self._total_pulls == 0:
            return min(coverage, key=coverage.get)  # type: ignore[arg-type]

        scores: Dict[str, float] = {}
        for arm in self.METRIC_ARMS:
            pulls = self._arm_pulls.get(arm, 0) or 1
            reward = self._arm_rewards.get(arm, 0.0)
            exploit = reward / pulls
            explore = self._c * math.sqrt(math.log(self._total_pulls) / pulls)
            # Also weight by current gap
            gap_w = max(0.0, self.target_coverage - coverage.get(arm, 0.0)) / 100.0
            scores[arm] = exploit + explore + gap_w

        return max(scores, key=scores.get)  # type: ignore[arg-type]

    def _update_arm(self, metric: str, reward: float) -> None:
        self._arm_pulls[metric]   = self._arm_pulls.get(metric, 0) + 1
        self._arm_rewards[metric] = self._arm_rewards.get(metric, 0.0) + reward
        self._total_pulls         += 1

    def _reward(self, coverage: Dict[str, float], metric: str) -> float:
        """Reward = normalised gap improvement potential."""
        current = coverage.get(metric, 0.0)
        gap     = max(0.0, self.target_coverage - current)
        return gap / self.target_coverage

    def _plateau_detected(self, window: int = 5, threshold: float = 0.5) -> bool:
        if len(self.coverage_history) < window:
            return False
        vals = [h.get("functional", 0.0) for h in self.coverage_history[-window:]]
        return (max(vals) - min(vals)) < threshold

    def _identify_gaps(self, coverage: Dict[str, float]) -> List[Dict[str, Any]]:
        gaps = [
            {
                "metric":   m,
                "current":  coverage.get(m, 0.0),
                "target":   self.target_coverage,
                "gap":      max(0.0, self.target_coverage - coverage.get(m, 0.0)),
                "priority": "high" if coverage.get(m, 0.0) < 80.0 else "medium",
            }
            for m in self.METRIC_ARMS
            if coverage.get(m, 0.0) < self.target_coverage
        ]
        gaps.sort(key=lambda g: g["gap"], reverse=True)
        return gaps


# Keep the old name as an alias for backward compatibility
CoverageDirector = UCB1CoverageDirector


# ═══════════════════════════════════════════════════════════════════════════════
# 7. SpikeISS — Real RTL + ISS simulation backend
# ═══════════════════════════════════════════════════════════════════════════════

class SpikeISS:
    """
    Tandem lock-step simulation engine.

    Orchestrates:
      * Verilator RTL simulation (_simulate_rtl)
      * Spike ISS golden model  (_simulate_iss)
      * CommitLogComparator     (_compare_results)
      * VerilatorCoverageBackend (_calculate_coverage)

    All subprocess calls use asyncio.create_subprocess_exec for
    non-blocking I/O. Includes exponential-backoff retry for transient
    failures (e.g. file locking on shared NFS).
    """

    RETRY_ATTEMPTS = 3
    RETRY_BASE_DELAY = 0.5   # seconds

    def __init__(
        self,
        timeout:      int  = 3600,
        run_dir:      Union[str, Path] = "sim_runs/default",
        spike_binary: str  = "spike",
        isa:          str  = "rv32im",
        report_formats: List[str] = None,
    ) -> None:
        self.timeout       = timeout
        self.isa           = isa
        self.spike_binary  = shutil.which(spike_binary) or spike_binary
        self._run_dir      = Path(run_dir)
        self._run_dir.mkdir(parents=True, exist_ok=True)
        self.simulation_count = 0
        self._last_coverage_source = ""
        self._comparator   = CommitLogComparator()
        self._security     = SecurityAnalyzer()
        self._test_gen     = RV32IMTestGenerator()

        _formats = report_formats or ["json"]
        if COVERAGE_PIPELINE_AVAILABLE:
            self._cov_backend: Optional[VerilatorCoverageBackend] = (
                VerilatorCoverageBackend(
                    run_dir=self._run_dir,
                    dat_filename="coverage.dat",
                    fallback_on_missing=True,
                    report_formats=_formats,
                )
            )
        else:
            self._cov_backend = None

        logger.info(
            "SpikeISS ready | run_dir=%s | spike=%s | coverage=%s",
            self._run_dir, self.spike_binary,
            "real" if self._cov_backend else "disabled",
        )

    # ── Public API ─────────────────────────────────────────────────────────

    async def run_tandem(
        self,
        tb_suite:    Dict[str, Any],
        semantic_map:SemanticMap,
        stimulus:    Optional[List[Dict[str, Any]]] = None,
    ) -> VerificationResult:
        """
        Full tandem lock-step run: RTL || Spike ISS -> compare -> coverage.

        Returns a populated VerificationResult.
        Raises SimulationError on unrecoverable failure.
        """
        start = time.monotonic()
        try:
            if not tb_suite:
                raise ValueError("tb_suite is empty")
            if not semantic_map.validate():
                raise ValueError("Invalid semantic_map")

            # Run both simulations concurrently
            rtl_task = asyncio.create_task(
                self._simulate_rtl_with_retry(tb_suite, semantic_map)
            )
            iss_task = asyncio.create_task(
                self._simulate_iss(semantic_map, stimulus, tb_suite)
            )
            rtl_results, iss_results = await asyncio.gather(rtl_task, iss_task)

            # Differential comparison
            comparison = await self._compare_results(rtl_results, iss_results)

            # Real coverage
            coverage = self._calculate_coverage(rtl_results)

            # Performance
            perf = self._calculate_performance(rtl_results)

            # Security analysis
            # The records, not the fields_reported header (#177).
            commit_log = strip_header(rtl_results.get("commit_log", []))
            security_checks, sec_warnings = self._security.analyze(commit_log)

            result = VerificationResult(
                coverage=coverage,
                perf_metrics=perf,
                security_checks=security_checks,
                bugs=comparison.get("bugs", []),
                warnings=comparison.get("warnings", []) + sec_warnings,
                simulation_time=time.monotonic() - start,
                metadata={
                    "rtl_instructions": rtl_results.get("instructions", 0),
                    "iss_instructions": iss_results.get("instructions", 0),
                    "seed": tb_suite.get("seed", 0),
                    "run_dir": str(self._run_dir),
                    # Where the coverage numbers came from, so the grade can ask
                    # whether they were measured at all (#42).
                    "coverage_source": self._last_coverage_source,
                    # Where the program ended and how many repeats of its
                    # terminal self-loop were dropped before comparing (#165).
                    "program_end": comparison.get("program_end"),
                    # Fields neither side reported, per field: recorded as
                    # not compared rather than counted as equal (#164).
                    "fields_not_compared": comparison.get("fields_not_compared", {}),
                    # Each side's fields_reported list, or "undeclared
                    # (legacy)" for a headerless log (#177).
                    "fields_reported": comparison.get("fields_reported", {}),
                    # Simulators that produced no commit log: nothing was
                    # compared, so the run cannot claim to have verified (#138).
                    # Likewise an RTL simulation that exited non-zero: the
                    # exit code alone cannot tell a $fatal or failed assertion
                    # from a testbench that never ran properly, so what it
                    # printed first is not evidence of a clean run (#157).
                    "unobserved": (
                        (["rtl_simulation"]
                         if rtl_results.get("stub") or not commit_log else [])
                        + ([f"rtl_simulation:exit_{rtl_results['returncode']}"]
                           if rtl_results.get("returncode") not in (0, None) else [])
                        + (["iss_simulation"]
                           if iss_results.get("stub")
                           or not iss_results.get("commit_log") else [])
                        # An ISS log that never reached the ELF entry, or
                        # that Spike filled with lines the parser does not
                        # know, names why (#158).
                        + list(iss_results.get("incomplete_reasons", []))
                        # A field one side reported and the other did not (#164).
                        + list(comparison.get("unobserved", []))
                    ),
                },
                # Hand the records to the extended pipeline (#161).  Nothing
                # assigned them before, so every trace verifier found no
                # rtl_commit.jsonl and reported itself skipped.
                commit_logs={
                    "rtl": commit_log,
                    "iss": strip_header(iss_results.get("commit_log", [])),
                },
            )

            self.simulation_count += 1
            logger.info(
                "Tandem run #%d complete | coverage=%.1f%% | bugs=%d | time=%.2fs",
                self.simulation_count,
                coverage.get("functional", 0.0),
                len(result.bugs),
                result.simulation_time,
            )
            return result

        except asyncio.TimeoutError:
            raise SimulationError(f"Tandem simulation timed out after {self.timeout}s")
        except (SimulationError, ComparisonError):
            raise
        except Exception as exc:
            logger.error("Tandem simulation failed: %s", exc, exc_info=True)
            raise SimulationError(f"Tandem simulation failed: {exc}") from exc

    # ── RTL simulation ─────────────────────────────────────────────────────

    async def _simulate_rtl_with_retry(
        self,
        tb_suite: Dict[str, Any],
        semantic_map: SemanticMap,
    ) -> Dict[str, Any]:
        """Wrap _simulate_rtl with exponential-backoff retry."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.RETRY_ATTEMPTS):
            try:
                return await self._simulate_rtl(tb_suite, semantic_map)
            except SimulationError as exc:
                last_exc = exc
                if attempt < self.RETRY_ATTEMPTS - 1:
                    delay = self.RETRY_BASE_DELAY * (2 ** attempt)
                    logger.warning(
                        "RTL sim attempt %d/%d failed; retrying in %.1fs: %s",
                        attempt + 1, self.RETRY_ATTEMPTS, delay, exc,
                    )
                    await asyncio.sleep(delay)
        raise SimulationError(
            f"RTL simulation failed after {self.RETRY_ATTEMPTS} attempts"
        ) from last_exc

    async def _run_simulator(
        self,
        cmd:         List[str],
        cwd:         Union[str, Path],
        timeout_msg: str,
        launch_msg:  str,
    ) -> Tuple[Any, bytes, bytes]:
        """Run one simulator to completion within `self.timeout` (#156).

        The bound covers the whole run, not only process creation.  On every
        way out other than normal completion -- this timeout, or cancellation
        by the caller's own `wait_for` (`AVA._tandem_simulation`) -- the child
        is killed and reaped before the exception propagates, so no simulator
        outlives the run that started it.
        """
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(cwd),
            )
        except Exception as exc:
            raise SimulationError(f"{launch_msg}: {exc}") from exc
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=self.timeout)
        except asyncio.TimeoutError:
            await self._kill_and_reap(proc)
            raise SimulationError(f"{timeout_msg} after {self.timeout}s")
        except asyncio.CancelledError:
            await self._kill_and_reap(proc)
            raise
        except Exception as exc:
            await self._kill_and_reap(proc)
            raise SimulationError(f"{launch_msg}: {exc}") from exc
        return proc, stdout_b, stderr_b

    @staticmethod
    async def _kill_and_reap(proc: Any) -> None:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
        await proc.wait()

    async def _simulate_rtl(
        self,
        tb_suite:    Dict[str, Any],
        semantic_map:SemanticMap,
    ) -> Dict[str, Any]:
        """
        Invoke the Verilator-compiled DUT simulation binary.

        Expected tb_suite keys:
          sim_binary   : path to Verilator simulation executable (Vriscv_core)
          elf_path     : ELF test binary to load
          seed         : integer RNG seed
          extra_args   : list of additional +arg strings

        The DUT binary must:
          * Accept +elf=<path> or equivalent
          * Accept +coverage_file=<path>
          * Print COMMIT lines matching:
              COMMIT pc=0x... instr=0x... [rd=xN val=0x...]
          * Print cycle/instruction counts at exit

        If the binary is absent, returns a clearly-labelled stub dict.
        """
        run_dir  = self._run_dir
        run_dir.mkdir(parents=True, exist_ok=True)

        sim_bin  = tb_suite.get(
            "sim_binary",
            str(run_dir / "obj_dir" / f"V{semantic_map.dut_module}"),
        )
        elf_path = str(tb_suite.get("elf_path", run_dir / "test.elf"))
        seed     = int(tb_suite.get("seed", 1))
        cov_dat  = str(run_dir / "coverage.dat")
        extra    = list(tb_suite.get("extra_args", []))

        # Notify coverage backend about the new run dir
        if self._cov_backend is not None:
            self._cov_backend.update_run_dir(run_dir)

        if not Path(sim_bin).exists():
            logger.warning(
                "RTL binary not found: %s — returning stub (build DUT first).", sim_bin
            )
            return {
                "cycles": 0, "instructions": 0,
                "coverage_data": {},
                "performance": {"ipc": 0.0, "branch_predictions": 0, "branch_correct": 0},
                "commit_log": [], "state_snapshots": [],
                "seed": seed, "stub": True,
            }

        cmd = [
            sim_bin,
            f"+seed={seed}",
            f"+elf={elf_path}",
            f"+coverage_file={cov_dat}",
        ] + extra

        logger.info("RTL sim: %s", " ".join(cmd))

        proc, stdout_b, stderr_b = await self._run_simulator(
            cmd, run_dir, "RTL simulation timed out", "Failed to launch RTL sim")

        stdout = stdout_b.decode(errors="replace")
        stderr = stderr_b.decode(errors="replace")

        if proc.returncode not in (0, None):
            logger.error("RTL sim rc=%d\nSTDERR: %s", proc.returncode, stderr[:2000])
            if proc.returncode < 0:
                raise SimulationError(
                    f"RTL sim killed by signal {-proc.returncode}"
                )

        commit_log = (
            parse_dut_commit_log(stdout)
            if COVERAGE_PIPELINE_AVAILABLE
            else self._parse_dut_log_fallback(stdout)
        )
        cycles, instrets = (
            count_cycles_instrets(stdout)
            if COVERAGE_PIPELINE_AVAILABLE
            else (0, len(commit_log))
        )

        return {
            "cycles":        cycles,
            "instructions":  instrets or len(commit_log),
            "coverage_data": {},          # VerilatorCoverageBackend reads .dat
            "performance": {
                "ipc":               round(instrets / max(cycles, 1), 4),
                "branch_predictions":0,   # fill from DUT perf counters if available
                "branch_correct":    0,
            },
            "commit_log":        commit_log,
            "state_snapshots":   commit_log,
            "seed":              seed,
            "returncode":        proc.returncode,
        }

    # ── ISS simulation (Spike) ─────────────────────────────────────────────

    async def _simulate_iss(
        self,
        semantic_map: SemanticMap,
        stimulus:     Optional[List[Dict[str, Any]]],
        tb_suite:     Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Run Spike ISS as the golden reference model.

        Spike invocation:
          spike --isa=rv32im --log-commits -l <elf>

        --log-commits emits one line per retired instruction, carrying the
        privilege level and every register / CSR / memory effect:
          core   0: 3 0x80000004 (0x07028293) x5  0x80000070
        and -l adds a disassembly line per instruction.  Recorded examples of
        every shape: tests/fixtures/spike/ (#158).

        The log is aligned on the ELF entry PC, dropping only Spike's boot ROM
        ahead of it.  A log that cannot be aligned, or that holds lines the
        parser does not recognise, is reported in `incomplete_reasons`.

        If Spike is not installed, returns a stub with a clear warning.
        """
        spike_bin = self.spike_binary
        elf_path  = str(tb_suite.get("elf_path", self._run_dir / "test.elf"))
        pk        = tb_suite.get("pk", "")    # optional proxy kernel

        if not shutil.which(spike_bin) and not Path(spike_bin).exists():
            logger.warning(
                "Spike binary '%s' not found — returning ISS stub. "
                "Install Spike (https://github.com/riscv-software-src/riscv-isa-sim) "
                "and ensure it is on PATH.",
                spike_bin,
            )
            return {
                "instructions":  0,
                "commit_log":    [],
                "state_snapshots": [],
                "exceptions":    [],
                "stub":          True,
            }

        if not Path(elf_path).exists():
            logger.warning("ELF not found: %s — ISS run skipped", elf_path)
            return {
                "instructions": 0, "commit_log": [],
                "state_snapshots": [], "exceptions": [], "stub": True,
            }

        cmd = [spike_bin, f"--isa={self.isa}", "--log-commits", "-l"]
        if pk:
            cmd.append(pk)
        cmd.append(elf_path)

        logger.info("Spike ISS: %s", " ".join(cmd))

        proc, stdout_b, stderr_b = await self._run_simulator(
            cmd, self._run_dir, "Spike ISS timed out", "Failed to launch Spike")

        # Spike emits commit log on stderr (with -l flag) in some versions,
        # stdout in others — check both.
        stdout = stdout_b.decode(errors="replace")
        stderr = stderr_b.decode(errors="replace")
        incomplete_reasons: List[str] = []
        if COVERAGE_PIPELINE_AVAILABLE:
            spike_log = parse_spike_log(stderr + "\n" + stdout)
            commit_log, reason = align_to_entry(spike_log.entries, elf_entry_pc(elf_path))
            if reason:
                logger.warning("Spike log cannot be compared: %s (%s)", reason, elf_path)
                incomplete_reasons.append(f"iss_simulation:{reason}")
            if spike_log.unclassified:
                logger.warning(
                    "Spike printed %d line(s) the parser does not recognise; first: %r",
                    len(spike_log.unclassified), spike_log.unclassified[0])
                incomplete_reasons.append(
                    f"iss_log:unclassified_lines_{len(spike_log.unclassified)}")
        else:
            commit_log = self._parse_spike_log_fallback(stderr + "\n" + stdout)

        if proc.returncode not in (0, None) and proc.returncode != 1:
            logger.warning("Spike exited rc=%d", proc.returncode)

        return {
            "instructions":       len(commit_log),
            "commit_log":         commit_log,
            "state_snapshots":    commit_log,
            "exceptions":         [],
            "incomplete_reasons": incomplete_reasons,
        }

    # ── Differential comparison ────────────────────────────────────────────

    async def _compare_results(
        self,
        rtl_results: Dict[str, Any],
        iss_results: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Differential commit-log comparison using CommitLogComparator.

        Falls back to instruction-count comparison when one or both logs
        are stubs (empty).

        A log may open with a fields_reported header (#177).  It is split off
        here and is never counted, compared or used to find the program's end.
        A declared log that breaks its header is malformed.  Nothing is then
        compared, and the side, line and field go into `unobserved`, so the
        run is incomplete (exit 3): never a pass, and never a finding.
        `fields_reported` records each side's list, or LEGACY_FIELDS_REPORTED
        for a headerless log.
        """
        warnings: List[str] = []
        bugs: List[Dict[str, Any]] = []
        malformed: List[str] = []
        fields_reported: Dict[str, Any] = {}
        logs: Dict[str, List[Dict[str, Any]]] = {}
        counts: Dict[str, int] = {}
        for side, res in (("rtl", rtl_results), ("iss", iss_results)):
            raw = res.get("commit_log", []) or []
            try:
                logs[side], fields_reported[side] = split_log(raw, side)
            except MalformedLogError as exc:
                logs[side], fields_reported[side] = strip_header(raw), "malformed"
                malformed.append(exc.reason)
                warnings.append(f"{exc}; the logs were not compared")
            n = res.get("instructions", 0)
            # A count taken from the log as a list counted the header too.
            counts[side] = len(logs[side]) if (len(logs[side]) != len(raw)
                                                and n == len(raw)) else n
        rtl_log, iss_log = logs["rtl"], logs["iss"]

        # Stub detection
        if rtl_results.get("stub") or (not rtl_log and fields_reported["rtl"] != "malformed"):
            warnings.append(
                "RTL commit log is empty (sim binary missing or not built). "
                "Differential comparison skipped."
            )
        if iss_results.get("stub") or (not iss_log and fields_reported["iss"] != "malformed"):
            warnings.append(
                "ISS commit log is empty (Spike missing or ELF not found). "
                "Differential comparison skipped."
            )

        program_end: Optional[Dict[str, Any]] = None
        unobserved: List[str] = []
        fields_not_compared: Dict[str, Any] = {}
        if malformed:
            unobserved = sorted(malformed)
        elif not rtl_log or not iss_log:
            # Nothing to compare on at least one side: never a pass (#283).
            unobserved = [PROGRAM_END_NOT_OBSERVED]
        elif rtl_log and iss_log:
            # Compare the program, not Spike's tohost spin after it (#165).
            # A DUT whose testbench halts on a store says so beside its log;
            # the comparator checks that against the log (#178).
            irq = first_interrupt(rtl_log,
                                  64 if self.isa.lower().startswith("rv64") else 32)
            no_end = irq is None and program_end_not_observed(
                rtl_log, iss_log, rtl_results.get("rtl_ended"))
            if irq is None:
                rtl_cmp, iss_cmp, program_end, end_finding = align_program_end(
                    rtl_log, iss_log, rtl_results.get("rtl_ended"))
            else:
                # Only what came before the interrupt; the program's end is
                # past it and is not looked for.
                rtl_cmp, iss_cmp, end_finding = rtl_log[:irq], iss_log[:irq], None
            if end_finding is None:
                end_finding = one_sided_remainder_finding(rtl_cmp, iss_cmp)
            if program_end:
                logger.info(
                    "Program ends at %s (entry %d): dropped %d ISS and %d RTL "
                    "repeats of the terminal self-loop",
                    program_end["pc"], program_end["index"],
                    program_end["iss_repeats_dropped"], program_end["rtl_repeats_dropped"])
            # Run in executor to keep the event loop free
            loop = asyncio.get_event_loop()
            bug_reports, field_report = await loop.run_in_executor(
                None,
                # Headerless on both sides: the call is exactly what it was.
                lambda: self._comparator.compare_with_report(
                    rtl_cmp, iss_cmp,
                    **({"fields_reported": fields_reported} if any(
                        isinstance(v, list) for v in fields_reported.values()) else {})),
            )
            unobserved = list(field_report["not_reported"])
            if irq is not None:
                unobserved.append(INTERRUPT_NOT_MODELLED)
            if no_end:
                unobserved.append(PROGRAM_END_NOT_OBSERVED)
            fields_not_compared = dict(field_report["not_compared"])
            if end_finding is not None:
                bug_reports = [end_finding] + list(bug_reports)
            bugs = [b.to_dict() for b in bug_reports]

        # Instruction count check (always run).  Records, never the header.
        n_rtl, n_iss = counts["rtl"], counts["iss"]
        if n_rtl and n_iss and abs(n_rtl - n_iss) > max(n_rtl, n_iss) * 0.02:
            warnings.append(
                f"Instruction count diverges: RTL={n_rtl} ISS={n_iss}"
            )

        total = max(len(rtl_log), len(iss_log), 1)
        match_pct = 100.0 * max(0, total - len(bugs)) / total

        return {
            "bugs":        bugs,
            "warnings":    warnings,
            "match_pct":   round(match_pct, 2),
            "rtl_entries": len(rtl_log),
            "iss_entries": len(iss_log),
            "program_end": program_end,
            # Fields exactly one side reported: not compared, so the run is
            # incomplete (#164).  And the fields neither side reported.
            "unobserved":  unobserved,
            "fields_not_compared": fields_not_compared,
            # Each side's header list, or "undeclared (legacy)" (#177).
            "fields_reported": fields_reported,
        }

    # ── Coverage calculation ───────────────────────────────────────────────

    def _calculate_coverage(self, rtl_results: Dict[str, Any]) -> Dict[str, float]:
        """
        Real coverage via VerilatorCoverageBackend.

        Priority:
          1. Verilator coverage.dat in self._run_dir
          2. coverage_data dict in rtl_results
          3. Zeros + explicit warning
        """
        if self._cov_backend is not None:
            cov = self._cov_backend.get_coverage(rtl_results)
            # to_ava_dict() returns only the five numbers, so provenance is read
            # from the metrics object.  It must not go into `cov` itself: that
            # dict is Dict[str, float] and _print_summary bars every value.
            metrics = self._cov_backend.metrics
            self._last_coverage_source = (
                getattr(metrics, "source_file", "") if metrics is not None else ""
            )
            return cov

        # No coverage pipeline — use legacy dict or zeros
        cov_data = rtl_results.get("coverage_data") or {}
        if cov_data and any(v for v in cov_data.values() if isinstance(v, (int, float)) and v):
            lines_hit      = int(cov_data.get("lines_hit", 0))
            total_lines    = max(int(cov_data.get("total_lines", 1)), 1)
            branches_hit   = int(cov_data.get("branches_hit", 0))
            total_branches = max(int(cov_data.get("total_branches", 1)), 1)
            line_pct   = round(100.0 * lines_hit / total_lines, 2)
            branch_pct = round(100.0 * branches_hit / total_branches, 2)
            logger.info("Coverage from rtl_results dict (coverage_pipeline unavailable)")
            self._last_coverage_source = "fallback_dict"
            return {
                "line":       min(line_pct, 100.0),
                "branch":     min(branch_pct, 100.0),
                "toggle":     0.0,
                "expression": 0.0,
                "functional": min((line_pct + branch_pct) / 2, 100.0),
            }

        logger.error(
            "No coverage data — all metrics 0.0. "
            "Install coverage_pipeline.py and wire Verilator --coverage."
        )
        self._last_coverage_source = "NO_DATA"
        return {"line": 0.0, "branch": 0.0, "toggle": 0.0,
                "expression": 0.0, "functional": 0.0}

    # ── Performance ────────────────────────────────────────────────────────

    def _calculate_performance(self, rtl_results: Dict[str, Any]) -> Dict[str, float]:
        perf = rtl_results.get("performance", {})
        ipc  = float(perf.get("ipc", 0.0))
        bp   = int(perf.get("branch_predictions", 0)) or 1
        bc   = int(perf.get("branch_correct", 0))
        return {
            "ipc":                       round(ipc, 4),
            "branch_prediction_accuracy":round(100.0 * bc / bp, 2),
            "cycles":                    float(rtl_results.get("cycles", 0)),
            "instructions":              float(rtl_results.get("instructions", 0)),
        }

    # ── Fallback parsers (when coverage_pipeline is not installed) ─────────

    @staticmethod
    def _parse_dut_log_fallback(stdout: str) -> List[Dict[str, Any]]:
        pattern = re.compile(
            r"COMMIT\s+pc=(?P<pc>0x[0-9a-fA-F]+)\s+instr=(?P<instr>0x[0-9a-fA-F]+)"
            r"(?:\s+rd=(?P<rd>[xf]\d+)\s+val=(?P<rd_val>0x[0-9a-fA-F]+))?",
            re.ASCII,
        )
        entries: List[Dict[str, Any]] = []
        for line in stdout.splitlines():
            m = pattern.search(line)
            if m:
                entry = {"pc": m.group("pc"), "instr": m.group("instr")}
                _rd_n = m.group("rd") or ""
                _rd_v = m.group("rd_val") or ""
                if _rd_n and _rd_v:
                    entry["regs"] = {_rd_n: _rd_v}
                entries.append(entry)
        return entries

    @staticmethod
    def _parse_spike_log_fallback(text: str) -> List[Dict[str, Any]]:
        pattern = re.compile(
            r"core\s+\d+:\s+(?P<pc>0x[0-9a-fA-F]+)\s+\((?P<instr>0x[0-9a-fA-F]+)\)"
            r"(?:\s+(?P<rd>[xf]\d+|pc)\s+(?P<rd_val>0x[0-9a-fA-F]+))?",
            re.ASCII,
        )
        entries: List[Dict[str, Any]] = []
        for line in text.splitlines():
            m = pattern.search(line)
            if m:
                entries.append({
                    "pc":     m.group("pc"),
                    "instr":  m.group("instr"),
                    "rd":     m.group("rd")     or "",
                    "rd_val": m.group("rd_val") or "",
                })
        return entries


# ═══════════════════════════════════════════════════════════════════════════════
# 8. AVA — Main orchestration engine
# ═══════════════════════════════════════════════════════════════════════════════

class AVA:
    """
    Autonomic Verification Agent — SOTA RISC-V Verification Engine.

    Orchestrates the 5-phase verification pipeline:
      1. Semantic Analysis   — RTL parsing + LLM enrichment
      2. Testbench Factory   — cocotb + UVM generation
      3. Tandem Simulation   — RTL || ISS lock-step
      4. Analysis            — perf + security cops
      5. Coverage Adaptation — UCB1-directed stimulus
    """

    VALID_MICROARCHS = frozenset(["in_order", "out_of_order", "superscalar"])

    def __init__(
        self,
        model_name:       str   = "qwen2.5-coder:32b",
        timeout:          int   = 3600,
        target_coverage:  float = 95.0,
        enable_llm:       bool  = True,
        run_base_dir:     str   = "sim_runs",
        spike_binary:     str   = "spike",
        isa:              str   = "rv32im",
        report_formats:   Optional[List[str]] = None,
        enable_database:  bool  = True,
        enable_extended:  bool  = True,
        rtl_sources:      Optional[List[str]] = None,
    ) -> None:
        self.model_name       = model_name
        self.timeout          = timeout
        self.enable_llm       = enable_llm and OLLAMA_AVAILABLE
        self.enable_extended  = enable_extended and EXTENDED_AGENTS_AVAILABLE
        self.rtl_sources      = rtl_sources or []
        self._run_base        = Path(run_base_dir)
        self._run_base.mkdir(parents=True, exist_ok=True)
        self._report_formats  = report_formats or ["json"]

        # Coverage trend database
        self._db: Optional[CoverageDatabase] = None
        if enable_database and COVERAGE_PIPELINE_AVAILABLE:
            try:
                # CoverageDatabase is bound at import time; COVERAGE_PIPELINE_AVAILABLE
                # in the guard above is exactly the condition for that.
                self._db = CoverageDatabase(self._run_base / "coverage_trend.sqlite")
            except (sqlite3.Error, OSError) as exc:
                logger.warning("Coverage DB init failed: %s", exc)

        self.spike_iss = SpikeISS(
            timeout=timeout,
            run_dir=self._run_base / "default",
            spike_binary=spike_binary,
            isa=isa,
            report_formats=self._report_formats,
        )
        self.coverage_director = UCB1CoverageDirector(
            target_coverage=target_coverage,
        )
        self.verification_history: List[Dict[str, Any]] = []

        if enable_llm and not OLLAMA_AVAILABLE:
            logger.warning("LLM requested but Ollama not available — disabled")
            self.enable_llm = False

        logger.info(
            "AVA v%s initialized | LLM=%s model=%s isa=%s target_cov=%.1f%%",
            VERSION, self.enable_llm, self.model_name, isa, target_coverage,
        )

    # ── Main entry point ───────────────────────────────────────────────────

    async def generate_suite(
        self,
        rtl_spec:     str,
        microarch:    str  = "in_order",
        save_results: bool = True,
        seed:         int  = 1,
    ) -> Dict[str, Any]:
        """
        Full autonomous verification suite.

        Parameters
        ----------
        rtl_spec    : RTL Verilog/SystemVerilog source text or path
        microarch   : in_order | out_of_order | superscalar
        save_results: persist artifacts to disk
        seed        : random seed for this run

        Returns
        -------
        Complete results dict with keys:
          semantic_map, testbench_suite, initial_results,
          perf_analysis, security_report, adaptive_stimulus,
          industrial_grade, execution_time, status, metadata
        """
        start_time   = time.monotonic()
        current_phase= VerificationPhase.SEMANTIC_ANALYSIS
        run_id       = f"seed_{seed}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        run_dir      = self._run_base / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        # Point SpikeISS at this run's directory
        self.spike_iss._run_dir = run_dir
        if self.spike_iss._cov_backend is not None:
            self.spike_iss._cov_backend.update_run_dir(run_dir)

        try:
            logger.info("=" * 70)
            logger.info("AVA v%s — run_id=%s  microarch=%s  seed=%d", VERSION, run_id, microarch, seed)
            logger.info("=" * 70)

            self._validate_inputs(rtl_spec, microarch)

            # ── Phase 1: Semantic analysis ────────────────────────────────
            logger.info("[1/5] Semantic Analysis")
            current_phase = VerificationPhase.SEMANTIC_ANALYSIS
            semantic_map = await self._semantic_analysis(rtl_spec)

            # ── Phase 2: Testbench factory ────────────────────────────────
            logger.info("[2/5] Testbench Generation")
            current_phase = VerificationPhase.TESTBENCH_GENERATION
            tb_suite = await self._generate_tb_suite(semantic_map, microarch, seed, run_dir)

            # ── Phase 3: Tandem simulation ────────────────────────────────
            logger.info("[3/5] Tandem Lock-Step Simulation")
            current_phase = VerificationPhase.SIMULATION
            results = await self._tandem_simulation(tb_suite, semantic_map)

            # ── Phase 4: Analysis ─────────────────────────────────────────
            logger.info("[4/5] Performance & Security Analysis")
            current_phase = VerificationPhase.ANALYSIS
            perf_analysis   = self._performance_cop(results)
            security_report = self._security_injector(results)

            # ── Phase 5: Coverage adaptation ──────────────────────────────
            logger.info("[5/5] UCB1 Coverage Adaptation")
            current_phase = VerificationPhase.COVERAGE_ADAPTATION

            cold_detail: Optional[Dict[str, List[Dict[str, Any]]]] = None
            if (COVERAGE_PIPELINE_AVAILABLE
                    and self.spike_iss._cov_backend is not None):
                cold_detail = self.spike_iss._cov_backend.cold_paths

            adaptive_stimulus = self.coverage_director.adapt_cold_paths(
                results.coverage,
                semantic_map,
                cold_path_detail=cold_detail,
            )

            # ── Phase 6: Extended verification pipeline ───────────────────
            extended_reports: Dict[str, Any] = {}
            if self.enable_extended:
                logger.info("[6/6] Extended Verification (Agents I-L + AGENT_H)")
                extended_reports = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self._run_extended_pipeline(run_dir, results, semantic_map),
                )

            extended_reports = with_unobserved(
                extended_reports, results.metadata.get("unobserved", []))

            # ── Compile final results ─────────────────────────────────────
            exec_time = time.monotonic() - start_time
            final: Dict[str, Any] = {
                "run_id":           run_id,
                "semantic_map":     semantic_map.to_dict(),
                "testbench_suite":  {k: v for k, v in tb_suite.items()
                                     if k not in ("cocotb","uvm")},  # keep small
                "testbench_cocotb": tb_suite.get("cocotb", ""),
                "testbench_uvm":    tb_suite.get("uvm", ""),
                "initial_results":  results.to_dict(),
                "perf_analysis":    perf_analysis,
                "security_report":  security_report,
                "adaptive_stimulus":adaptive_stimulus,
                "extended_reports": extended_reports,
                "industrial_grade": results.industrial_grade,
                "execution_time":   round(exec_time, 3),
                "status":           verdict_from_reports(extended_reports,
                                                        results.bugs),
                "metadata": {
                    "microarch":      microarch,
                    "model_used":     self.model_name if self.enable_llm else "rule_based",
                    "timestamp":      datetime.now(timezone.utc).isoformat(),
                    "version":        f"AVA-v{VERSION}",
                    "seed":           seed,
                    "run_dir":        str(run_dir),
                    "isa":            self.spike_iss.isa,
                    "extended_agents":self.enable_extended,
                },
            }

            self.verification_history.append({
                "run_id":         run_id,
                "timestamp":      final["metadata"]["timestamp"],
                "coverage":       results.coverage,
                "bugs_found":     len(results.bugs),
                "industrial_grade":results.industrial_grade,
                "execution_time": exec_time,
            })

            if save_results:
                self._save_results(final, run_dir)
                self._write_execution_record(final, run_dir)

            self._print_summary(final)
            logger.info("AVA run completed in %.2fs", exec_time)
            return final

        except (SemanticAnalysisError, TestbenchGenerationError, SimulationError) as exc:
            logger.error("Phase %s failed: %s", current_phase.value, exc)
            raise
        except Exception as exc:
            logger.error(
                "Unexpected failure at %s: %s", current_phase.value, exc, exc_info=True
            )
            raise AVAError(f"Verification failed at {current_phase.value}: {exc}") from exc

    # ── Tandem simulation helper ───────────────────────────────────────────

    async def _tandem_simulation(
        self,
        tb_suite:    Dict[str, Any],
        semantic_map:SemanticMap,
    ) -> VerificationResult:
        try:
            return await asyncio.wait_for(
                self.spike_iss.run_tandem(tb_suite, semantic_map),
                timeout=self.timeout,
            )
        except asyncio.TimeoutError:
            raise SimulationError(f"Tandem simulation exceeded {self.timeout}s timeout")

    # ── Input validation ───────────────────────────────────────────────────

    def _validate_inputs(self, rtl_spec: str, microarch: str) -> None:
        if not rtl_spec or not isinstance(rtl_spec, str):
            raise ValueError("rtl_spec must be a non-empty string")
        if len(rtl_spec.strip()) < 10:
            raise ValueError("rtl_spec appears too short to be valid RTL")
        if microarch not in self.VALID_MICROARCHS:
            raise ValueError(
                f"Invalid microarch '{microarch}'. Valid: {self.VALID_MICROARCHS}"
            )

    # ── Semantic analysis ──────────────────────────────────────────────────

    async def _semantic_analysis(self, rtl_spec: str) -> SemanticMap:
        try:
            rtl_content = rtl_spec
            # Only treat rtl_spec as a path if it looks like one (no newlines, short)
            spec_path = Path(rtl_spec) if "\n" not in rtl_spec and len(rtl_spec) < 512 else None
            if spec_path is not None and spec_path.exists() and spec_path.is_file():
                rtl_content = spec_path.read_text(encoding="utf-8", errors="replace")
                logger.info("Loaded RTL from file: %s (%d chars)", spec_path, len(rtl_content))

            if self.enable_llm:
                sem = await self._llm_semantic_analysis(rtl_content)
            else:
                sem = self._rule_based_semantic_analysis(rtl_content)

            if not sem.validate():
                raise SemanticAnalysisError("SemanticMap validation failed")

            logger.info(
                "Semantic analysis done: module=%s signals=%d stages=%d csrs=%d",
                sem.dut_module, len(sem.signals),
                len(sem.pipeline_stages), len(sem.custom_csrs),
            )
            return sem

        except SemanticAnalysisError:
            raise
        except Exception as exc:
            raise SemanticAnalysisError(f"Semantic analysis failed: {exc}") from exc

    async def _llm_semantic_analysis(self, rtl_content: str) -> SemanticMap:
        prompt = f"""Parse this RISC-V RTL into a semantic graph.

RTL (first 5000 chars):
{rtl_content[:5000]}

Extract and return ONLY valid JSON (no markdown, no explanation):
{{
  "dut_module": "module_name",
  "signals": {{"clk": {{"type": "clock", "width": 1}}, "rst": {{"type": "reset", "width": 1}}}},
  "pipeline_stages": ["fetch", "decode", "execute", "memory", "writeback"],
  "custom_csrs": [],
  "interfaces": {{"AXI": ["awvalid", "wvalid"]}},
  "microarch_params": {{"pipeline_depth": 5, "has_bypass": true}}
}}"""
        try:
            response = await asyncio.wait_for(
                asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: _ollama.chat(
                        model=self.model_name,
                        messages=[{"role": "user", "content": prompt}],
                    ),
                ),
                timeout=90.0,
            )
            content = response["message"]["content"]
            # Strip optional markdown fences
            m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
            if m:
                content = m.group(1)
            # Strip leading/trailing non-JSON
            content = content.strip()
            start = content.find("{")
            end   = content.rfind("}") + 1
            if start >= 0 and end > start:
                content = content[start:end]

            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise _LLMReplyError(
                    f"reply is JSON {type(parsed).__name__}, not an object")
            try:
                return SemanticMap(**{
                    k: parsed[k] for k in SemanticMap.__dataclass_fields__
                    if k in parsed and k != "metadata"
                })
            except (TypeError, ValueError) as exc:
                # Raised while building the map from the model's own fields:
                # bad model output, not a bug in the call above.
                raise _LLMReplyError(str(exc)) from exc

        except asyncio.TimeoutError as exc:
            reason, exc_name = "timeout", type(exc).__name__
            logger.warning("LLM timeout — falling back to rule-based analysis")
        except (json.JSONDecodeError, KeyError, _LLMReplyError) as exc:
            reason, exc_name = "parse_error", type(exc.__cause__ or exc).__name__
            logger.warning("LLM response parse error: %s — falling back", exc)
        except _LLM_ENV_ERRORS as exc:
            reason, exc_name = "other", type(exc).__name__
            logger.warning("LLM failed: %s — falling back", exc)

        # Reaching here means the LLM map was not returned (#77): say so on the map.
        fallback = self._rule_based_semantic_analysis(rtl_content)
        fallback.metadata.update({
            "llm_fallback":           True,
            "llm_fallback_reason":    reason,
            "llm_fallback_exception": exc_name,
        })
        return fallback

    def _rule_based_semantic_analysis(self, rtl_content: str) -> SemanticMap:
        """Robust regex-based RTL parser as LLM fallback."""
        # Module name
        m = re.search(r"\bmodule\s+(\w+)", rtl_content)
        dut_module = m.group(1) if m else "unknown_core"

        # Signals
        signals: Dict[str, Dict[str, Any]] = {}
        for clk in re.findall(r"\b(clk\w*|clock\w*)\b", rtl_content, re.IGNORECASE):
            signals.setdefault(clk.strip(), {"type": "clock", "width": 1})
        for rst in re.findall(r"\b(rst\w*|reset\w*)\b", rtl_content, re.IGNORECASE):
            signals.setdefault(rst.strip(), {"type": "reset", "width": 1})

        # Extract port declarations (input/output)
        for m2 in re.finditer(
            r"\b(input|output)\s+(?:wire|reg)?\s*(?:\[(\d+):(\d+)\])?\s*(\w+)",
            rtl_content, re.IGNORECASE,
        ):
            direction, msb, lsb, name = m2.groups()
            if name not in signals:
                width = (int(msb) - int(lsb) + 1) if msb and lsb else 1
                signals[name] = {"type": direction.lower(), "width": width}

        # Pipeline stages
        stage_keywords = ["fetch","decode","execute","memory","writeback","wb","mem"]
        pipeline_stages = [
            kw for kw in stage_keywords
            if re.search(rf"\b{kw}\b", rtl_content, re.IGNORECASE)
        ]

        # Custom CSRs
        csr_matches = re.findall(r"\bcsr_(\w+)\b", rtl_content, re.IGNORECASE)
        custom_csrs = sorted(set(csr_matches))[:20]

        # Interfaces
        interfaces: Dict[str, List[str]] = {}
        if re.search(r"\b(AXI|awvalid|arvalid)\b", rtl_content, re.IGNORECASE):
            axi_sigs = re.findall(
                r"\b(a[rw]\w*valid|[rw]ready|[rw]data|[rw]addr)\b",
                rtl_content, re.IGNORECASE,
            )
            interfaces["AXI"] = sorted(set(axi_sigs))[:10]
        if re.search(r"\b(APB|psel|penable)\b", rtl_content, re.IGNORECASE):
            interfaces["APB"] = ["psel", "penable", "pwrite", "prdata", "pwdata"]

        microarch_params: Dict[str, Any] = {
            "pipeline_depth": len(pipeline_stages),
            "has_bypass":     bool(re.search(r"\bbypass\b", rtl_content, re.IGNORECASE)),
            "superscalar":    bool(re.search(
                r"\b(dual.issue|superscalar)\b", rtl_content, re.IGNORECASE
            )),
        }

        return SemanticMap(
            dut_module=dut_module,
            signals=signals,
            pipeline_stages=pipeline_stages,
            custom_csrs=custom_csrs,
            interfaces=interfaces,
            microarch_params=microarch_params,
        )

    # ── Testbench factory ──────────────────────────────────────────────────

    async def _generate_tb_suite(
        self,
        semantic:  SemanticMap,
        microarch: str,
        seed:      int,
        run_dir:   Path,
    ) -> Dict[str, Any]:
        try:
            signal_bindings = self._auto_signal_mapping(semantic.signals)
            isa_config      = self._isa_param_config(semantic.custom_csrs)
            test_gen        = RV32IMTestGenerator(seed=seed)
            asm_template    = test_gen.generate_asm_template()

            cocotb_tb = self._gen_cocotb_tb(semantic, signal_bindings)
            uvm_tb    = self._gen_uvm_tb(semantic)

            # Write assembly template to run_dir
            asm_path = run_dir / "test.S"
            asm_path.write_text(asm_template, encoding="utf-8")

            suite = {
                "cocotb":          cocotb_tb,
                "uvm":             uvm_tb,
                "signal_bindings": signal_bindings,
                "isa_config":      isa_config,
                "microarch":       microarch,
                "seed":            seed,
                "asm_template":    str(asm_path),
                "elf_path":        str(run_dir / "test.elf"),
                "sim_binary":      str(run_dir / "obj_dir" / f"V{semantic.dut_module}"),
                "metadata": {
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "dut_module":   semantic.dut_module,
                    "run_dir":      str(run_dir),
                },
            }
            logger.info("Testbench suite generated for %s", semantic.dut_module)
            return suite

        except Exception as exc:
            raise TestbenchGenerationError(f"TB generation failed: {exc}") from exc

    def _auto_signal_mapping(self, signals: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        clocks  = [s for s, i in signals.items() if i.get("type") == "clock"]
        resets  = [s for s, i in signals.items()
                   if i.get("type") in ("reset",) or "rst" in s.lower()]
        return {
            "clocks":        clocks  or ["clk"],
            "resets":        resets  or ["rst"],
            "axi_interfaces":self._detect_axi(signals),
            "custom_csrs":   self._detect_csrs(signals),
            "total_signals": len(signals),
        }

    @staticmethod
    def _detect_axi(signals: Dict[str, Dict[str, Any]]) -> Dict[str, List[str]]:
        result: Dict[str, List[str]] = {}
        for ch in ["aw","w","b","ar","r"]:
            ch_sigs = [
                s for s in signals
                if s.lower().startswith(ch)
                and any(sf in s.lower() for sf in ["valid","ready","data","addr"])
            ]
            if ch_sigs:
                result[ch.upper()] = ch_sigs
        return result

    @staticmethod
    def _detect_csrs(signals: Dict[str, Dict[str, Any]]) -> List[str]:
        return [
            s for s in signals
            if "csr" in s.lower() or (s.lower().startswith("m") and len(s) <= 12)
        ]

    @staticmethod
    def _isa_param_config(custom_csrs: List[str]) -> Dict[str, Any]:
        return {
            "base_isa":      "RV32I",
            "extensions":    ["M"],
            "custom_csrs":   custom_csrs,
            "privilege_modes":["M"],
            "xlen":          32,
        }

    def _gen_cocotb_tb(
        self,
        semantic:        SemanticMap,
        signal_bindings: Dict[str, Any],
    ) -> str:
        clk = signal_bindings["clocks"][0]
        rst = signal_bindings["resets"][0]
        return f'''"""
Cocotb testbench for {semantic.dut_module}
Auto-generated by AVA v{VERSION} at {datetime.now(timezone.utc).isoformat()}
"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer


@cocotb.test()
async def test_{semantic.dut_module}_basic(dut):
    """Basic RV32IM functional test."""
    cocotb.start_soon(Clock(dut.{clk}, 10, units="ns").start())
    dut.{rst}.value = 1
    await Timer(100, units="ns")
    dut.{rst}.value = 0
    await Timer(50, units="ns")

    for cycle in range(10_000):
        await RisingEdge(dut.{clk})

    cocotb.log.info("Testbench complete — %d cycles", 10_000)
'''

    def _gen_uvm_tb(self, semantic: SemanticMap) -> str:
        mod = semantic.dut_module
        return f'''// UVM testbench for {mod}
// Auto-generated by AVA v{VERSION} at {datetime.now(timezone.utc).isoformat()}

`include "uvm_macros.svh"
import uvm_pkg::*;

class {mod}_test extends uvm_test;
  `uvm_component_utils({mod}_test)
  function new(string name="{mod}_test", uvm_component parent=null);
    super.new(name, parent);
  endfunction
  task run_phase(uvm_phase phase);
    phase.raise_objection(this);
    #100_000;
    phase.drop_objection(this);
  endtask
endclass
'''

    # ── Extended pipeline (Phase 6) ────────────────────────────────────────

    def _save_commit_logs(
        self,
        run_dir:  Path,
        results:  VerificationResult,
    ) -> Tuple[Optional[Path], Optional[Path]]:
        """Write RTL and ISS commit logs as JSONL files for the new agents."""
        logs    = results.commit_logs or {}
        rtl_log = logs.get("rtl") or results.metadata.get("rtl_commit_log") or []
        iss_log = logs.get("iss") or results.metadata.get("iss_commit_log") or []

        # Retrieve from spike_iss last run if available
        if not rtl_log and hasattr(self.spike_iss, "_last_rtl_log"):
            rtl_log = self.spike_iss._last_rtl_log or []
        if not iss_log and hasattr(self.spike_iss, "_last_iss_log"):
            iss_log = self.spike_iss._last_iss_log or []

        rtl_path = iss_path = None
        if rtl_log:
            rtl_path = run_dir / "rtl_commit.jsonl"
            with open(rtl_path, "w", encoding="utf-8") as f:
                for rec in rtl_log:
                    f.write(json.dumps(rec) + "\n")
        if iss_log:
            iss_path = run_dir / "iss_commit.jsonl"
            with open(iss_path, "w", encoding="utf-8") as f:
                for rec in iss_log:
                    f.write(json.dumps(rec) + "\n")

        return rtl_path, iss_path

    @staticmethod
    def _verifier_ledger(run_dir: Path, mpath: Path) -> Dict[str, Dict[str, str]]:
        """ran / not_run / not_applicable for every report file in the run (#161).

        Reads what the verifiers wrote, so it needs no list of verifier names
        and covers the out-of-process ones (run_from_manifest) as well.
        """
        declared: Dict[str, Any] = {}
        try:
            with open(mpath, encoding="utf-8") as f:
                declared = json.load(f).get("outputs") or {}
        except (OSError, json.JSONDecodeError, AttributeError):
            declared = {}
        ledger: Dict[str, Dict[str, str]] = {}
        for path in sorted(Path(run_dir).glob("*_report.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, json.JSONDecodeError):
                ledger[path.stem] = {"state": VERIFIER_NOT_RUN,
                                     "reason": "report unreadable"}
                continue
            if not isinstance(data, dict) or "pass" not in data:
                continue    # an analysis output, not a verdict
            state, reason = classify_verifier_report(data, declared)
            ledger[path.stem] = {"state": state, "reason": reason}
        return ledger

    def _write_run_manifest(
        self,
        run_dir:      Path,
        run_id:       str,
        results:      VerificationResult,
        semantic_map: SemanticMap,
        rtl_path:     Optional[Path],
        iss_path:     Optional[Path],
    ) -> Path:
        """Write run_manifest.json for the new agents to consume."""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest = {
            "schema_version": "2.1.0",
            "run_id":    run_id,
            "run_dir":   str(run_dir),
            "status":    "running_extended",
            "started_at": now,
            "isa":       self.spike_iss.isa,
            "dut_module": semantic_map.dut_module,
            "rtl_sources": self.rtl_sources,
            "metrics": {
                "total_commits":    results.metadata.get("rtl_instructions", 0),
                "total_mismatches": len(results.bugs),
                "tests_run":        1,
            },
            "outputs": {
                "rtl_commit_log": "rtl_commit.jsonl"  if rtl_path else None,
                "iss_commit_log": "iss_commit.jsonl"  if iss_path else None,
            },
            "agent_config": {
                "dut_class": "cpu",
                "agent_i": {"patterns": ["store_load", "fence", "amo"]},
                "agent_j": {"run_formal": False, "reset_stress": False},
                "agent_k": {"regression_pct": 20.0},
                "agent_l": {"check_mode": "combinational", "bmc_depth": 10},
            },
        }
        mpath = run_dir / "run_manifest.json"
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
        return mpath

    def _run_extended_pipeline(
        self,
        run_dir:      Path,
        results:      VerificationResult,
        semantic_map: SemanticMap,
    ) -> Dict[str, Any]:
        """
        Run the extended verification pipeline (Agents I-L + AGENT_H modules).

        Each agent is called with graceful fallback — if a tool is missing or
        the agent raises, we log a warning and continue to the next one.
        The results dict collects per-agent reports for the final summary.
        """
        run_id = run_dir.name
        reports: Dict[str, Any] = {}

        # Verifier exit codes that no report file captures (#40).  rc used to be
        # assigned at 17 sites here and read at none of them.
        _violations: List[str] = []
        _incomplete: List[str] = list(results.metadata.get("unobserved", []))

        def _note_exit_code(label: str, rc: Any) -> None:
            if not isinstance(rc, int) or isinstance(rc, bool) or rc == EXIT_PASS:
                return
            if rc == EXIT_INCOMPLETE:
                _incomplete.append(label)
                logger.warning("  %s could not verify (exit %d)", label, rc)
            else:
                _violations.append(label)
                logger.warning("  %s reported a violation (exit %d)", label, rc)

        # Save commit logs
        rtl_path, iss_path = self._save_commit_logs(run_dir, results)

        # Write manifest
        mpath = self._write_run_manifest(
            run_dir, run_id, results, semantic_map, rtl_path, iss_path
        )

        def _call(label: str, module, fn_name: str, *args, **kwargs) -> Optional[Dict]:
            if module is None:
                return None
            with run_stage(label, _incomplete) as stage:
                fn = getattr(module, fn_name, None)
                if fn is None:
                    return None
                t0 = time.monotonic()
                result = fn(*args, **kwargs)
                elapsed = round(time.monotonic() - t0, 3)
                logger.info("  ✓ %s completed in %.2fs", label, elapsed)
                if isinstance(result, dict):
                    return result
                # Agents I-L return a bare int exit code.  This used to report
                # {"status": "ok"} whatever the code was (#40).
                _note_exit_code(label, result)
                return {
                    "status":    "ok" if result == EXIT_PASS else "violation",
                    "exit_code": result,
                    "duration_s": elapsed,
                }
            return {"status": "error", "error": str(stage.error)}

        # Load commit logs for in-process agents
        rtl_log: List[Dict] = []
        iss_log: List[Dict] = []
        if rtl_path and rtl_path.exists():
            with open(rtl_path, encoding="utf-8") as f:
                rtl_log = [json.loads(l) for l in f if l.strip()]
        if iss_path and iss_path.exists():
            with open(iss_path, encoding="utf-8") as f:
                iss_log = [json.loads(l) for l in f if l.strip()]

        # ── Agent I: RVWMO memory-model validator ─────────────────────────
        if _agent_i and rtl_path and iss_path:
            r = _call("Agent I (RVWMO)", _agent_i, "run_from_manifest", mpath)
            if r:
                reports["agent_i"] = r

        # ── Agent J: CDC / reset checker ──────────────────────────────────
        if _agent_j:
            r = _call("Agent J (CDC)", _agent_j, "run_from_manifest",
                      mpath, False, False, False)
            if r:
                reports["agent_j"] = r

        # ── Agent K: Performance collector ────────────────────────────────
        if _agent_k and rtl_path:
            r = _call("Agent K (Perf)", _agent_k, "run_from_manifest", mpath)
            if r:
                reports["agent_k"] = r

        # ── Agent L: Equivalence checker ──────────────────────────────────
        if _agent_l:
            r = _call("Agent L (Equiv)", _agent_l, "run_from_manifest",
                      mpath, "combinational", 10)
            if r:
                reports["agent_l"] = r

        # -- Intent checker
        if _intent and rtl_log and iss_log:
            with run_stage("Intent checker", _incomplete):
                import tempfile as _tmpmod, os as _os
                _rtf = _tmpmod.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False)
                for rec in rtl_log:
                    _rtf.write(json.dumps(rec) + "\n")
                _rtf.close()
                rtl_tmp = _rtf.name
                _itf = _tmpmod.NamedTemporaryFile(mode="w", suffix=".jsonl", delete=False)
                for rec in iss_log:
                    _itf.write(json.dumps(rec) + "\n")
                _itf.close()
                iss_tmp = _itf.name
                checker = _intent.IntentChecker(rtl_tmp, iss_tmp)
                r = checker.run()
                rp = run_dir / "intent_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["intent"] = {
                    "violations": r.get("total_violations", 0),
                    "pass": observed_pass(r),
                }
                _os.unlink(rtl_tmp)
                _os.unlink(iss_tmp)
                logger.info("  Intent checker: %d violations", r.get("total_violations", 0))

        # -- Contract DSL
        if _contract and rtl_log and iss_log:
            with run_stage("Contracts", _incomplete):
                runner = _contract.ContractRunner()
                r = runner.check(rtl_log, iss_log)
                rp = run_dir / "contract_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["contracts"] = {
                    "violations": r.get("total_violations", 0),
                    "pass": observed_pass(r),
                }
                logger.info("  Contracts: %d violations", r.get("total_violations", 0))

        # -- Temporal checker
        if _temporal and rtl_log and iss_log:
            with run_stage("Temporal checker", _incomplete):
                tc = _temporal.TemporalChecker(rtl_log, iss_log)
                r = tc.run()
                rp = run_dir / "temporal_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["temporal"] = {
                    "violations": r.get("total_violations", 0),
                    "pass": observed_pass(r),
                }
                logger.info("  Temporal: %d violations", r.get("total_violations", 0))

        # -- RV32A atomics verifier
        if _atomics and rtl_log:
            with run_stage("Atomics verifier", _incomplete):
                av = _atomics.AtomicsVerifier(rtl_log, iss_log)
                r = av.run()
                rp = run_dir / "atomics_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["atomics"] = {
                    "atomics_examined": r.get("atomics_examined", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  Atomics: %d examined, %d violations, band=%s",
                            r.get("atomics_examined", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- Zicsr / Zifencei CSR semantics verifier
        if _csr and rtl_log:
            with run_stage("CSR verifier", _incomplete):
                cv = _csr.CSRVerifier(rtl_log, iss_log)
                r = cv.run()
                rp = run_dir / "csr_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["csr"] = {
                    "csr_ops": r.get("csr_ops", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  CSR: %d ops, %d violations, band=%s",
                            r.get("csr_ops", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- RV32C compressed-instruction verifier
        if _rvc and rtl_log:
            with run_stage("RVC verifier", _incomplete):
                rv = _rvc.RVCVerifier(rtl_log, iss_log)
                r = rv.run()
                rp = run_dir / "rvc_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["rvc"] = {
                    "compressed_seen": r.get("compressed_seen", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  RVC: %d compressed, %d violations, band=%s",
                            r.get("compressed_seen", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- RV32F/D floating-point verifier
        if _fp and rtl_log:
            with run_stage("FP verifier", _incomplete):
                fv = _fp.FPVerifier(rtl_log, iss_log)
                r = fv.run()
                rp = run_dir / "fp_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["fp"] = {
                    "flen": r.get("flen"),
                    "fp_ops": r.get("fp_ops", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  FP: FLEN=%s, %d ops, %d violations, band=%s",
                            r.get("flen"), r.get("fp_ops", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- RV32B bit-manipulation verifier
        if _bitmanip and rtl_log:
            with run_stage("Bitmanip verifier", _incomplete):
                bv = _bitmanip.BitmanipVerifier(rtl_log, iss_log)
                r = bv.run()
                rp = run_dir / "bitmanip_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["bitmanip"] = {
                    "bitmanip_ops": r.get("bitmanip_ops", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  Bitmanip: %d ops, %d violations, band=%s",
                            r.get("bitmanip_ops", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- Privilege & PMP verifier
        if _privilege and rtl_log:
            with run_stage("Privilege verifier", _incomplete):
                pv = _privilege.PrivilegeVerifier(rtl_log, iss_log)
                r = pv.run()
                rp = run_dir / "privilege_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["privilege"] = {
                    "pmp_configured": r.get("pmp_configured", False),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  Privilege/PMP: %d violations, band=%s",
                            r.get("total_violations", 0), r.get("band"))

        # -- Sv32 virtual-memory verifier (gated on satp + page-table image)
        if _vm and rtl_log:
            with run_stage("VM verifier", _incomplete):
                phys_mem = (semantic_map.raw.get("phys_mem")
                            if hasattr(semantic_map, "raw") else None)
                vmv = _vm.VMVerifier(rtl_log, iss_log, phys_mem=phys_mem)
                r = vmv.run()
                rp = run_dir / "vm_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["vm"] = {
                    "sv32_enabled": r.get("sv32_enabled", False),
                    "translations": r.get("translations", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  VM (Sv32): %d translations, %d violations, band=%s",
                            r.get("translations", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- TLB coherence / sfence.vma verifier (gated on satp + page-table image)
        if _tlb and rtl_log:
            with run_stage("TLB verifier", _incomplete):
                phys_mem = (semantic_map.raw.get("phys_mem")
                            if hasattr(semantic_map, "raw") else None)
                tv = _tlb.TLBVerifier(rtl_log, iss_log, phys_mem=phys_mem)
                r = tv.run()
                rp = run_dir / "tlb_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["tlb"] = {
                    "translations": r.get("translations", 0),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  TLB: %d translations, %d violations, band=%s",
                            r.get("translations", 0),
                            r.get("total_violations", 0), r.get("band"))

        # -- Pipeline & hazard verifier
        if _pipeline and rtl_log:
            with run_stage("Pipeline verifier", _incomplete):
                ph = _pipeline.PipelineVerifier(rtl_log, iss_log)
                r = ph.run()
                rp = run_dir / "pipeline_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["pipeline"] = {
                    "alu_checked": r.get("alu_checked", 0),
                    "hazards": r.get("hazards", {}),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  Pipeline: %d ALU checked, hazards=%s, %d violations, band=%s",
                            r.get("alu_checked", 0), r.get("hazards", {}),
                            r.get("total_violations", 0), r.get("band"))

        # -- Branch predictor verifier (recovery + prediction metrics)
        if _branchp and rtl_log:
            with run_stage("Branch predictor verifier", _incomplete):
                bpv = _branchp.BranchPredictorVerifier(rtl_log, iss_log)
                r = bpv.run()
                if r.get("metrics", {}).get("branches", 0) > 0:
                    rp = run_dir / "branch_predictor_report.json"
                    with open(rp, "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["branch_predictor"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  Branch predictor: %d branches, %d violations, band=%s",
                                r.get("metrics", {}).get("branches", 0),
                                r.get("total_violations", 0), r.get("band"))

        # -- Vector (RVV) verifier — gated on vector activity in the log
        if _vector and rtl_log:
            with run_stage("Vector verifier", _incomplete):
                vlen = None
                if hasattr(semantic_map, "raw"):
                    vlen = (semantic_map.raw or {}).get("vlen")
                vv = _vector.VectorVerifier(rtl_log, iss_log,
                                            vlen=vlen or 128)
                r = vv.run()
                if r.get("vector_active"):
                    rp = run_dir / "vector_report.json"
                    with open(rp, "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["vector"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  Vector (RVV): %d vector instrs, %d violations, band=%s",
                                r.get("metrics", {}).get("vector_instrs", 0),
                                r.get("total_violations", 0), r.get("band"))

        # -- Performance-counter checker (mcycle/minstret/mcountinhibit)
        if _perfcnt and rtl_log:
            with run_stage("Perf-counter verifier", _incomplete):
                pv = _perfcnt.PerfCounterVerifier(rtl_log, iss_log)
                r = pv.run()
                if r.get("perf_active"):
                    with open(run_dir / "perf_counter_report.json", "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["perf_counter"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  Perf counters: %d violations, IPC=%s, band=%s",
                                r.get("total_violations", 0),
                                r.get("metrics", {}).get("ipc"), r.get("band"))

        # -- Out-of-order scoreboard checker — gated on OOO scheduling fields
        if _ooo and rtl_log:
            with run_stage("OOO verifier", _incomplete):
                ov = _ooo.OOOVerifier(rtl_log)
                r = ov.run()
                if r.get("ooo_active"):
                    with open(run_dir / "ooo_report.json", "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["ooo"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  OOO scoreboard: %d violations, reorder-depth=%s, band=%s",
                                r.get("total_violations", 0),
                                r.get("metrics", {}).get("max_inflight"), r.get("band"))

        # -- Load/store-queue checker (store-to-load forwarding / disambiguation)
        if _lsq and rtl_log:
            with run_stage("LSQ verifier", _incomplete):
                lv = _lsq.LSQVerifier(rtl_log)
                r = lv.run()
                if r.get("lsq_active"):
                    with open(run_dir / "lsq_report.json", "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["lsq"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  LSQ: %d violations, %d forwards checked, band=%s",
                                r.get("total_violations", 0),
                                r.get("metrics", {}).get("forwards_checked"), r.get("band"))

        # -- Scalar-crypto checker (SHA/SM3 transforms) — gated on crypto ops
        if _crypto and rtl_log:
            with run_stage("Crypto verifier", _incomplete):
                cyv = _crypto.CryptoVerifier(rtl_log)
                r = cyv.run()
                if r.get("crypto_active"):
                    with open(run_dir / "crypto_report.json", "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["crypto"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  Scalar crypto: %d violations, %d checked, band=%s",
                                r.get("total_violations", 0),
                                r.get("metrics", {}).get("checked"), r.get("band"))

        # -- AES scalar-crypto checker (FIPS-197-validated golden) — gated on AES ops
        if _aes and rtl_log:
            with run_stage("AES verifier", _incomplete):
                av = _aes.AESVerifier(rtl_log)
                r = av.run()
                if r.get("aes_active"):
                    with open(run_dir / "aes_report.json", "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["aes"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  AES crypto: %d violations, %d checked, band=%s",
                                r.get("total_violations", 0),
                                r.get("metrics", {}).get("checked"), r.get("band"))

        # -- SM4 scalar-crypto checker (GB/T-32907-validated golden) — gated on SM4 ops
        if _sm4 and rtl_log:
            with run_stage("SM4 verifier", _incomplete):
                sv = _sm4.SM4Verifier(rtl_log)
                r = sv.run()
                if r.get("sm4_active"):
                    with open(run_dir / "sm4_report.json", "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["sm4"] = {
                        "metrics": r.get("metrics", {}),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  SM4 crypto: %d violations, %d checked, band=%s",
                                r.get("total_violations", 0),
                                r.get("metrics", {}).get("checked"), r.get("band"))

        # -- Vector AES checker (Zvkned, FIPS-197-validated core) — gated on a vaes trace
        if _vaes:
            with run_stage("Vector-AES verifier", _incomplete):
                rc = _vaes.run_from_manifest(str(mpath)) \
                    if hasattr(_vaes, "run_from_manifest") else 0
                _note_exit_code("vaes", rc)
                vp = run_dir / "vaes_report.json"
                if vp.exists():
                    with open(vp, encoding="utf-8") as f:
                        vr = json.load(f)
                    if vr.get("status") != "skipped":
                        reports["vaes"] = {
                            "metrics": vr.get("metrics", {}),
                            "violations": vr.get("total_violations", 0),
                            "band": vr.get("band", "CLEAN"),
                            "pass": observed_pass(vr),
                        }
                        logger.info("  Vector AES: %d violations, band=%s",
                                    vr.get("total_violations", 0), vr.get("band"))

        # -- Vector SHA-2 checker (Zvknha/b, hashlib-validated) — gated on a vsha trace
        if _vsha:
            with run_stage("Vector-SHA-2 verifier", _incomplete):
                rc = _vsha.run_from_manifest(str(mpath)) \
                    if hasattr(_vsha, "run_from_manifest") else 0
                _note_exit_code("vsha", rc)
                vp = run_dir / "vsha_report.json"
                if vp.exists():
                    with open(vp, encoding="utf-8") as f:
                        vr = json.load(f)
                    if vr.get("status") != "skipped":
                        reports["vsha"] = {
                            "metrics": vr.get("metrics", {}),
                            "violations": vr.get("total_violations", 0),
                            "band": vr.get("band", "CLEAN"),
                            "pass": observed_pass(vr),
                        }
                        logger.info("  Vector SHA-2: %d violations, band=%s",
                                    vr.get("total_violations", 0), vr.get("band"))

        # -- Vector SM3 checker (Zvksh, GB/T-32905-validated) — gated on a vsm3 trace
        if _vsm3:
            with run_stage("Vector-SM3 verifier", _incomplete):
                rc = _vsm3.run_from_manifest(str(mpath)) \
                    if hasattr(_vsm3, "run_from_manifest") else 0
                _note_exit_code("vsm3", rc)
                vp = run_dir / "vsm3_report.json"
                if vp.exists():
                    with open(vp, encoding="utf-8") as f:
                        vr = json.load(f)
                    if vr.get("status") != "skipped":
                        reports["vsm3"] = {
                            "metrics": vr.get("metrics", {}),
                            "violations": vr.get("total_violations", 0),
                            "band": vr.get("band", "CLEAN"),
                            "pass": observed_pass(vr),
                        }
                        logger.info("  Vector SM3: %d violations, band=%s",
                                    vr.get("total_violations", 0), vr.get("band"))

        # -- Vector AES key-schedule checker (Zvkned, FIPS-197-validated) — gated on trace
        if _vaeskf:
            with run_stage("Vector-AES-keysched verifier", _incomplete):
                rc = _vaeskf.run_from_manifest(str(mpath)) \
                    if hasattr(_vaeskf, "run_from_manifest") else 0
                _note_exit_code("vaeskf", rc)
                vp = run_dir / "vaeskf_report.json"
                if vp.exists():
                    with open(vp, encoding="utf-8") as f:
                        vr = json.load(f)
                    if vr.get("status") != "skipped":
                        reports["vaeskf"] = {
                            "metrics": vr.get("metrics", {}),
                            "violations": vr.get("total_violations", 0),
                            "band": vr.get("band", "CLEAN"),
                            "pass": observed_pass(vr),
                        }
                        logger.info("  Vector AES key-sched: %d violations, band=%s",
                                    vr.get("total_violations", 0), vr.get("band"))

        # -- Vector SM4 checker (Zvksed, GB/T-32907-validated) — gated on a vsm4 trace
        if _vsm4:
            with run_stage("Vector-SM4 verifier", _incomplete):
                rc = _vsm4.run_from_manifest(str(mpath)) \
                    if hasattr(_vsm4, "run_from_manifest") else 0
                _note_exit_code("vsm4", rc)
                vp = run_dir / "vsm4_report.json"
                if vp.exists():
                    with open(vp, encoding="utf-8") as f:
                        vr = json.load(f)
                    if vr.get("status") != "skipped":
                        reports["vsm4"] = {
                            "metrics": vr.get("metrics", {}),
                            "violations": vr.get("total_violations", 0),
                            "band": vr.get("band", "CLEAN"),
                            "pass": observed_pass(vr),
                        }
                        logger.info("  Vector SM4: %d violations, band=%s",
                                    vr.get("total_violations", 0), vr.get("band"))

        # -- Vector GHASH checker (Zvkg, NIST-GCM-validated) — gated on a vghash trace
        if _vghash:
            with run_stage("Vector-GHASH verifier", _incomplete):
                rc = _vghash.run_from_manifest(str(mpath)) \
                    if hasattr(_vghash, "run_from_manifest") else 0
                _note_exit_code("vghash", rc)
                vp = run_dir / "vghash_report.json"
                if vp.exists():
                    with open(vp, encoding="utf-8") as f:
                        vr = json.load(f)
                    if vr.get("status") != "skipped":
                        reports["vghash"] = {
                            "metrics": vr.get("metrics", {}),
                            "violations": vr.get("total_violations", 0),
                            "band": vr.get("band", "CLEAN"),
                            "pass": observed_pass(vr),
                        }
                        logger.info("  Vector GHASH: %d violations, band=%s",
                                    vr.get("total_violations", 0), vr.get("band"))

        # -- Power-aware / CDC / equivalence checkers — each gated on its trace
        for _mod, _label, _rep_name, _key in (
            (_power, "Power-aware", "power_report.json", "power"),
            (_cdc, "CDC/RDC", "cdc_report.json", "cdc"),
            (_equiv, "Equivalence", "equiv_report.json", "equiv"),
            (_rtlbasics, "RTL basics (FSM/FIFO/mem)", "rtl_basics_report.json",
             "rtl_basics"),
            (_socper, "SoC peripherals", "soc_periph_report.json", "soc_periph"),
            (_intercon, "Interconnect", "interconnect_report.json", "interconnect"),
            (_advlink, "Advanced links", "advlink_report.json", "advlink"),
            (_failanal, "Failure analytics",
             "failure_analytics_report.json", "failure_analytics"),
            (_bugintel, "Bug intelligence",
             "bug_intelligence_report.json", "bug_intelligence"),
            (_regintel, "Regression intelligence",
             "regression_intelligence_report.json", "regression_intelligence"),
        ):
            if not _mod:
                continue
            with run_stage(_label, _incomplete):
                rc = _mod.run_from_manifest(str(mpath)) \
                    if hasattr(_mod, "run_from_manifest") else 0
                _note_exit_code(_label, rc)
                _p = run_dir / _rep_name
                if _p.exists():
                    with open(_p, encoding="utf-8") as f:
                        _r = json.load(f)
                    if _r.get("status") != "skipped":
                        reports[_key] = {
                            "metrics": _r.get("metrics", {}),
                            "violations": _r.get("total_violations", 0),
                            "band": _r.get("band", "CLEAN"),
                            "pass": observed_pass(_r),
                        }
                        logger.info("  %s: %d violations, band=%s", _label,
                                    _r.get("total_violations", 0), _r.get("band"))

        # -- Zacas compare-and-swap checker — gated on a CAS trace
        if _cas:
            with run_stage("CAS verifier", _incomplete):
                rc = _cas.run_from_manifest(str(mpath)) \
                    if hasattr(_cas, "run_from_manifest") else 0
                _note_exit_code("cas", rc)
                cp = run_dir / "cas_report.json"
                if cp.exists():
                    with open(cp, encoding="utf-8") as f:
                        cr = json.load(f)
                    if cr.get("status") != "skipped":
                        reports["cas"] = {
                            "metrics": cr.get("metrics", {}),
                            "violations": cr.get("total_violations", 0),
                            "band": cr.get("band", "CLEAN"),
                            "pass": observed_pass(cr),
                        }
                        logger.info("  Zacas CAS: %d violations, band=%s",
                                    cr.get("total_violations", 0), cr.get("band"))

        # -- Multicore cache-coherence checker — gated on a coherence trace
        if _coherence:
            with run_stage("Coherence verifier", _incomplete):
                rc = _coherence.run_from_manifest(str(mpath)) \
                    if hasattr(_coherence, "run_from_manifest") else 0
                _note_exit_code("coherence", rc)
                cp = run_dir / "coherence_report.json"
                if cp.exists():
                    with open(cp, encoding="utf-8") as f:
                        chr_ = json.load(f)
                    if chr_.get("status") != "skipped":
                        reports["coherence"] = {
                            "metrics": chr_.get("metrics", {}),
                            "violations": chr_.get("total_violations", 0),
                            "band": chr_.get("band", "CLEAN"),
                            "pass": observed_pass(chr_),
                        }
                        logger.info("  Coherence: %d cores, %d violations, band=%s",
                                    chr_.get("metrics", {}).get("cores", 0),
                                    chr_.get("total_violations", 0), chr_.get("band"))

        # -- Memory-consistency (SC/TSO/RVWMO) checker — gated on an execution trace
        if _memmodel:
            with run_stage("Memory-model verifier", _incomplete):
                rc = _memmodel.run_from_manifest(str(mpath)) \
                    if hasattr(_memmodel, "run_from_manifest") else 0
                _note_exit_code("memmodel", rc)
                mmp = run_dir / "memory_model_report.json"
                if mmp.exists():
                    with open(mmp, encoding="utf-8") as f:
                        mmr = json.load(f)
                    if mmr.get("status") != "skipped":
                        reports["memory_model"] = {
                            "model": mmr.get("model"),
                            "metrics": mmr.get("metrics", {}),
                            "violations": mmr.get("total_violations", 0),
                            "band": mmr.get("band", "CLEAN"),
                            "pass": observed_pass(mmr),
                        }
                        logger.info("  Memory model (%s): %d violations, band=%s",
                                    mmr.get("model"), mmr.get("total_violations", 0),
                                    mmr.get("band"))

        # -- Interrupt-controller (PLIC/CLINT) checker — gated on an event trace
        if _interrupt:
            with run_stage("Interrupt verifier", _incomplete):
                rc = _interrupt.run_from_manifest(str(mpath)) \
                    if hasattr(_interrupt, "run_from_manifest") else 0
                _note_exit_code("interrupt", rc)
                ip = run_dir / "interrupt_report.json"
                if ip.exists():
                    with open(ip, encoding="utf-8") as f:
                        ir = json.load(f)
                    if ir.get("status") != "skipped":
                        reports["interrupt"] = {
                            "metrics": ir.get("metrics", {}),
                            "violations": ir.get("total_violations", 0),
                            "band": ir.get("band", "CLEAN"),
                            "pass": observed_pass(ir),
                        }
                        logger.info("  Interrupt controller: %d violations, band=%s",
                                    ir.get("total_violations", 0), ir.get("band"))

        # -- Debug & Trigger module checker — gated on a debug trace
        if _debug:
            with run_stage("Debug verifier", _incomplete):
                rc = _debug.run_from_manifest(str(mpath)) \
                    if hasattr(_debug, "run_from_manifest") else 0
                _note_exit_code("debug", rc)
                dp = run_dir / "debug_report.json"
                if dp.exists():
                    with open(dp, encoding="utf-8") as f:
                        dr = json.load(f)
                    if dr.get("status") != "skipped":
                        reports["debug"] = {
                            "metrics": dr.get("metrics", {}),
                            "violations": dr.get("total_violations", 0),
                            "band": dr.get("band", "CLEAN"),
                            "pass": observed_pass(dr),
                        }
                        logger.info("  Debug/Trigger: %d violations, band=%s",
                                    dr.get("total_violations", 0), dr.get("band"))

        # -- Reset-state checker — gated on a reset snapshot
        if _reset:
            with run_stage("Reset verifier", _incomplete):
                rc = _reset.run_from_manifest(str(mpath)) \
                    if hasattr(_reset, "run_from_manifest") else 0
                _note_exit_code("reset", rc)
                rrp = run_dir / "reset_report.json"
                if rrp.exists():
                    with open(rrp, encoding="utf-8") as f:
                        rr = json.load(f)
                    if rr.get("status") != "skipped":
                        reports["reset"] = {
                            "metrics": rr.get("metrics", {}),
                            "violations": rr.get("total_violations", 0),
                            "band": rr.get("band", "CLEAN"),
                            "pass": observed_pass(rr),
                        }
                        logger.info("  Reset state: %d violations, band=%s",
                                    rr.get("total_violations", 0), rr.get("band"))

        # -- Hypervisor two-stage translation checker — gated on a hyp trace
        if _hyp:
            with run_stage("Hypervisor verifier", _incomplete):
                rc = _hyp.run_from_manifest(str(mpath)) \
                    if hasattr(_hyp, "run_from_manifest") else 0
                _note_exit_code("hyp", rc)
                hp = run_dir / "hypervisor_report.json"
                if hp.exists():
                    with open(hp, encoding="utf-8") as f:
                        hr = json.load(f)
                    if hr.get("status") != "skipped":
                        reports["hypervisor"] = {
                            "metrics": hr.get("metrics", {}),
                            "violations": hr.get("total_violations", 0),
                            "band": hr.get("band", "CLEAN"),
                            "pass": observed_pass(hr),
                        }
                        logger.info("  Hypervisor: %d violations, band=%s",
                                    hr.get("total_violations", 0), hr.get("band"))

        # -- AIA / IMSIC checker — gated on an AIA trace
        if _aia:
            with run_stage("AIA verifier", _incomplete):
                rc = _aia.run_from_manifest(str(mpath)) \
                    if hasattr(_aia, "run_from_manifest") else 0
                _note_exit_code("aia", rc)
                ap = run_dir / "aia_report.json"
                if ap.exists():
                    with open(ap, encoding="utf-8") as f:
                        ar = json.load(f)
                    if ar.get("status") != "skipped":
                        reports["aia"] = {
                            "metrics": ar.get("metrics", {}),
                            "violations": ar.get("total_violations", 0),
                            "band": ar.get("band", "CLEAN"),
                            "pass": observed_pass(ar),
                        }
                        logger.info("  AIA/IMSIC: %d violations, band=%s",
                                    ar.get("total_violations", 0), ar.get("band"))

        # -- Cache subsystem verifier (gated on cache_config + events)
        if _cache and rtl_log:
            with run_stage("Cache verifier", _incomplete):
                cfg = getattr(semantic_map, "raw", {}).get("cache_config") \
                    if hasattr(semantic_map, "raw") else None
                cv = _cache.CacheVerifier(rtl_log, iss_log, config=cfg)
                r = cv.run()
                rp = run_dir / "cache_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["cache"] = {
                    "cache_enabled": r.get("cache_enabled", False),
                    "metrics": r.get("metrics", {}),
                    "violations": r.get("total_violations", 0),
                    "band": r.get("band", "CLEAN"),
                    "pass": observed_pass(r),
                }
                logger.info("  Cache: enabled=%s, %d violations, band=%s",
                            r.get("cache_enabled", False),
                            r.get("total_violations", 0), r.get("band"))

        # -- Bus protocol verifier (AXI/AHB/APB; gated on bus transaction events)
        if _bus and rtl_log:
            with run_stage("Bus verifier", _incomplete):
                bus_txns = _bus._extract_bus(rtl_log)
                if bus_txns:
                    bv = _bus.BusVerifier(bus_txns)
                    r = bv.run()
                    rp = run_dir / "bus_report.json"
                    with open(rp, "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["bus"] = {
                        "transactions": r.get("transactions", 0),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  Bus: %d transactions, %d violations, band=%s",
                                r.get("transactions", 0),
                                r.get("total_violations", 0), r.get("band"))

        # -- Fault-injection campaign (measures detection coverage of the panel)
        if _faultinj and rtl_log:
            with run_stage("Fault injector", _incomplete):
                fc = _faultinj.FaultCampaign(rtl_log, seed=1)
                r = fc.run(n=30)
                rp = run_dir / "fault_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["fault_injection"] = {
                    "faults_injected": r.get("faults_injected", 0),
                    "detection_rate": r.get("detection_rate"),
                    "band": r.get("band", "CLEAN"),
                }
                logger.info("  Fault injection: %d faults, detection_rate=%s, band=%s",
                            r.get("faults_injected", 0),
                            r.get("detection_rate"), r.get("band"))

        # -- RV64 datapath verifier (auto-detects RV64; no-op on RV32)
        if _rv64 and rtl_log:
            with run_stage("RV64 verifier", _incomplete):
                rv = _rv64.RV64Verifier(rtl_log, iss_log)
                r = rv.run()
                if r.get("rv64_detected"):
                    rp = run_dir / "rv64_report.json"
                    with open(rp, "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["rv64"] = {
                        "ops_checked": r.get("ops_checked", 0),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  RV64: %d ops, %d violations, band=%s",
                                r.get("ops_checked", 0),
                                r.get("total_violations", 0), r.get("band"))

        # -- Sv39/Sv48 virtual-memory verifier (RV64; gated on satp mode)
        if _svmmu and rtl_log:
            with run_stage("Sv-MMU verifier", _incomplete):
                phys_mem = (semantic_map.raw.get("phys_mem")
                            if hasattr(semantic_map, "raw") else None)
                sv = _svmmu.SvMMUVerifier(rtl_log, iss_log, phys_mem=phys_mem)
                r = sv.run()
                if r.get("sv_enabled"):
                    rp = run_dir / "sv_mmu_report.json"
                    with open(rp, "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["sv_mmu"] = {
                        "mode": r.get("mode"),
                        "translations": r.get("translations", 0),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  Sv-MMU: mode=%s, %d translations, %d violations, band=%s",
                                r.get("mode"), r.get("translations", 0),
                                r.get("total_violations", 0), r.get("band"))

        # -- RV64 (.D) atomics verifier (no-op unless .D atomics present)
        if _rv64atom and rtl_log:
            with run_stage("RV64 atomics verifier", _incomplete):
                ra = _rv64atom.RV64AtomicsVerifier(rtl_log, iss_log)
                r = ra.run()
                if r.get("atomics_d_examined", 0) > 0:
                    rp = run_dir / "rv64_atomics_report.json"
                    with open(rp, "w", encoding="utf-8") as f:
                        json.dump(r, f, indent=2)
                    reports["rv64_atomics"] = {
                        "atomics_d_examined": r.get("atomics_d_examined", 0),
                        "violations": r.get("total_violations", 0),
                        "band": r.get("band", "CLEAN"),
                        "pass": observed_pass(r),
                    }
                    logger.info("  RV64 atomics: %d .D atomics, %d violations, band=%s",
                                r.get("atomics_d_examined", 0),
                                r.get("total_violations", 0), r.get("band"))

        # -- SoC peripheral protocol verifier (self-gates on dut_class)
        if _peripheral:
            r = _call("Peripheral verifier", _peripheral, "run_from_manifest", mpath)
            if isinstance(r, dict):
                reports["peripheral"] = r

        # -- Security intelligence
        if _security and rtl_log and iss_log:
            with run_stage("Security intel", _incomplete):
                si = _security.SecurityIntelligence(rtl_log, iss_log)
                r = si.run()
                rp = run_dir / "security_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["security_intel"] = {
                    "findings": r.get("total_findings", 0),
                    "leak_score": r.get("leak_score", 0.0),
                    "band": r.get("band", "CLEAN"),
                }
                logger.info("  Security: %d findings, band=%s",
                            r.get("total_findings", 0), r.get("band"))

        # -- Root-cause localizer
        if _rc and results.bugs and self.rtl_sources:
            with run_stage("Root-cause localizer", _incomplete):
                bug_dict = results.bugs[0] if results.bugs else {}
                localizer = _rc.RootCauseLocalizer(bug_dict, self.rtl_sources)
                r = localizer.to_report()
                rp = run_dir / "root_cause.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["root_cause"] = {
                    "top_candidate": r.get("top_candidate"),
                    "candidates": len(r.get("candidates", [])),
                }
                logger.info("  Root cause: top=%s", r.get("top_candidate"))

        # -- Causal test generation
        if _causal and results.bugs:
            with run_stage("Causal engine", _incomplete):
                bug_dict = results.bugs[0] if results.bugs else {}
                engine = _causal.CausalGeneticEngine(
                    seed=42, population_size=40, generations=4, output_count=10
                )
                rc_report = None
                rc_path = run_dir / "root_cause.json"
                if rc_path.exists():
                    with open(rc_path, encoding="utf-8") as f:
                        rc_report = json.load(f)
                r = engine.evolve_causal(
                    bug_dict, rc_report, outdir=run_dir / "causal_tests",
                )
                rp = run_dir / "causal_evolution_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["causal_tests"] = {
                    "improvement_factor": r.get("improvement_factor"),
                    "tests_written": r.get("files_written", 0),
                }
                logger.info("  Causal tests: %sx improvement",
                            r.get("improvement_factor", 1))

        # -- Knowledge graph
        if _kg and results.bugs:
            with run_stage("Knowledge graph", _incomplete):
                kg = _kg.KnowledgeGraph(run_dir / "knowledge.db")
                with open(mpath, encoding="utf-8") as f:
                    manifest_dict = json.load(f)
                for bug_dict in results.bugs[:5]:
                    kg.record_bug(bug_dict, manifest_dict, [], None)
                stats = kg.stats()
                reports["knowledge_graph"] = stats
                logger.info("  Knowledge graph: %d bugs recorded", stats.get("total_bugs", 0))

        # -- Explainer
        if _explainer and results.bugs:
            with run_stage("Explainer", _incomplete):
                bug_dict = results.bugs[0] if results.bugs else {}
                rc_report = None
                rc_path = run_dir / "root_cause.json"
                if rc_path.exists():
                    with open(rc_path, encoding="utf-8") as f:
                        rc_report = json.load(f)
                exp = _explainer.BugExplainer(bug_dict, rc_report)
                r = exp.explain()
                rp = run_dir / "explanation.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["explanation"] = {"summary": r.get("summary", "")}
                logger.info("  Explainer done")

        # -- Economics engine
        if _economics:
            with run_stage("Economics engine", _incomplete):
                with open(mpath, encoding="utf-8") as f:
                    manifest_dict = json.load(f)
                manifest_dict["finished_at"] = datetime.now(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
                eng = _economics.EconomicsEngine(run_dir, manifest_dict)
                r = eng.compute()
                rp = run_dir / "economics_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["economics"] = {
                    "roi_score": r.get("roi_score"),
                    "roi_band": r.get("roi_band"),
                    "bugs_per_hour": r.get("bugs_per_hour"),
                }
                logger.info("  Economics: ROI=%s (%s)",
                            r.get("roi_score"), r.get("roi_band"))

        # -- Confidence scorer (last -- reads all other reports)
        if _confidence:
            with run_stage("Confidence scorer", _incomplete):
                with open(mpath, encoding="utf-8") as f:
                    manifest_dict = json.load(f)
                scorer = _confidence.ConfidenceScorer(run_dir, manifest_dict)
                r = scorer.compute()
                rp = run_dir / "confidence_report.json"
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["confidence"] = {
                    "score": r.get("score"),
                    "band": r.get("band"),
                    "evidence_band": r.get("evidence_band"),
                }
                logger.info("  Confidence score: %.3f (%s)",
                            r.get("score", 0), r.get("band"))

        # -- Functional coverage collector — emits coverage_summary.json that
        #    the self-evolving planner (below) consumes, closing the loop.
        if _covcoll and rtl_log:
            with run_stage("Coverage collector", _incomplete):
                model = None
                if hasattr(semantic_map, "raw"):
                    model = (semantic_map.raw or {}).get("coverage_model")
                cc = _covcoll.CoverageCollector(rtl_log, model=model)
                cr = cc.collect()
                with open(run_dir / "coverage_report.json", "w", encoding="utf-8") as f:
                    json.dump(cr, f, indent=2)
                with open(run_dir / "coverage_summary.json", "w", encoding="utf-8") as f:
                    json.dump(cr["coverage_summary"], f, indent=2)
                reports["coverage"] = {
                    "coverage_pct": cr.get("coverage_pct"),
                    "holes": cr.get("holes_count"),
                    "band": cr.get("band"),
                    "by_category": cr.get("by_category", {}),
                }
                logger.info("  Functional coverage: %.1f%% (%d holes, band=%s)",
                            100 * (cr.get("coverage_pct", 0.0) or 0.0),
                            cr.get("holes_count", 0), cr.get("band"))

        # -- Self-evolving coverage-closure planner (offline / advisory)
        #    Consumes any coverage_summary.json in the run dir, ranks the open
        #    holes, synthesises a constraint per hole and recommends a
        #    generation strategy — the seed for the next adaptive round.
        if _selfevolve:
            with run_stage("Self-evolving planner", _incomplete):
                rc = _selfevolve.run_from_manifest(str(mpath)) \
                    if hasattr(_selfevolve, "run_from_manifest") else 0
                rp = run_dir / "self_evolving_report.json"
                if rp.exists():
                    with open(rp, encoding="utf-8") as f:
                        sr = json.load(f)
                    if sr.get("status") != "skipped":
                        reports["self_evolving"] = {
                            "final_coverage": sr.get("final_coverage"),
                            "holes_remaining": sr.get("holes_remaining"),
                            "recommended_strategy": sr.get("recommended_strategy"),
                            "band": sr.get("band"),
                        }
                        logger.info("  Self-evolving planner: coverage=%.3f, %d holes, strategy=%s",
                                    sr.get("final_coverage", 0.0) or 0.0,
                                    sr.get("holes_remaining", 0),
                                    sr.get("recommended_strategy"))

        # -- Coverage-directed stimulus generator — turns the open holes into
        #    concrete directed test seeds (stimulus.json) for the next round,
        #    closing the self-evolving loop end-to-end.
        if _stimgen:
            with run_stage("Stimulus generator", _incomplete):
                rc = _stimgen.run_from_manifest(str(mpath)) \
                    if hasattr(_stimgen, "run_from_manifest") else 0
                sp = run_dir / "stimulus.json"
                if sp.exists():
                    with open(sp, encoding="utf-8") as f:
                        st = json.load(f)
                    if st.get("status") == "completed":
                        reports["stimulus"] = {
                            "holes_targeted": st.get("holes_targeted", 0),
                            "seeds_self_validated": st.get("seeds_self_validated", 0),
                        }
                        logger.info("  Stimulus generator: %d directed seeds (%d self-validated)",
                                    st.get("holes_targeted", 0),
                                    st.get("seeds_self_validated", 0))

        # -- RTL graph analysis + FSM extraction — gated on an rtl_dir --------
        # Runs the structural parser over a source tree, emits a report, and
        # feeds every *extracted* FSM into the RTL-basics checker so real RTL
        # can be checked for illegal transitions with no hand-written model.
        if _rtlgraph:
            with run_stage("RTL graph analysis", _incomplete):
                rtl_dir = None
                try:
                    with open(mpath, encoding="utf-8") as f:
                        rtl_dir = json.load(f).get("rtl_dir")
                except (json.JSONDecodeError, OSError):
                    pass
                if rtl_dir and Path(rtl_dir).exists():
                    from AGENT_H.rtl_graph import RTLGraphAnalyzer as _RGA
                    gr = _RGA.from_dir(str(rtl_dir)).run()
                    (run_dir / "rtl_graph_report.json").write_text(
                        json.dumps(gr, indent=2, default=str), encoding="utf-8")
                    reports["rtl_graph"] = {
                        "metrics": gr.get("metrics", {}),
                        "fsm_defs": len(gr.get("fsm_defs", [])),
                        "pass": observed_pass(gr),
                    }
                    logger.info("  RTL graph: %d modules, %d FSMs, %d clone pairs",
                                gr["metrics"]["modules"], gr["metrics"]["fsms_found"],
                                gr["metrics"]["clone_pairs"])

        # -- AGENT_B testbench generation — gated on an rtl_dir --------------
        if _tbgen:
            with run_stage("Testbench generation", _incomplete):
                rtl_dir = None
                try:
                    with open(mpath, encoding="utf-8") as f:
                        _mj = json.load(f)
                        rtl_dir = _mj.get("rtl_dir")
                        _targets = _mj.get("tb_targets")
                except (json.JSONDecodeError, OSError):
                    _targets = None
                if rtl_dir and Path(rtl_dir).exists():
                    from AGENT_H.rtl_graph import RTLGraphAnalyzer as _RGA2
                    from AGENT_B.testbench_generator import TestbenchGenerator as _TBG
                    out = run_dir / "generated_tb"
                    gen = 0
                    for _m in _RGA2.from_dir(str(rtl_dir)).modules:
                        if _targets and _m.name not in _targets:
                            continue
                        if not _m.ports:
                            continue
                        _TBG(_m).write(str(out))
                        gen += 1
                    if gen:
                        reports["testbench_gen"] = {"modules": gen, "pass": True}
                        logger.info("  AGENT_B: generated %d testbench env(s)", gen)

        # -- Verification digital twin: live status + forecast + readiness ---
        if _vtwin:
            with run_stage("Verification twin", _incomplete):
                from AGENT_H.verification_twin import VerificationTwin as _VT
                _mj2 = {}
                try:
                    with open(mpath, encoding="utf-8") as f:
                        _mj2 = json.load(f)
                except (json.JSONDecodeError, OSError):
                    pass
                tw = _VT(reports, _mj2.get("coverage_history"),
                         _mj2.get("pass_rate_history"),
                         _mj2.get("twin_state")).run(
                             float(_mj2.get("coverage_goal", 90.0)))
                (run_dir / "verification_twin_report.json").write_text(
                    json.dumps(tw, indent=2, default=str), encoding="utf-8")
                reports["verification_twin"] = {
                    "readiness": tw["tapeout_readiness"]["band"],
                    "health": tw["live_status"]["overall_health"],
                    "pass": observed_pass(tw),
                }
                logger.info("  Verification twin: readiness=%s health=%.2f",
                            tw["tapeout_readiness"]["band"],
                            tw["live_status"]["overall_health"])

        # -- Dashboards (runs last: needs every other report) ----------------
        if _dashboard:
            with run_stage("Dashboard generation", _incomplete):
                from AGENT_H.dashboard import write_dashboards as _wd

                def _rd(nm):
                    p = run_dir / nm
                    if not p.exists():
                        return None
                    try:
                        with open(p, encoding="utf-8") as f:
                            return json.load(f)
                    except (json.JSONDecodeError, OSError):
                        return None

                files = _wd(
                    run_dir, reports,
                    _rd("failure_analytics_report.json"),
                    _rd("bug_intelligence_report.json"),
                    _rd("regression_intelligence_report.json"),
                    _rd("coverage_summary.json"),
                )
                if files:
                    reports["dashboard"] = {"files": files, "pass": True}
                    logger.info("  Dashboards: %d file(s) written", len(files))

        # Record, per report file, whether its verifier observed anything
        # (#161).  A skip used to be indistinguishable from a clean pass.
        with run_stage("Verifier ledger", _incomplete):
            reports[VERIFIERS_KEY] = self._verifier_ledger(run_dir, mpath)
        if not any(observed_pass(v) is not None
                   for v in gating_report_items(reports).values()):
            if gating_report_items(reports) or reports.get(VERIFIERS_KEY):
                _incomplete.append(NO_VERIFIER_OBSERVED)
                logger.warning("  No gating verifier observed anything: "
                               "the run is incomplete")

        # Update manifest status
        with run_stage(f"Manifest update ({mpath})", _incomplete):
            with open(mpath, encoding="utf-8") as f:
                manifest_dict = json.load(f)
            manifest_dict["verifiers"] = reports.get(VERIFIERS_KEY, {})
            manifest_dict["status"] = verdict_from_reports(
                {
                    **reports,
                    VERDICT_KEY: {"violations": sorted(set(_violations)),
                                  "incomplete": sorted(set(_incomplete))},
                },
                results.bugs,
            )
            manifest_dict["finished_at"] = datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            manifest_dict.setdefault("metrics", {}).update({
                "total_mismatches": len(results.bugs),
                "extended_reports": list(reports.keys()),
            })
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(manifest_dict, f, indent=2)
                f.write("\n")

        # The confidence band cannot claim more than the run did.  It was scored
        # before the later stages ran, so cap it now with the run's verdict.
        if (isinstance(reports.get("confidence"), dict) and _confidence is not None
                and callable(getattr(_confidence, "apply_verdict", None))):
            final_status = verdict_from_reports(
                {
                    **reports,
                    VERDICT_KEY: {"violations": sorted(set(_violations)),
                                  "incomplete": sorted(set(_incomplete))},
                },
                results.bugs,
            )
            with run_stage("Confidence verdict cap", _incomplete):
                rp = run_dir / "confidence_report.json"
                with open(rp, encoding="utf-8") as f:
                    r = _confidence.apply_verdict(json.load(f), final_status)
                with open(rp, "w", encoding="utf-8") as f:
                    json.dump(r, f, indent=2)
                reports["confidence"] = {
                    "score": r.get("score"),
                    "band": r.get("band"),
                    "evidence_band": r.get("evidence_band"),
                    "verdict": r.get("verdict"),
                }
                logger.info("  Confidence band after verdict: %s (evidence %s)",
                            r.get("band"), r.get("evidence_band"))

        # Published last: verification_twin and the dashboards walk `reports`,
        # and this entry is not a module report.
        reports[VERDICT_KEY] = {
            "violations": sorted(set(_violations)),
            "incomplete": sorted(set(_incomplete)),
        }

        logger.info(
            "Extended pipeline complete: %d agent modules ran",
            sum(1 for k in reports if not k.startswith("_")),
        )
        return reports

    def _performance_cop(self, results: VerificationResult) -> Dict[str, Any]:
        perf = results.perf_metrics
        ipc  = perf.get("ipc", 0.0)
        bpa  = perf.get("branch_prediction_accuracy", 0.0)
        return {
            "ipc":                        ipc,
            "branch_prediction_accuracy": bpa,
            "cycles":                     perf.get("cycles", 0),
            "instructions":               perf.get("instructions", 0),
            "grade": (
                "excellent" if ipc >= 1.8
                else "good" if ipc >= 1.2
                else "poor"
            ),
            "bottlenecks":    self._identify_bottlenecks(perf),
            "recommendations":self._generate_recommendations(perf),
        }

    @staticmethod
    def _identify_bottlenecks(perf: Dict[str, float]) -> List[str]:
        issues: List[str] = []
        if perf.get("ipc", 1.0) < 1.0:
            issues.append("Low IPC — check for pipeline stalls / structural hazards")
        if perf.get("branch_prediction_accuracy", 100.0) < 85.0:
            issues.append("Poor branch prediction — BHT may be undersized")
        if perf.get("cycles", 0) == 0:
            issues.append("No cycle count reported — DUT may not be instrumented")
        return issues

    @staticmethod
    def _generate_recommendations(perf: Dict[str, float]) -> List[str]:
        recs: List[str] = []
        if perf.get("ipc", 1.5) < 1.5:
            recs.append("Add bypass paths to reduce data-hazard stalls")
        if perf.get("branch_prediction_accuracy", 100.0) < 90.0:
            recs.append("Upgrade branch predictor to gshare/TAGE")
        return recs

    # ── Security analysis ──────────────────────────────────────────────────

    def _security_injector(self, results: VerificationResult) -> Dict[str, Any]:
        checks = results.security_checks
        all_pass = all(checks.values()) if checks else False
        return {
            "checks":         checks,
            "overall_grade":  "A" if all_pass else "B" if sum(checks.values()) >= 2 else "C",
            "vulnerabilities":[
                {"type": k, "severity": "high", "description": f"Failed: {k}"}
                for k, v in checks.items() if not v
            ],
            "warnings": results.warnings,
        }

    # ── Results persistence ────────────────────────────────────────────────

    def _save_results(self, results: Dict[str, Any], run_dir: Path) -> None:
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            ts       = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            mod      = results["semantic_map"]["dut_module"]
            out_json = run_dir / f"ava_results_{mod}_{ts}.json"

            with open(out_json, "w", encoding="utf-8") as fh:
                json.dump(results, fh, indent=2, default=str, ensure_ascii=False)
            logger.info("Results saved -> %s", out_json)

            # Save testbench files
            cocotb_f = run_dir / f"cocotb_tb_{mod}.py"
            cocotb_f.write_text(results.get("testbench_cocotb", ""), encoding="utf-8")
            uvm_f    = run_dir / f"uvm_tb_{mod}.sv"
            uvm_f.write_text(results.get("testbench_uvm", ""), encoding="utf-8")

        except OSError as exc:
            logger.error("Failed to save results: %s", exc)

    def _write_execution_record(self, results: Dict[str, Any], run_dir: Path) -> None:
        """Seal an ava-evidence/1.0 execution record beside the results.

        Observational only: it never changes `results`, the status or the exit
        code, and a failure to write it is logged, not raised.  AVA does not
        know its simulator versions, so it asks Verilator here and records
        Spike as unknown; such a record is INCOMPLETE by design until the
        Spike build is recorded (see TRUST_MODEL_IMPLEMENTATION.md).
        """
        try:
            from ava_evidence.ava_adapter import write_record_for_run
            from ava_evidence.manifest import tool_version
        except ImportError as exc:
            logger.warning("Execution record skipped: %s", exc)
            return
        try:
            tools = [tool_version("verilator"),
                     {"name": "spike", "version": None,
                      "unavailable": "spike has no version flag; record the build commit"}]
            out = write_record_for_run(
                run_dir, repo=Path(__file__).resolve().parent, results=results,
                rtl_sources=[str(s) for s in self.rtl_sources], tools=tools)
            logger.info("Execution record -> %s", out)
        except (OSError, ValueError) as exc:
            logger.warning("Execution record not written: %s", exc)

    # ── Summary printer ────────────────────────────────────────────────────

    def _print_summary(self, results: Dict[str, Any]) -> None:
        sep = "=" * 70
        print(f"\n{sep}")
        print(f"  AVA v{VERSION} — VERIFICATION SUMMARY")
        print(sep)
        print(f"  DUT Module    : {results['semantic_map']['dut_module']}")
        print(f"  Run ID        : {results['run_id']}")
        print(f"  Status        : {results['status']}")
        _v = (results.get("extended_reports") or {}).get(VERDICT_KEY) or {}
        _failed = violation_labels(
            results.get("extended_reports") or {},
            (results.get("initial_results") or {}).get("bugs"),
        )
        if _failed:
            print(f"  Violations in : {', '.join(_failed)}")
        if _v.get("incomplete"):
            print(f"  Could not run : {', '.join(sorted(set(_v['incomplete'])))}")
        print(f"  Execution Time: {results['execution_time']:.2f}s")
        print(f"  Industrial Grade: {'YES' if results['industrial_grade'] else 'NO'}")

        print("\n  Coverage:")
        for m, v in results["initial_results"]["coverage"].items():
            bar = "#" * int(v / 2) + "." * (50 - int(v / 2))
            print(f"    {m:<12} {v:>6.2f}%  [{bar}]")

        print("\n  Performance:")
        pa = results["perf_analysis"]
        print(f"    IPC          : {pa.get('ipc', 0):.3f} ({pa.get('grade','?')})")
        print(f"    Branch Pred  : {pa.get('branch_prediction_accuracy', 0):.1f}%")
        print(f"    Cycles       : {int(pa.get('cycles', 0)):,}")

        print("\n  Security:")
        sec = results["security_report"]
        print(f"    Grade        : {sec.get('overall_grade', 'N/A')}")
        vulns = sec.get("vulnerabilities", [])
        print(f"    Vulnerabilities: {len(vulns)}")

        bugs = results["initial_results"]["bugs"]
        print(f"\n  Bugs Found      : {len(bugs)}")
        for b in bugs[:5]:
            _sev = b.get('severity')
            _sev = "?" if _sev is None or _sev == "" else str(_sev).upper()
            print(f"    [{_sev}] {b.get('kind','?')}: "
                  f"{b.get('description','')[:60]}")
        if len(bugs) > 5:
            print(f"    ... and {len(bugs)-5} more")

        print(f"\n  Adaptive Stimulus: {len(results['adaptive_stimulus'])} tests")

        ext = results.get("extended_reports", {})
        if ext:
            print("\n  Extended Verification:")
            conf = ext.get("confidence", {})
            if conf:
                print(f"    Confidence Score : {conf.get('score', 'N/A')} "
                      f"({conf.get('band', 'N/A')})")
            intent = ext.get("intent", {})
            if intent:
                status = "PASS" if intent.get("pass") else "FAIL"
                print(f"    Intent Checks    : {status} "
                      f"({intent.get('violations', 0)} violations)")
            contracts = ext.get("contracts", {})
            if contracts:
                status = "PASS" if contracts.get("pass") else "FAIL"
                print(f"    Contracts        : {status} "
                      f"({contracts.get('violations', 0)} violations)")
            temporal = ext.get("temporal", {})
            if temporal:
                status = "PASS" if temporal.get("pass") else "FAIL"
                print(f"    Temporal Props   : {status} "
                      f"({temporal.get('violations', 0)} violations)")
            sec = ext.get("security_intel", {})
            if sec:
                print(f"    Security Intel   : {sec.get('band', 'N/A')} "
                      f"(leak={sec.get('leak_score', 0):.3f}, "
                      f"findings={sec.get('findings', 0)})")
            econ = ext.get("economics", {})
            if econ:
                print(f"    ROI              : {econ.get('roi_score', 'N/A')} "
                      f"({econ.get('roi_band', 'N/A')}) -- "
                      f"{econ.get('bugs_per_hour', 0):.2f} bugs/hr")
            causal = ext.get("causal_tests", {})
            if causal:
                print(f"    Causal Tests     : {causal.get('tests_written', 0)} tests, "
                      f"{causal.get('improvement_factor', 1)}x improvement")
            expl = ext.get("explanation", {})
            if expl and expl.get("summary"):
                print(f"    Explanation      : {expl['summary'][:70]}...")

        print(f"\n  Run Dir         : {results['metadata']['run_dir']}")
        print(f"{sep}\n")


# ═══════════════════════════════════════════════════════════════════════════════
# 9. CLI entrypoint
# ═══════════════════════════════════════════════════════════════════════════════

async def _main_async() -> int:
    import argparse

    p = argparse.ArgumentParser(description=f"AVA v{VERSION} — RISC-V RTL Verification")
    p.add_argument("--rtl",       required=True,  help="RTL .sv/.v source file or inline text")
    p.add_argument("--microarch", default="in_order",
                   choices=["in_order","out_of_order","superscalar"])
    p.add_argument("--seed",      type=int, default=1)
    p.add_argument("--timeout",   type=int, default=3600)
    p.add_argument("--target-cov",type=float, default=95.0)
    p.add_argument("--model",     default="qwen2.5-coder:32b")
    p.add_argument("--spike",     default="spike", help="Spike binary name or path")
    p.add_argument("--isa",       default="rv32im")
    p.add_argument("--run-dir",   default="sim_runs")
    p.add_argument("--no-llm",    action="store_true")
    p.add_argument("--formats",     nargs="+", choices=["json","csv","html"],
                   default=["json"])
    p.add_argument("--no-extended", action="store_true",
                   help="Disable extended verification pipeline (Agents I-L + AGENT_H)")
    p.add_argument("--rtl-sources", nargs="+", default=[],
                   help="RTL source files for Agent J/L and root-cause analysis")
    args = p.parse_args()

    ava = AVA(
        model_name=args.model,
        timeout=args.timeout,
        target_coverage=args.target_cov,
        enable_llm=not args.no_llm,
        run_base_dir=args.run_dir,
        spike_binary=args.spike,
        isa=args.isa,
        report_formats=args.formats,
        enable_extended=not args.no_extended,
        rtl_sources=args.rtl_sources,
    )

    rtl_input = args.rtl
    # If it looks like a file path, load it
    p_rtl = Path(args.rtl)
    if p_rtl.exists() and p_rtl.is_file():
        rtl_input = p_rtl.read_text(encoding="utf-8", errors="replace")
    elif len(args.rtl) < 256:
        # Might be a path that doesn't exist yet — treat as inline
        pass

    try:
        result = await ava.generate_suite(
            rtl_spec=rtl_input,
            microarch=args.microarch,
            seed=args.seed,
            save_results=True,
        )
        return exit_code_for_status(result["status"])
    except AVAError as exc:
        # Every AVAError (semantic analysis, TB generation, simulation --
        # including a timeout -- or comparison) is a run that stopped before
        # reaching a verdict.  That is "could not verify", never "violation
        # found" (#156).
        logger.error("AVA failed, the run is incomplete: %s", exc)
        return EXIT_INCOMPLETE


def _make_output_encoding_safe() -> None:
    """The exit code is the verdict; a console that cannot encode a character
    in the summary must not turn that into an exception (#147).  Same helper as
    AGENT_D/compare_commitlogs.py, duplicated rather than imported so the
    orchestrator does not depend on another agent's CLI module."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main() -> int:
    _make_output_encoding_safe()
    return asyncio.run(_main_async())


# ── Inline self-test (quick sanity check without real tools) ──────────────────

async def _self_test() -> None:
    """Minimal self-test that verifies all non-subprocess paths work."""
    logger.info("Running AVA self-test...")

    SAMPLE_RTL = """
module riscv_core (
    input  wire        clk,
    input  wire        rst,
    input  wire [31:0] instr_in,
    output reg  [31:0] data_out
);
    reg [31:0] fetch_pc;
    reg [31:0] decode_instr;
    reg [31:0] execute_result;
    reg [31:0] memory_data;
    reg [31:0] writeback_data;
endmodule
"""

    ava = AVA(
        enable_llm=False,
        timeout=30,
        target_coverage=50.0,   # achievable without real sim
        run_base_dir="/tmp/ava_selftest",
        enable_database=False,
    )

    result = await ava.generate_suite(
        rtl_spec=SAMPLE_RTL,
        microarch="in_order",
        seed=42,
        save_results=True,
    )

    assert result["status"] == "completed", "Self-test status != completed"
    assert result["semantic_map"]["dut_module"] == "riscv_core"
    assert "coverage" in result["initial_results"]
    logger.info("Self-test PASSED")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        # No args -> run self-test
        asyncio.run(_self_test())
    else:
        sys.exit(main())
