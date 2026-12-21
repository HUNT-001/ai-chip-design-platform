"""Why an execution did not produce a clean verdict, from its sealed record and its own logs.

The class comes from what the record observed (exit status, the runner's own
error, signals) and then from the tool's own diagnostics.  A log is read only
if its bytes still match the record, so an edited log cannot change a class.
Each class comes with the lines that decided it (``evidence``, at most 5).

Classes (``contract.ERROR_CLASSES``):

    NONE                 the tool ran and its exit status gives a verdict
    TOOL_NOT_FOUND       a tool the stage needs is not on PATH, or would not start
    INVALID_CONFIG       the stage's arguments were refused before anything ran
    MISSING_SOURCE       a source file named by the stage does not exist
    COMPILE_ERROR        the compiler rejected the source (syntax, types, lint as error)
    ELABORATION_ERROR    the source parsed but the design could not be built
                         (top module or an instantiated module not found)
    SIMULATION_FAILURE   the simulation stopped without a verdict ($fatal, crash, no SIM_RESULT)
    TEST_FAILURE         the testbench ran and reported a failing check
    PROPERTY_VIOLATION   a formal check found a counterexample
    PROOF_INCONCLUSIVE   a formal run ended without proof or counterexample
    TIMEOUT              killed at the stage's timeout
    INTERRUPTED          killed by a signal that no limit of ours sent
    RESOURCE_LIMIT       killed by a CPU, memory or file-size limit we set
    OUTPUT_MISSING       exit status says pass, a required output is absent
    RECORD_TAMPERED      the record does not match its digest
    UNKNOWN              none of the above fits; the evidence lines say what was seen
"""
from __future__ import annotations

import json
import re
import signal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ava_evidence import manifest as M

from ..vcampaign import normalize as N

LIMIT_SIGNALS = {getattr(signal, n) for n in ("SIGXCPU", "SIGXFSZ", "SIGKILL", "SIGSEGV") if hasattr(signal, n)}

VERILATOR_ELAB = re.compile(
    r"(Cannot find file containing module|Can't find definition of|Specified --top-module '[^']*' was not found"
    r"|Cannot find top module|Unsupported: .*top|not found in design)", re.I)
VERILATOR_ERR = re.compile(r"^%Error[^:]*:.*$", re.M)
ICARUS_ELAB = re.compile(r"(Unknown module type|Unable to find the root module|elaboration errors)", re.I)
ICARUS_ERR = re.compile(r"^.*(syntax error|error:).*$", re.M | re.I)
FATAL = re.compile(r"(\$fatal|%Fatal|Assertion failed|Segmentation fault|core dumped)", re.I)


def _lines(text: str, pat: re.Pattern, n: int = 5) -> List[str]:
    out = []
    for line in text.splitlines():
        if pat.search(line):
            out.append(line.strip()[:200])
            if len(out) >= n:
                break
    return out


def _logs(rec: Dict[str, Any], work: Optional[Path]) -> str:
    eid = rec.get("execution_id")
    parts = []
    for name in ("stderr.txt", "stdout.txt"):
        t = N._read(rec, work, f".evidence_logs/{eid}/{name}")
        if t:
            parts.append(t)
    for p in ("sim.log", "yosys.log", "bmc.log", "induction.log"):
        t = N._read(rec, work, p)
        if t:
            parts.append(t)
    return "\n".join(parts)


def _compile_class(kind: str, text: str) -> Tuple[str, List[str]]:
    if kind.startswith("icarus"):
        if ICARUS_ELAB.search(text):
            return "ELABORATION_ERROR", _lines(text, ICARUS_ELAB)
        hits = _lines(text, ICARUS_ERR)
        return ("COMPILE_ERROR", hits) if hits else ("UNKNOWN", [])
    if VERILATOR_ELAB.search(text):
        return "ELABORATION_ERROR", _lines(text, VERILATOR_ELAB)
    hits = _lines(text, VERILATOR_ERR)
    return ("COMPILE_ERROR", hits) if hits else ("UNKNOWN", [])


def classify(rec: Dict[str, Any], work: Optional[Path], kind: str) -> Tuple[str, List[str]]:
    """``(error_class, evidence lines)`` for one sealed record of a stage of ``kind``."""
    if rec.get("record_digest") != M.record_digest(rec):
        return "RECORD_TAMPERED", ["record_digest does not match the record"]
    ex = rec.get("execution") or {}
    err = str(ex.get("error") or "")
    status = ex.get("exit_status")
    if err.startswith("tool unavailable"):
        return "TOOL_NOT_FOUND", [err]
    if err.startswith("invalid configuration"):
        return ("MISSING_SOURCE" if "missing source" in err else "INVALID_CONFIG"), [err[:200]]
    if err == "timeout":
        return "TIMEOUT", [f"killed after the stage timeout ({ex.get('duration_s')} s)"]
    if err == "could not start":
        return "TOOL_NOT_FOUND", [err]
    if status is None:
        return "UNKNOWN", [err or "no exit status"]
    if status < 0:
        sig = -status
        limits = ((ex.get("isolation") or {}).get("limits") or {})
        name = signal.Signals(sig).name if sig in {s.value for s in signal.Signals} else str(sig)
        if limits and sig in LIMIT_SIGNALS:
            return "RESOURCE_LIMIT", [f"killed by {name} with limits {limits}"]
        return "INTERRUPTED", [f"killed by {name}"]
    oc = ex.get("outcome")
    text = _logs(rec, work)
    if oc == "pass":
        missing = [a["path"] for a in rec.get("artifacts") or []
                   if a.get("role") == "output" and a.get("required") and not a.get("sha256")]
        if missing:
            return "OUTPUT_MISSING", [f"exit {status} but outputs missing: {missing}"]
        return "NONE", []
    if kind in ("verilator_build", "icarus_build", "cocotb_build"):
        return _compile_class(kind, text)
    if kind in ("verilator_run", "icarus_run"):
        if oc == "fail":
            return "TEST_FAILURE", _lines(text, re.compile(r"(SIM_RESULT|MISMATCH)"))
        return "SIMULATION_FAILURE", (_lines(text, FATAL) or ["no single SIM_RESULT line in the simulation output"])
    if kind == "cocotb_test":
        if oc == "fail":
            return "TEST_FAILURE", _lines(text, re.compile(r"(FAIL|MISMATCH|AssertionError)"))
        return "SIMULATION_FAILURE", (_lines(text, FATAL) or [f"cocotb driver exit {status}"])
    if kind == "formal":
        fr = N._read(rec, work, "formal_result.json")
        st = None
        if fr:
            try:
                st = json.loads(fr).get("status")
            except ValueError:
                st = None
        if oc == "fail" or st == "FAIL":
            return "PROPERTY_VIOLATION", [f"formal status {st or 'FAIL'}"]
        if st in ("UNPROVEN", "UNKNOWN"):
            return "PROOF_INCONCLUSIVE", [f"formal status {st}"]
        yerr = _lines(text, re.compile(r"^ERROR:", re.M))  # yosys read/elaboration errors
        if yerr:
            return ("ELABORATION_ERROR" if re.search(r"(not found|Module .* referenced)", " ".join(yerr), re.I)
                    else "COMPILE_ERROR"), yerr
        return "UNKNOWN", [f"formal status {st}"] if st else [f"exit {status}"]
    return "UNKNOWN", [f"exit {status}, outcome {oc}"]
