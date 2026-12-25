"""The execution record: what ran, on what, with what, and what came out.

A record is a plain JSON object (schema ``ava-evidence/1.0``, spec in
EVIDENCE_MANIFEST_SPEC.md).  This module captures the facts the environment
can observe, serialises them canonically and seals the result with a digest:

* canonical JSON: sorted keys, no insignificant whitespace, UTF-8, no NaN,
  no ``default=str`` -- a value JSON cannot express is an error, not a string
* ``record_digest``: SHA-256 over the canonical bytes of everything else, so
  any edit to a sealed record is detectable
* artifact hashes: SHA-256 of the file bytes, streamed

What is captured is only what was observed.  A field the environment could
not supply is left ``None`` and a ``capture_notes`` entry says why, so
validation can tell *missing* (never observed) from *invalid* (observed but
malformed).  Nothing here reads environment variables wholesale or records a
remote URL with credentials in it.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

SCHEMA = "ava-evidence/1.0"
SUPPORTED_SCHEMAS = frozenset({SCHEMA})

ACTIVITIES = ("simulation", "comparison", "replay", "formal", "report")
ROLES = ("input", "output", "source", "log", "config")

HEX64 = re.compile(r"^[0-9a-f]{64}$")
EXEC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{5,127}$")
_CHUNK = 1 << 20
_GIT_TIMEOUT = 15


class RecordError(ValueError):
    """A record cannot be built or serialised as asked."""


# ── serialisation ────────────────────────────────────────────────────────────

def canonical_json(obj: Any) -> bytes:
    """The one byte form a record is hashed and stored in."""
    try:
        text = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise RecordError(f"not canonical JSON: {exc}") from exc
    return text.encode("utf-8")


def record_digest(record: Dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "record_digest"}
    return hashlib.sha256(canonical_json(body)).hexdigest()


def seal(record: Dict[str, Any]) -> Dict[str, Any]:
    """Normalise list order, then set ``record_digest``.  Returns a new dict."""
    rec = json.loads(canonical_json({k: v for k, v in record.items()
                                     if k != "record_digest"}))
    rec["artifacts"] = sorted(rec.get("artifacts") or [],
                              key=lambda a: (str(a.get("role")), str(a.get("base", "run")),
                                             str(a.get("path"))))
    rec["tools"] = sorted(rec.get("tools") or [], key=lambda t: str(t.get("name")))
    rec["record_digest"] = record_digest(rec)
    return rec


def dumps(record: Dict[str, Any]) -> bytes:
    """Canonical bytes plus a trailing newline: the on-disk form."""
    return canonical_json(record) + b"\n"


# ── hashing ──────────────────────────────────────────────────────────────────

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def config_digest(config: Dict[str, Any]) -> str:
    return sha256_bytes(canonical_json(config))


# ── paths ────────────────────────────────────────────────────────────────────

def safe_relpath(path: str) -> str:
    """Validate an artifact path: relative, POSIX, no ``..``, no drive."""
    if not isinstance(path, str) or not path or "\x00" in path or "\\" in path:
        raise RecordError(f"artifact path must be a non-empty POSIX string: {path!r}")
    p = PurePosixPath(path)
    if p.is_absolute() or re.match(r"^[A-Za-z]:", path) or ".." in p.parts:
        raise RecordError(f"artifact path must be relative and stay inside its base: {path!r}")
    if p.as_posix() != path or path.startswith("./"):
        raise RecordError(f"artifact path must be normalised: {path!r}")
    return path


def resolve_inside(base: Path, rel: str) -> Path:
    """``base/rel`` after resolving symlinks, refused if it leaves ``base``."""
    safe_relpath(rel)
    base_r = Path(base).resolve()
    target = (base_r / rel).resolve()
    if os.path.commonpath([str(base_r), str(target)]) != str(base_r):
        raise RecordError(f"artifact path escapes its base: {rel!r}")
    return target


Bases = Union[Path, str, Dict[str, Path], None]


def base_dirs(bases: Bases) -> Dict[str, Path]:
    """A single directory means the ``run`` base."""
    if bases is None:
        return {}
    if isinstance(bases, dict):
        return {k: Path(v) for k, v in bases.items()}
    return {"run": Path(bases)}


def artifact_key(a: Dict[str, Any]) -> Tuple[str, str]:
    return (str(a.get("base", "run")), str(a.get("path")))


def resolve_artifact(bases: Dict[str, Path], a: Dict[str, Any]) -> Optional[Path]:
    """Where ``a`` lives on this machine, or None if its base was not given."""
    root = bases.get(a.get("base", "run"))
    return None if root is None else resolve_inside(root, a["path"])


# ── capture ──────────────────────────────────────────────────────────────────

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_utc(ts: str) -> datetime:
    if not isinstance(ts, str) or not ts.endswith("Z"):
        raise ValueError(f"not a UTC timestamp: {ts!r}")
    return datetime.fromisoformat(ts[:-1]).replace(tzinfo=timezone.utc)


def new_execution_id() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:16]


def _run(cmd: Sequence[str], cwd: Optional[Path] = None, strip: bool = True) -> Optional[str]:
    try:
        out = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True,
                             timeout=_GIT_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() if strip else out.stdout


def _strip_credentials(url: Optional[str]) -> Optional[str]:
    if not url:
        return url
    return re.sub(r"^(\w+://)[^/@]*@", r"\1", url)


def git_identity(repo: Optional[Path]) -> Dict[str, Any]:
    """Commit, cleanliness and remote of ``repo``; ``None`` where unobservable."""
    ident: Dict[str, Any] = {"repo": None, "commit": None, "dirty": None, "dirty_paths": []}
    notes: List[str] = []
    if repo is None:
        ident["unavailable"] = "no repository given"
        return ident
    if shutil.which("git") is None:
        ident["unavailable"] = "git not installed"
        return ident
    commit = _run(["git", "rev-parse", "HEAD"], cwd=repo)
    if not commit or not re.match(r"^[0-9a-f]{40}([0-9a-f]{24})?$", commit):
        ident["unavailable"] = "not a git work tree"
        return ident
    ident["commit"] = commit
    ident["repo"] = _strip_credentials(_run(["git", "config", "--get", "remote.origin.url"], cwd=repo))
    if ident["repo"] is None:
        notes.append("no remote.origin.url")
    # -z: NUL-separated, no quoting, and the two status columns survive intact
    status = _run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=normal"],
                  cwd=repo, strip=False)
    if status is None:
        notes.append("git status failed")
    else:
        entries, found = status.split("\0"), set()
        i = 0
        while i < len(entries):
            e = entries[i]
            if len(e) > 3:
                found.add(e[3:])
            i += 2 if e[:1] in ("R", "C") else 1   # a rename carries its old path next
        paths = sorted(found)
        ident["dirty"] = bool(paths)
        ident["dirty_paths"] = paths[:200]
    if notes:
        ident["notes"] = notes
    return ident


def tool_version(name: str, args: Sequence[str] = ("--version",),
                 executable: Optional[str] = None) -> Dict[str, Any]:
    """First line of ``<tool> --version``; ``version`` is None if it can't run."""
    exe = executable or shutil.which(name)
    if exe is None:
        return {"name": name, "version": None, "unavailable": "not on PATH"}
    first = (_run([exe, *args]) or "").splitlines()
    if not first:
        return {"name": name, "version": None, "unavailable": "version query failed"}
    return {"name": name, "version": first[0][:200]}


def python_tool() -> Dict[str, Any]:
    return {"name": "python", "version": platform.python_version(),
            "implementation": platform.python_implementation()}


def environment() -> Dict[str, Any]:
    """Platform facts only.  Never environment variables, user or host names."""
    return {"os": platform.system(), "os_release": platform.release(),
            "machine": platform.machine(), "python": platform.python_version()}


BASES = ("run", "repo")


def artifact(base: Path, rel: str, role: str, required: bool = True,
             kind: Optional[str] = None, base_name: str = "run") -> Dict[str, Any]:
    """Describe ``base/rel``.  A missing file is recorded as missing, not skipped.

    ``base_name`` says which root ``rel`` is relative to: ``run`` (the run or
    work directory, the default) or ``repo`` (the source repository).
    """
    if role not in ROLES:
        raise RecordError(f"unknown artifact role {role!r}")
    if base_name not in BASES:
        raise RecordError(f"unknown artifact base {base_name!r}")
    path = resolve_inside(base, rel)
    entry: Dict[str, Any] = {"path": rel, "role": role, "required": bool(required)}
    if base_name != "run":
        entry["base"] = base_name
    if kind:
        entry["kind"] = kind
    if path.is_file():
        entry["sha256"] = sha256_file(path)
        entry["size"] = path.stat().st_size
    else:
        entry["sha256"] = None
        entry["size"] = None
        entry["unavailable"] = "file not found at capture"
    return entry


def new_record(*, activity: str, test_id: str, execution_id: Optional[str] = None,
               campaign_id: Optional[str] = None,
               test_config: Optional[Dict[str, Any]] = None,
               seed: Optional[int] = None,
               producer: str = "ava-evidence") -> Dict[str, Any]:
    """An unsealed record with every section present and nothing claimed."""
    if activity not in ACTIVITIES:
        raise RecordError(f"unknown activity {activity!r}; one of {ACTIVITIES}")
    eid = execution_id or new_execution_id()
    if not EXEC_ID.match(eid):
        raise RecordError(f"execution_id {eid!r} must match {EXEC_ID.pattern}")
    config = dict(test_config or {})
    return {
        "schema": SCHEMA,
        "execution_id": eid,
        "campaign_id": campaign_id,
        "activity": activity,
        "producer": producer,
        "test": {"id": test_id, "config": config, "config_sha256": config_digest(config)},
        "seed": seed,
        "source": {"repo": None, "commit": None, "dirty": None, "dirty_paths": []},
        "tools": [],
        "environment": environment(),
        "artifacts": [],
        "execution": {"command": None, "started_at": None, "ended_at": None,
                      "exit_status": None, "exit_semantics": "posix",
                      "outcome": None, "observed_by": None},
        "claims": [],
        "evidence_refs": [],
        "independent_checks": [],
        "reproduction": {"of": None, "attempts": []},
        "lineage": {},
    }


# AVA's own exit contract (ava_patched.py STATUS_*): 0 completed, 1 failed,
# 3 incomplete.  POSIX: 0 passed, anything else failed.
EXIT_OUTCOME = {
    "ava": {0: "pass", 1: "fail", 3: "incomplete"},
}


def outcome_for(exit_status: Optional[int], semantics: str) -> Optional[str]:
    if exit_status is None:
        return None
    table = EXIT_OUTCOME.get(semantics)
    if table is not None:
        return table.get(exit_status, "error")
    if exit_status < 0:
        return "error"  # killed by a signal (crash, OOM killer, resource limit): no verdict
    return "pass" if exit_status == 0 else "fail"


PYTHON_PLACEHOLDER = "{python}"
REPO_PREFIX = "{repo}/"


def expand_command(command: Sequence[str], repo: Optional[Path] = None) -> List[str]:
    """Placeholders keep a recorded command portable between machines.

    ``{python}``          -> this interpreter (``python`` on Windows, ``python3``
                             on Linux)
    ``{repo}/<relpath>``  -> that file inside the repository given to the run;
                             ``<relpath>`` must pass :func:`safe_relpath`

    The record keeps the command unexpanded.
    """
    out: List[str] = []
    for c in command:
        c = str(c)
        if c == PYTHON_PLACEHOLDER:
            out.append(sys.executable)
        elif c.startswith(REPO_PREFIX):
            if repo is None:
                raise RecordError(f"{c!r} needs a repository")
            out.append(str(resolve_inside(Path(repo), safe_relpath(c[len(REPO_PREFIX):]))))
        else:
            out.append(c)
    return out


def run_and_record(record: Dict[str, Any], command: Sequence[str], workdir: Path,
                   *, inputs: Iterable[str] = (), outputs: Iterable[str] = (),
                   sources: Iterable[str] = (), repo: Optional[Path] = None,
                   repo_sources: Iterable[str] = (), repo_inputs: Iterable[str] = (),
                   tools: Iterable[Dict[str, Any]] = (), timeout: Optional[float] = None,
                   exit_semantics: str = "posix",
                   isolation: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Execute ``command`` in ``workdir`` and seal what was observed.

    The outcome comes from the process exit status this function saw, never
    from anything the command printed.  stdout and stderr are kept as log
    artifacts.  ``command`` is a list; no shell is involved.

    ``isolation`` (optional) runs the command with an allow-listed environment
    (``safe_env``) and, on POSIX, resource limits: ``cpu_s``, ``memory_mb``,
    ``file_mb``.  What was applied is recorded in ``execution.isolation``.  On its own
    that is process hygiene, not a sandbox.  ``isolation["sandbox"]`` adds one
    (``sandbox.py``): ``"bwrap"`` runs the command under bubblewrap (no network, one
    writable directory, the work dir; no home), and **refuses** to run it when no
    usable bwrap is here: the record then has no exit status and an error starting
    ``tool unavailable``.  ``"unsafe-no-sandbox"`` runs it without one and records
    ``unsafe_no_sandbox``.  Without ``isolation`` the command inherits the caller's
    environment, as before.
    """
    workdir = Path(workdir)
    rec = dict(record)
    rec["source"] = git_identity(repo)
    rec["tools"] = [python_tool(), *tools]
    rec["artifacts"] = [artifact(workdir, p, "input") for p in inputs]
    rec["artifacts"] += [artifact(workdir, p, "source") for p in sources]
    if repo is not None:
        rec["artifacts"] += [artifact(Path(repo), p, "source", base_name="repo")
                             for p in repo_sources]
        rec["artifacts"] += [artifact(Path(repo), p, "input", base_name="repo")
                             for p in repo_inputs]
    elif list(repo_inputs) or list(repo_sources):
        raise RecordError("repo_inputs / repo_sources need repo")
    argv = expand_command(command, repo)     # bad placeholders fail before anything runs
    started = utc_now()
    t0 = time.monotonic()
    exit_status: Optional[int]
    run_kw: Dict[str, Any] = {}
    iso_rec: Optional[Dict[str, Any]] = None
    if isolation is not None:
        run_kw["env"] = safe_env(isolation.get("env_allow"))
        limits = {k: isolation[k] for k in ("cpu_s", "memory_mb", "file_mb") if isolation.get(k)}
        applied = bool(limits) and os.name == "posix"
        if applied:
            run_kw["preexec_fn"] = _limiter(limits)
        iso_rec = {"env": "allow-list", "env_names": sorted(run_kw["env"]),
                   "limits": limits if applied else {}, "limits_requested": limits,
                   "sandbox": False, "network": "not restricted", "filesystem": "not restricted"}
    refused: Optional[str] = None
    mode = (isolation or {}).get("sandbox")
    if mode is not None:
        from . import sandbox as SBX
        if mode not in SBX.MODES:
            raise RecordError(f"unknown sandbox mode {mode!r}; one of {SBX.MODES}")
        if mode == SBX.UNSAFE:
            iso_rec["unsafe_no_sandbox"] = True
        else:
            p = SBX.probe()
            if not p["usable"]:
                refused = (f"tool unavailable: no usable sandbox ({p['reason']}); nothing was run. "
                           f"Pass --unsafe-no-sandbox to run without one")
                iso_rec.update(refused=True, sandbox_reason=p["reason"])
            else:
                argv, binds = SBX.wrap(argv, workdir=workdir, read_only=[repo] if repo is not None else [],
                                       tools=[t["name"] for t in tools if t.get("name")])
                iso_rec.update(binds, filesystem="read-only except the work dir")
    logs = Path(workdir) / ".evidence_logs" / rec["execution_id"]
    logs.mkdir(parents=True, exist_ok=True)
    # The child writes its output straight to the log files: nothing is held in memory here, and
    # under ``isolation`` RLIMIT_FSIZE bounds the logs too.  On POSIX the child leads its own
    # process group, so a timeout kills everything it started (a simulator under a driver
    # script), not only the direct child.
    if os.name == "posix":
        run_kw["start_new_session"] = True
    with open(logs / "stdout.txt", "wb") as fo, open(logs / "stderr.txt", "wb") as fe:
        if refused:
            fe.write(refused.encode())
            exit_status, why = None, refused
        else:
            exit_status, why = _run_logged(argv, workdir, fo, fe, timeout, run_kw)
    ended = utc_now()
    for name in ("stdout.txt", "stderr.txt"):
        rel = (Path(".evidence_logs") / rec["execution_id"] / name).as_posix()
        rec["artifacts"].append(artifact(workdir, rel, "log", required=False))
    rec["artifacts"] += [artifact(workdir, p, "output") for p in outputs]
    rec["execution"] = {
        "command": list(command), "started_at": started, "ended_at": ended,
        "duration_s": round(time.monotonic() - t0, 6),
        "exit_status": exit_status, "exit_semantics": exit_semantics,
        "outcome": outcome_for(exit_status, exit_semantics) if why is None else "error",
        "observed_by": "process_exit" if why is None else "engine_error",
    }
    if why:
        rec["execution"]["error"] = why
    if iso_rec is not None:
        rec["execution"]["isolation"] = iso_rec
        if exit_status is not None and exit_status < 0 and iso_rec["limits"]:
            rec["execution"]["signal"] = -exit_status  # e.g. SIGXCPU or SIGKILL from a limit
    return seal(rec)


def _run_logged(argv, workdir, fo, fe, timeout, run_kw):
    """Start ``argv`` with its output going to ``fo``/``fe``; ``(exit status, error or None)``."""
    try:
        proc = subprocess.Popen(argv, cwd=workdir, stdout=fo, stderr=fe, **run_kw)
    except OSError as exc:
        fe.write(str(exc).encode())
        return None, "could not start"
    try:
        return proc.wait(timeout=timeout), None
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        return None, "timeout"
    except BaseException:
        _kill_tree(proc)
        raise


def _kill_tree(proc: "subprocess.Popen") -> None:
    """Kill ``proc`` and, on POSIX, its whole process group; then reap it."""
    if os.name == "posix":
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


SAFE_ENV_NAMES = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
                  "VERILATOR_ROOT", "RISCV", "SPIKE", "PYTHONHASHSEED")


def safe_env(extra: Optional[Iterable[str]] = None) -> Dict[str, str]:
    """The environment a recorded command gets under ``isolation``: tool paths and locale only.

    Tokens, cloud credentials and anything else in the caller's environment are left out;
    ``extra`` adds named variables the caller has decided are safe to pass."""
    names = set(SAFE_ENV_NAMES) | set(extra or ())
    env = {k: v for k, v in os.environ.items() if k in names}
    env.setdefault("PATH", os.defpath)
    return env


def _limiter(limits: Dict[str, Any]):
    def apply() -> None:  # runs in the child between fork and exec (POSIX only)
        import resource
        if limits.get("cpu_s"):
            n = int(limits["cpu_s"])
            resource.setrlimit(resource.RLIMIT_CPU, (n, n + 1))
        if limits.get("memory_mb"):
            n = int(limits["memory_mb"]) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (n, n))
        if limits.get("file_mb"):
            n = int(limits["file_mb"]) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (n, n))
    return apply


def add_claim(record: Dict[str, Any], result: str, by: str, kind: str = "declared",
              note: str = "") -> Dict[str, Any]:
    """Attach a result claim (a label, not evidence) and reseal."""
    rec = dict(record)
    rec["claims"] = [*rec.get("claims", []),
                     {"result": result, "by": by, "kind": kind, "note": note}]
    return seal(rec)
