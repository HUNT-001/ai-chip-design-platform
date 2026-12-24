"""The unified tool execution contract.

Three things every external tool integration has, whatever the tool:

1. a **descriptor**: which executables it needs, how their versions are read,
   its exit semantics, its outputs and what it can and cannot report
   (``descriptor`` / ``descriptors``; built from ``vcampaign.stages.KINDS`` so
   there is one table, not two)
2. a **lifecycle**: ``DISCOVERED -> VALIDATED -> CONFIGURED -> QUEUED ->
   RUNNING -> one of COMPLETED, FAILED, CANCELLED, TIMED_OUT, INCOMPLETE``
3. a **normalized execution result** (``ava-eda-execution/1``) derived from the
   sealed record and nothing else, with VOE's validation attached; and a check
   (``check_execution``) that refuses a result its record does not back

Lifecycle meaning:

    COMPLETED   the tool ran to an exit that gives a verdict; the verdict
                (``result``) can be PASS, FAIL or INCONCLUSIVE.  A failing test
                is a completed execution, not a failed one.
    FAILED      the execution itself failed: tool missing, configuration
                refused, compile or elaboration error, simulation aborted
    TIMED_OUT   killed at its timeout (never a pass, never a proof)
    CANCELLED   the campaign was cancelled before the stage ran
    INCOMPLETE  no trustworthy outcome: interrupted, outputs missing, record
                tampered, or the record's own output contradicts its exit status

``design_correctness`` is ``NOT_CLAIMED`` in every result: a passing test run is
evidence about one check, not a statement that the RTL is correct.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ava_evidence import manifest as M
from ava_evidence import validate as V

from ..vcampaign import normalize as N
from ..vcampaign import stages as ST
from ..vcampaign import tools as T
from . import classify as CL

DESCRIPTOR_SCHEMA = "ava-eda-tool/1"
EXECUTION_SCHEMA = "ava-eda-execution/1"

LIFECYCLE = ("DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "RUNNING",
             "COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "INCOMPLETE")
TERMINAL = ("COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "INCOMPLETE")
TRANSITIONS: Dict[str, tuple] = {
    "DISCOVERED": ("VALIDATED", "FAILED", "CANCELLED"),
    "VALIDATED": ("CONFIGURED", "FAILED", "CANCELLED"),
    "CONFIGURED": ("QUEUED", "FAILED", "CANCELLED"),
    "QUEUED": ("RUNNING", "CANCELLED"),
    "RUNNING": ("COMPLETED", "FAILED", "TIMED_OUT", "INCOMPLETE"),
}

ERROR_CLASSES = ("NONE", "TOOL_NOT_FOUND", "INVALID_CONFIG", "MISSING_SOURCE", "COMPILE_ERROR",
                 "ELABORATION_ERROR", "SIMULATION_FAILURE", "TEST_FAILURE", "PROPERTY_VIOLATION",
                 "PROOF_INCONCLUSIVE", "TIMEOUT", "INTERRUPTED", "RESOURCE_LIMIT", "OUTPUT_MISSING",
                 "RECORD_TAMPERED", "UNKNOWN")
RESULTS = ("PASS", "FAIL", "INCONCLUSIVE", "NONE")

# What each kind can report.  Only what is implemented and tested is True.  Verilator coverage (Day 18) is
# opt-in per stage (args.coverage) and checked on real runs in tests/test_day18_readiness_realtools.py.
SUPPORTS = {
    "verilator_build": {"build_diagnostics": True, "coverage": True, "waveform": False, "test_level_results": False},
    "verilator_run": {"build_diagnostics": False, "coverage": True, "waveform": False, "test_level_results": False},
    "icarus_build": {"build_diagnostics": True, "coverage": False, "waveform": False, "test_level_results": False},
    "icarus_run": {"build_diagnostics": False, "coverage": False, "waveform": False, "test_level_results": False},
    "cocotb_build": {"build_diagnostics": True, "coverage": False, "waveform": False, "test_level_results": False},
    "cocotb_test": {"build_diagnostics": False, "coverage": False, "waveform": False, "test_level_results": True},
    "formal": {"build_diagnostics": True, "coverage": False, "waveform": True, "test_level_results": False,
               "counterexample": True},
}


class ContractError(ValueError):
    pass


def check_path(states: List[str]) -> None:
    """Raise unless ``states`` is a legal lifecycle path ending in a terminal state."""
    if not states or states[0] != "DISCOVERED":
        raise ContractError("a lifecycle starts at DISCOVERED")
    for a, b in zip(states, states[1:]):
        if b not in TRANSITIONS.get(a, ()):
            raise ContractError(f"illegal transition {a} -> {b}")
    if states[-1] not in TERMINAL:
        raise ContractError(f"{states[-1]} is not terminal")


# ── descriptors ──────────────────────────────────────────────────────────────

def descriptor(kind: str) -> Dict[str, Any]:
    if kind not in ST.KINDS:
        raise ContractError(f"unknown kind {kind!r}")
    k = ST.KINDS[kind]
    tools = []
    for name in k["tools"]:
        if name in T.PRESENCE_ONLY:
            tools.append({"name": name, "version_args": None, "presence_only": True})
        else:
            tools.append({"name": name, "version_args": list(T.VERSION_ARGS[name]), "presence_only": False})
    return {"schema": DESCRIPTOR_SCHEMA, "adapter": T.ADAPTER_VERSION, "kind": kind, "role": k["role"],
            "activity": k["activity"], "exit_semantics": k["exit"], "tools": tools,
            "consumes": list(k["consumes"]), "required_args": list(ST.REQUIRED_ARGS[kind]),
            "supports": dict(SUPPORTS[kind]),
            "isolation": {**ST.ISOLATION, "env": "allow-list"}}   # sandbox: what the stages require (#265)


def descriptors() -> List[Dict[str, Any]]:
    return [descriptor(k) for k in sorted(ST.KINDS)]


def check_descriptor(d: Dict[str, Any]) -> List[str]:
    errs = []
    for f in ("schema", "adapter", "kind", "role", "activity", "exit_semantics", "tools", "supports"):
        if f not in d:
            errs.append(f"missing {f}")
    if d.get("schema") != DESCRIPTOR_SCHEMA:
        errs.append(f"schema must be {DESCRIPTOR_SCHEMA}")
    if d.get("activity") not in M.ACTIVITIES:
        errs.append(f"activity must be one of {M.ACTIVITIES}")
    if d.get("exit_semantics") not in ("posix", "ava"):
        errs.append("exit_semantics must be posix or ava")
    for t in d.get("tools") or []:
        if not t.get("presence_only") and not t.get("version_args"):
            errs.append(f"tool {t.get('name')}: needs version_args or presence_only")
    return errs


def discover(kind: str, probe: Callable[[str], Dict[str, Any]] = T.probe) -> Dict[str, Any]:
    """Probe the tools of ``kind``: DISCOVERED when all are present, else FAILED / TOOL_NOT_FOUND."""
    d = descriptor(kind)
    probes = {t["name"]: probe(t["name"]) for t in d["tools"]}
    missing = sorted(n for n, p in probes.items() if p.get("version") is None)
    return {"kind": kind, "state": "FAILED" if missing else "DISCOVERED",
            "error_class": "TOOL_NOT_FOUND" if missing else "NONE", "missing": missing,
            "tools": {n: {"version": p.get("version"), "unavailable": p.get("unavailable")}
                      for n, p in probes.items()}}


# ── the normalized execution result ──────────────────────────────────────────

_FAILED = {"TOOL_NOT_FOUND", "INVALID_CONFIG", "MISSING_SOURCE", "COMPILE_ERROR", "ELABORATION_ERROR",
           "SIMULATION_FAILURE", "UNKNOWN"}
_INCOMPLETE = {"INTERRUPTED", "RESOURCE_LIMIT", "OUTPUT_MISSING", "RECORD_TAMPERED"}


def lifecycle_path(error_class: str, ran: bool, result: str) -> List[str]:
    pre = ["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "RUNNING"]
    if error_class == "TOOL_NOT_FOUND" and not ran:
        return ["DISCOVERED", "FAILED"]
    if error_class in ("INVALID_CONFIG", "MISSING_SOURCE"):
        return ["DISCOVERED", "FAILED"] if not ran else pre + ["FAILED"]
    if error_class == "TIMEOUT":
        return pre + ["TIMED_OUT"]
    if error_class in _INCOMPLETE or result == "INVALID":
        return pre + ["INCOMPLETE"]
    if error_class in _FAILED:
        return pre + ["FAILED"]
    return pre + ["COMPLETED"]


def _result_of(items: List[Dict[str, Any]], role: str, error_class: str) -> str:
    classes = {r.get("classification") for r in items}
    if "INVALID" in classes:
        return "INVALID"
    if role == "build" or error_class in _FAILED:
        return "NONE"  # a build, or an execution that failed, has no verdict about the check
    if "FAIL" in classes:
        return "FAIL"
    if classes and classes <= {"PASS", "SKIPPED"} and error_class == "NONE":
        return "PASS"
    if classes & {"INCONCLUSIVE", "UNPROVEN", "INCOMPLETE"} or error_class == "PROOF_INCONCLUSIVE":
        return "INCONCLUSIVE"
    return "NONE"


def bases_for(work: Optional[Path], repo: Optional[Path]) -> Optional[Dict[str, Path]]:
    if work is None:
        return None
    b = {"run": Path(work)}
    if repo is not None:
        b["repo"] = Path(repo)
    return b


def normalize_execution(rec: Dict[str, Any], work: Optional[Path], stage: Dict[str, Any],
                        spec: Dict[str, Any], repo: Optional[Path] = None,
                        records: Optional[Dict[str, Dict[str, Any]]] = None,
                        observed: str = "real") -> Dict[str, Any]:
    """The ``ava-eda-execution/1`` result of one sealed record."""
    kind = stage["kind"]
    role = ST.KINDS[kind]["role"]
    ecls, evidence = CL.classify(rec, work, kind)
    items = N.normalize(rec, work, stage, spec, records)
    result = _result_of(items, role, ecls)
    ex = rec.get("execution") or {}
    ran = ex.get("command") is not None and ex.get("exit_status") is not None or ecls == "TIMEOUT"
    path = lifecycle_path(ecls, ran, result)
    vr = V.validate(rec, bases_for(work, repo))
    src = rec.get("source") or {}
    tools = [{"name": t.get("name"), "version": t.get("version")} for t in rec.get("tools") or []]
    return {
        "schema": EXECUTION_SCHEMA,
        "execution_id": rec.get("execution_id"),
        "campaign_id": rec.get("campaign_id"),
        "stage": stage["id"], "kind": kind, "role": role,
        "adapter": (rec.get("test") or {}).get("config", {}).get("adapter"),
        "observed": observed,
        "tools": tools,
        "lifecycle": path[-1], "lifecycle_path": path,
        "result": "NONE" if result == "INVALID" else result,
        "result_items": [{"result_id": r.get("result_id"), "item": r.get("item"),
                          "classification": r.get("classification")} for r in items],
        "error_class": ecls, "error_evidence": evidence,
        "exit_status": ex.get("exit_status"), "exit_semantics": ex.get("exit_semantics"),
        "outcome": ex.get("outcome"), "observed_by": ex.get("observed_by"),
        "started_at": ex.get("started_at"), "ended_at": ex.get("ended_at"), "duration_s": ex.get("duration_s"),
        "command": ex.get("command"),
        "source": {"repo": src.get("repo"), "commit": src.get("commit"), "dirty": src.get("dirty")},
        "config_digest": (rec.get("test") or {}).get("config_sha256"),
        "artifacts": [{"path": a.get("path"), "role": a.get("role"), "base": a.get("base", "run"),
                       "sha256": a.get("sha256")} for a in rec.get("artifacts") or []],
        "record_digest": rec.get("record_digest"),
        "evidence": {"voe_state": vr.state, "integrity": vr.integrity,
                     "findings": vr.codes()},
        "design_correctness": "NOT_CLAIMED",
    }


def not_run_execution(stage: Dict[str, Any], row: Dict[str, Any], campaign_id: str) -> Dict[str, Any]:
    """A stage with no record (cancelled, or never reached)."""
    st = (row or {}).get("state") or (row or {}).get("outcome")
    life = "CANCELLED" if st == "cancelled" else "INCOMPLETE"
    path = ["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "CANCELLED"] if life == "CANCELLED" else \
        ["DISCOVERED", "VALIDATED", "CONFIGURED", "QUEUED", "RUNNING", "INCOMPLETE"]
    return {"schema": EXECUTION_SCHEMA, "execution_id": None, "campaign_id": campaign_id,
            "stage": stage["id"], "kind": stage["kind"], "role": ST.KINDS[stage["kind"]]["role"],
            "observed": "none", "tools": [], "lifecycle": life, "lifecycle_path": path, "result": "NONE",
            "result_items": [], "error_class": "NONE" if life == "CANCELLED" else "UNKNOWN",
            "error_evidence": [f"scheduler state {st!r}, no record"], "exit_status": None,
            "record_digest": None, "evidence": {"voe_state": None, "integrity": "unchecked", "findings": []},
            "design_correctness": "NOT_CLAIMED"}


def check_execution(n: Dict[str, Any], rec: Optional[Dict[str, Any]]) -> List[str]:
    """Every way ``n`` claims more than ``rec`` backs.  Empty means consistent."""
    errs: List[str] = []
    if n.get("schema") != EXECUTION_SCHEMA:
        errs.append(f"schema must be {EXECUTION_SCHEMA}")
    life, res = n.get("lifecycle"), n.get("result")
    if life not in TERMINAL:
        errs.append(f"lifecycle {life!r} is not terminal")
    try:
        check_path(list(n.get("lifecycle_path") or []))
        if (n.get("lifecycle_path") or [None])[-1] != life:
            errs.append("lifecycle_path does not end at lifecycle")
    except ContractError as exc:
        errs.append(str(exc))
    if n.get("error_class") not in ERROR_CLASSES:
        errs.append(f"unknown error_class {n.get('error_class')!r}")
    if res not in RESULTS:
        errs.append(f"unknown result {res!r}")
    if n.get("design_correctness") != "NOT_CLAIMED":
        errs.append("design_correctness must be NOT_CLAIMED")
    if rec is None:
        if life not in ("CANCELLED", "INCOMPLETE") or res != "NONE":
            errs.append("a result with no record can only be CANCELLED or INCOMPLETE with result NONE")
        return errs
    if rec.get("record_digest") != M.record_digest(rec):
        if life != "INCOMPLETE" or res != "NONE":
            errs.append("the record does not match its digest, so the result must be INCOMPLETE/NONE")
    if n.get("record_digest") != rec.get("record_digest"):
        errs.append("record_digest differs from the record's")
    ex = rec.get("execution") or {}
    if n.get("exit_status") != ex.get("exit_status"):
        errs.append("exit_status differs from the record's")
    if life == "COMPLETED":
        if not isinstance(ex.get("exit_status"), int) or ex.get("observed_by") != "process_exit":
            errs.append("COMPLETED needs an exit status the runner observed")
        if (n.get("evidence") or {}).get("integrity") == "broken":
            errs.append("COMPLETED with broken evidence integrity")
    if res == "PASS":
        if life != "COMPLETED" or ex.get("outcome") != "pass":
            errs.append("PASS needs a COMPLETED execution whose exit status says pass")
    if life == "TIMED_OUT" and (ex.get("exit_status") is not None or ex.get("error") != "timeout"):
        errs.append("TIMED_OUT needs the runner's timeout")
    if life == "TIMED_OUT" and res not in ("NONE",):
        errs.append("a timed-out execution has no result")
    return errs
