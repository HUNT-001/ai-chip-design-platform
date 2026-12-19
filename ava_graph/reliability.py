"""Shared reliability helpers: failure classes, atomic writes, file locks, structured events.

Failure classes (``CLASSES``) keep different failures apart, so an outage is never
reported as a test failure and an analysis bug is never reported as bad evidence:

    component_unavailable        a tool, service or file the step needs is not there
    execution_failure            the step ran and ended without a verdict (timeout, crash)
    infrastructure_failure       the platform itself broke (scheduler, storage, worker)
    evidence_collection_failure  the run happened but its record or artifacts were not captured
    evidence_validation_failure  a record was captured but does not validate
    analysis_failure             a query or engine over valid evidence raised
    presentation_failure         building a panel or report from a valid result failed

A test that ran and failed is *not* a failure here: that is a verdict.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import socket
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

CLASSES = ("component_unavailable", "execution_failure", "infrastructure_failure",
           "evidence_collection_failure", "evidence_validation_failure", "analysis_failure",
           "presentation_failure")

LOG = logging.getLogger("ava.events")


class ComponentUnavailable(RuntimeError):
    """Raise when an optional or required component (tool, service, store) is missing."""


class EvidenceCollectionError(RuntimeError):
    """Raise when a run happened but its record or artifacts could not be captured."""


def classify(exc: Optional[BaseException] = None, *, stage: str = "execution",
             outcome: Optional[str] = None, why: Optional[str] = None) -> Optional[str]:
    """Map an exception or a recorded non-verdict to one failure class (``None`` for a verdict)."""
    if exc is None:
        if outcome in ("pass", "fail"):
            return None
        if why == "could not start":
            return "component_unavailable"
        return "execution_failure"
    if isinstance(exc, ComponentUnavailable):
        return "component_unavailable"
    if isinstance(exc, EvidenceCollectionError):
        return "evidence_collection_failure"
    if isinstance(exc, (FileNotFoundError, ConnectionError)) and stage == "execution":
        return "component_unavailable"
    if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)):
        return "execution_failure"
    return {"analysis": "analysis_failure", "presentation": "presentation_failure",
            "validation": "evidence_validation_failure"}.get(stage, "infrastructure_failure")


def new_id(prefix: str = "req") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` so a reader sees either the old file or the whole new one, never a part."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":  # pragma: no cover - Windows has no signal 0
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True)
        return str(pid) in out.stdout
    try:
        os.kill(pid, 0)
    except OSError as e:
        return e.errno == errno.EPERM
    return True


class LockHeld(RuntimeError):
    pass


class FileLock:
    """An exclusive lock file (``O_CREAT | O_EXCL``) that names its holder.

    The lock is *stale* when its holder is a process on this host that is no longer
    alive, or when its heartbeat (the file's mtime) is older than ``stale_after_s``.
    A stale lock is never broken silently: ``acquire(break_stale=True)`` replaces it
    and returns the old holder so the caller can record that it did."""

    def __init__(self, path: Path, stale_after_s: float = 300.0):
        self.path = Path(path)
        self.stale_after_s = stale_after_s
        self.held = False

    def holder(self) -> Optional[Dict[str, Any]]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            info = json.loads(raw)
        except ValueError:
            info = {"unreadable": raw[:80]}
        try:
            info["heartbeat_age_s"] = round(time.time() - self.path.stat().st_mtime, 3)
        except FileNotFoundError:
            return None
        return info

    def is_stale(self, info: Optional[Dict[str, Any]] = None) -> bool:
        info = info if info is not None else self.holder()
        if info is None:
            return False
        if info.get("host") == socket.gethostname() and isinstance(info.get("pid"), int):
            if not pid_alive(info["pid"]):
                return True
        return info.get("heartbeat_age_s", 0) > self.stale_after_s

    def acquire(self, owner: str, break_stale: bool = False) -> Optional[Dict[str, Any]]:
        old = None
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                info = self.holder()
                if info is None:
                    continue
                if break_stale and self.is_stale(info):
                    old = info
                    self.path.unlink(missing_ok=True)
                    continue
                raise LockHeld(f"{self.path.name} is held by {info.get('owner')} (pid {info.get('pid')}, "
                               f"heartbeat {info.get('heartbeat_age_s')} s ago)")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"owner": owner, "pid": os.getpid(), "host": socket.gethostname(),
                           "acquired_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, fh)
            self.held = True
            return old
        raise LockHeld(f"{self.path.name} could not be acquired")

    def heartbeat(self) -> None:
        if self.held:
            try:
                os.utime(self.path, None)
            except FileNotFoundError:
                pass

    def release(self) -> None:
        if self.held:
            self.path.unlink(missing_ok=True)
            self.held = False


def event(component: str, operation: str, status: str, *, correlation_id: Optional[str] = None,
          duration_s: Optional[float] = None, error_class: Optional[str] = None, **ids: Any) -> Dict[str, Any]:
    """Emit one structured event on the ``ava.events`` logger and return it.

    Only identifiers, counts and classes go in an event: never record bodies, RTL text,
    tokens or artifact contents."""
    ev = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "component": component,
          "operation": operation, "status": status, "correlation_id": correlation_id,
          "duration_s": None if duration_s is None else round(duration_s, 4), "error_class": error_class}
    for k, v in ids.items():
        if v is None or isinstance(v, (str, int, float, bool)) or (
                isinstance(v, (list, tuple)) and all(isinstance(x, (str, int)) for x in v)):
            ev[k] = list(v)[:20] if isinstance(v, (list, tuple)) else v
    LOG.info(json.dumps(ev, sort_keys=True, default=str))
    return ev
