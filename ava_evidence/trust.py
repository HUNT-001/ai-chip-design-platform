"""Trust: what may be claimed from one execution record, and nothing more.

The assessment keeps six things apart that a single score would blur:

    execution_outcome         PASSED | FAILED | INCOMPLETE | ERROR | UNKNOWN
                              from the observed exit status only
    evidence_completeness     COMPLETE | PARTIAL | MISSING
    evidence_integrity        INTACT | PARTIAL | BROKEN | UNCHECKED
                              (files re-hashed against the record)
    reproducibility           NOT_VERIFIED | READY | ATTEMPTED | SUCCEEDED | FAILED
    independent_verification  NONE | AI_ONLY | NOT_INDEPENDENT | CONFIRMED | DISPUTED
    overall                   VERIFIED | SUPPORTED | FAILED | INCOMPLETE |
                              UNVERIFIED | CONTRADICTORY | INVALID

Overall is decided by the first rule that applies, in order:

    R1 INVALID        validation INVALID, or an artifact or the record changed
    R2 CONTRADICTORY  evidence disagrees: within the record, with an
                      independent check, or with a valid reproduction
    R3 FAILED         the observed outcome is a failure
    R4 UNVERIFIED     no observed exit status behind the result
    R5 INCOMPLETE     the run was incomplete or errored, or required
                      evidence is missing
    R7 VERIFIED       observed pass + COMPLETE + INTACT + SUCCEEDED + CONFIRMED
    R6 SUPPORTED      observed pass with complete evidence, short of R7
  The
top state, VERIFIED, needs every one of: an observed pass, COMPLETE
validation, INTACT artifacts, a SUCCEEDED reproduction and a CONFIRMED
independent check.  An AI-written report is never an independent check, a
check by the same producer is never independent, and a result label is never
evidence.  Since Day 12 two more self-declared facts no longer confirm: a
human attestation (nothing authenticates who wrote it; it can still dispute)
and a tool check whose run is the same program as the run it checks, whatever
tool name it declares (see ``program_fingerprint``).  There are no percentages: a category says which rule decided it.

Scope.  VERIFIED means "this execution's reported outcome is backed by
intact, reproduced and independently confirmed evidence".  It never means the
design is correct, that coverage closed, or that the test was a good test.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import manifest as m
from . import validate as v
from .repro import reproduction_status

VERIFIED = "VERIFIED"
SUPPORTED = "SUPPORTED"
FAILED = "FAILED"
INCOMPLETE = "INCOMPLETE"
UNVERIFIED = "UNVERIFIED"
CONTRADICTORY = "CONTRADICTORY"
INVALID = "INVALID"

OVERALL = (VERIFIED, SUPPORTED, FAILED, INCOMPLETE, UNVERIFIED, CONTRADICTORY, INVALID)

SCOPE = "the reported outcome of this one execution"
NOT_CLAIMED = ("design correctness", "coverage closure", "test quality",
               "who produced the evidence (hashes show integrity, not authorship)")

_OUTCOME = {"pass": "PASSED", "fail": "FAILED", "incomplete": "INCOMPLETE", "error": "ERROR"}


class TrustViolation(ValueError):
    """An attempt to set a trust state the evidence does not support."""


@dataclass
class Assessment:
    execution_id: Optional[str]
    record_digest: Optional[str]
    execution_outcome: str
    evidence_completeness: str
    evidence_integrity: str
    reproducibility: str
    independent_verification: str
    overall: str
    rule: str
    reasons: List[str] = field(default_factory=list)
    validation: Dict[str, Any] = field(default_factory=dict)
    evidence: List[Dict[str, Any]] = field(default_factory=list)
    scope: str = SCOPE
    not_claimed: List[str] = field(default_factory=lambda: list(NOT_CLAIMED))

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


def _producer_tools(rec: Dict[str, Any]) -> set:
    return {t.get("name") for t in rec.get("tools") or []
            if isinstance(t, dict) and t.get("name") not in (None, "python")}


def program_fingerprint(rec: Dict[str, Any]) -> Optional[Tuple[Any, ...]]:
    """What program a run executed: its recorded command, plus the bytes of every
    input the command names (the script or binary, not the data it reads).

    Two runs with the same fingerprint ran the same program, whatever tool names
    they declare.  ``None`` when no command was recorded, so independence can't
    be shown.  This compares bytes the records declare; like every other check
    here it shows integrity, not authorship."""
    ex = rec.get("execution") if isinstance(rec.get("execution"), dict) else {}
    cmd = ex.get("command")
    if not isinstance(cmd, list) or not cmd:
        return None
    args = {str(c)[len(m.REPO_PREFIX):] if str(c).startswith(m.REPO_PREFIX) else str(c) for c in cmd}
    named = sorted((str(a.get("path")), str(a.get("sha256")))
                   for a in rec.get("artifacts") or []
                   if isinstance(a, dict) and a.get("role") == "input" and str(a.get("path")) in args)
    return (tuple(str(c) for c in cmd), tuple(named))


def independent_status(record: Dict[str, Any], outcome: Optional[str], store=None) -> Tuple[str, List[str]]:
    """Classify ``independent_checks``.  Only an evidenced, non-AI check by a
    different producer counts; disagreement outranks agreement."""
    lookup = store.get if store is not None else None
    checks = record.get("independent_checks") or []
    if not checks:
        return "NONE", ["no independent check"]
    if outcome is None:
        return "NONE", ["no observed outcome for a check to confirm"]
    notes: List[str] = []
    confirmed = disputed = ai = self_ = 0
    for chk in checks:
        if not isinstance(chk, dict):
            continue
        kind = chk.get("kind")
        if kind == "ai":
            ai += 1
            notes.append(f"{chk.get('checker', 'AI')}: an AI report is not independent evidence")
            continue
        if chk.get("independent") is False or chk.get("checker") == record.get("producer"):
            self_ += 1
            notes.append(f"{chk.get('checker', '?')}: same producer, not independent")
            continue
        if kind == "tool":
            other = lookup(chk.get("execution_id")) if lookup and chk.get("execution_id") else None
            if other is None:
                notes.append(f"{chk.get('checker', '?')}: cited record not found")
                continue
            if other.get("execution_id") == record.get("execution_id"):
                self_ += 1
                notes.append("check cites the record itself")
                continue
            if (other.get("test") or {}).get("id") != (record.get("test") or {}).get("id"):
                notes.append(f"{other.get('execution_id')}: checks a different test")
                continue
            mine, theirs = _producer_tools(record), _producer_tools(other)
            if not theirs or theirs & mine:
                self_ += 1
                notes.append(f"{other.get('execution_id')}: shares a tool with the run it checks")
                continue
            ov = v.validate(other, lookup=lookup)
            ex = other.get("execution") or {}
            if ov.state != v.COMPLETE or ex.get("observed_by") not in v.OBSERVERS:
                notes.append(f"{other.get('execution_id')}: checking record is {ov.state}")
                continue
            fp_mine, fp_theirs = program_fingerprint(record), program_fingerprint(other)
            if fp_mine is None or fp_theirs is None:
                self_ += 1
                notes.append(f"{other.get('execution_id')}: no recorded command, so the check can't be "
                             f"shown to run a different program")
                continue
            if fp_mine == fp_theirs:
                self_ += 1
                notes.append(f"{other.get('execution_id')}: same program and command as the run it checks, "
                             f"under another tool name")
                continue
            if ex.get("outcome") == outcome:
                confirmed += 1
            else:
                disputed += 1
                notes.append(f"{other.get('execution_id')}: independent run says {ex.get('outcome')!r}")
        elif kind == "human":
            if chk.get("checker") and chk.get("evidence") and chk.get("result"):
                if chk["result"] == outcome:
                    # Day 12: nothing authenticates a human attestation, so it can't
                    # confirm.  It can still dispute: a downgrade needs no proof.
                    self_ += 1
                    notes.append(f"{chk['checker']}: human review is not authenticated, "
                                 f"so it does not confirm")
                else:
                    disputed += 1
            else:
                notes.append("human check without reviewer, evidence or result")
        else:
            notes.append(f"unknown check kind {kind!r}")
    if disputed:
        return "DISPUTED", notes
    if confirmed:
        return "CONFIRMED", notes
    if ai and not self_:
        return "AI_ONLY", notes
    if self_:
        return "NOT_INDEPENDENT", notes
    return "NONE", notes


def assess(record: Dict[str, Any], base_dir: Optional[Path] = None, store=None,
           validation: Optional[v.ValidationResult] = None) -> Assessment:
    """Assess ``record``.  Pass ``base_dir`` to check artifact integrity and
    ``store`` (an EvidenceStore or anything with ``get`` and
    ``reproductions_of``) to resolve checks, citations and reproductions."""
    lookup = store.get if store is not None else None
    val = validation or v.validate(record, base_dir=base_dir, lookup=lookup)
    rec = record if isinstance(record, dict) else {}
    ex = rec.get("execution") if isinstance(rec.get("execution"), dict) else {}
    observed = ex.get("exit_status") is not None and ex.get("observed_by") in v.OBSERVERS
    outcome = ex.get("outcome") if observed else None
    exec_outcome = _OUTCOME.get(outcome, "UNKNOWN") if outcome else (
        "ERROR" if ex.get("observed_by") == "engine_error" else "UNKNOWN")

    completeness = {"COMPLETE": "COMPLETE", "INCOMPLETE": "PARTIAL"}.get(val.state, "PARTIAL")
    if not rec.get("artifacts"):
        completeness = "MISSING"
    integrity = {"intact": "INTACT", "broken": "BROKEN", "incomplete": "PARTIAL"}.get(
        val.integrity, "UNCHECKED")
    if any(f.code == "invalid:record_digest" for f in val.findings):
        integrity = "BROKEN"

    repro = reproduction_status(rec, store, base_dir=base_dir) if val.state != v.INVALID \
        else "NOT_VERIFIED"
    indep, indep_notes = independent_status(rec, outcome, store)

    reasons: List[str] = []
    if repro == "READY" and integrity in ("PARTIAL", "BROKEN"):
        # the record could be re-run, but the files it needs are not all here
        repro = "NOT_VERIFIED"
        reasons.append("not reproduction-ready: recorded files are missing or changed")
    if val.state == v.INVALID or integrity == "BROKEN":
        overall, rule = INVALID, "R1 invalid record or broken integrity"
    elif val.state == v.CONTRADICTORY or indep == "DISPUTED" or repro == "FAILED":
        overall, rule = CONTRADICTORY, "R2 evidence disagrees with itself or with a re-run"
    elif exec_outcome == "FAILED":
        overall, rule = FAILED, "R3 the run failed"
    elif val.state == v.UNVERIFIED or exec_outcome == "UNKNOWN":
        overall, rule = UNVERIFIED, "R4 no observed execution evidence for the result"
    elif exec_outcome in ("INCOMPLETE", "ERROR") or completeness != "COMPLETE":
        overall, rule = INCOMPLETE, "R5 the run or its evidence is incomplete"
    elif integrity == "INTACT" and repro == "SUCCEEDED" and indep == "CONFIRMED":
        overall, rule = VERIFIED, "R7 pass, complete, intact, reproduced, independently confirmed"
    else:
        overall, rule = SUPPORTED, "R6 observed pass with complete evidence"
        if integrity != "INTACT":
            reasons.append(f"artifact integrity {integrity.lower()}: not re-hashed against files")
        if repro != "SUCCEEDED":
            reasons.append(f"reproducibility {repro}")
        if indep != "CONFIRMED":
            reasons.append(f"independent verification {indep}")
    reasons += [f.code for f in val.findings if f.severity not in ("info",)][:20]
    reasons += indep_notes

    evidence = [{"path": a.get("path"), "role": a.get("role"), "sha256": a.get("sha256")}
                for a in rec.get("artifacts") or [] if isinstance(a, dict)]
    return Assessment(rec.get("execution_id"), rec.get("record_digest"), exec_outcome,
                      completeness, integrity, repro, indep, overall, rule, reasons,
                      val.to_dict(), evidence)


def allowed_targets(assessed: str) -> set:
    """States a caller may set given the assessed one: the same, or weaker."""
    targets = {assessed, UNVERIFIED}
    if assessed == VERIFIED:
        targets |= {SUPPORTED, INCOMPLETE}
    if assessed == SUPPORTED:
        targets |= {INCOMPLETE}
    return targets


def transition(current: str, target: str, assessment: Assessment) -> str:
    """Move a stored trust state.  Raises TrustViolation on any move above
    what ``assessment`` supports; a downgrade is always allowed."""
    if target not in OVERALL:
        raise TrustViolation(f"unknown state {target!r}")
    if target not in allowed_targets(assessment.overall):
        raise TrustViolation(
            f"{current} -> {target} refused: the evidence supports {assessment.overall} "
            f"({assessment.rule})")
    return target
