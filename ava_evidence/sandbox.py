"""Run a recorded tool command inside a bubblewrap sandbox, or say why it cannot be.

    p = probe()                         # {"usable": bool, "path", "version", "reason"}
    argv, binds = wrap(argv, workdir=w, read_only=[repo], tools=["yosys"])

The sandbox (``bwrap``, Linux and WSL only) gives the command:

* no network: a fresh network namespace with nothing in it, so not even the
  host's loopback services are reachable;
* a read-only view of the system (``/usr``, ``/etc`` and the ``/bin``-style links),
  of the inputs it was given (the repository, the Python running AVA) and of each
  tool's install prefix (``<prefix>/bin/<tool>`` binds ``<prefix>``);
* exactly one writable directory, the run's work directory;
* a private ``/tmp`` and ``/dev``, its own ``/proc``, and **no home directory**:
  ``/home`` and ``/root`` are not mounted unless a tool prefix lies under them, and
  then only that prefix, read-only.

``probe`` runs bwrap with the same flags on a do-nothing command, so a bwrap that is
installed but cannot create namespaces (an AppArmor-restricted kernel, a container
without user namespaces) is reported as unusable, not as present.  Set
``AVA_BWRAP`` to use a bwrap that is not on PATH.

Callers that cannot get a usable sandbox must refuse to run unless the user asked
for ``--unsafe-no-sandbox``, and record that choice (``manifest.run_and_record``).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

BWRAP = "bwrap"                       # sandbox mode: required, refuse without it
UNSAFE = "unsafe-no-sandbox"          # sandbox mode: the user chose to run without one
MODES = (BWRAP, UNSAFE)
SYSTEM_RO = ("/usr", "/etc")
SYSTEM_LINKS = ("/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32")

_probe_cache: Dict[str, Dict[str, Any]] = {}


def bwrap_path() -> Optional[str]:
    p = os.environ.get("AVA_BWRAP")
    if p:
        return p if os.path.isfile(p) and os.access(p, os.X_OK) else None
    return shutil.which("bwrap")


def _system_args() -> List[str]:
    args: List[str] = []
    for d in SYSTEM_RO:
        if os.path.isdir(d):
            args += ["--ro-bind", d, d]
    for d in SYSTEM_LINKS:
        if os.path.islink(d):
            args += ["--symlink", os.readlink(d), d]
        elif os.path.isdir(d):
            args += ["--ro-bind", d, d]
    return args + ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]


def _base(exe: str) -> List[str]:
    return [exe, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", *_system_args()]


def probe() -> Dict[str, Any]:
    """Is there a bwrap here that can actually build this sandbox?  Cached per bwrap path."""
    if not sys.platform.startswith("linux"):
        return {"usable": False, "path": None, "version": None, "reason": f"bubblewrap needs Linux, this is {sys.platform}"}
    exe = bwrap_path()
    if exe is None:
        return {"usable": False, "path": None, "version": None,
                "reason": "bwrap not found (install bubblewrap, or set AVA_BWRAP)"}
    if exe in _probe_cache:
        return _probe_cache[exe]
    ver = None
    try:
        v = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
        ver = (v.stdout or v.stderr).strip().splitlines()[0] if (v.stdout or v.stderr).strip() else None
        py = _prefixes([sys.executable])
        cmd = _base(exe) + [a for d in py for a in ("--ro-bind", d, d)] + ["--", sys.executable, "-c", "pass"]
        t = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        out = {"usable": t.returncode == 0, "path": exe, "version": ver,
               "reason": None if t.returncode == 0 else f"bwrap cannot build the sandbox here: {t.stderr.strip()[-300:]}"}
    except (OSError, subprocess.SubprocessError) as exc:
        out = {"usable": False, "path": exe, "version": ver, "reason": f"bwrap did not run: {exc}"}
    _probe_cache[exe] = out
    return out


def _covered(p: str) -> bool:
    return any(p == d or p.startswith(d.rstrip("/") + "/") for d in SYSTEM_RO + SYSTEM_LINKS)


def _prefixes(executables: Iterable[str]) -> List[str]:
    """The install prefix of each executable that the system binds do not already cover:
    ``<prefix>/bin/<exe>`` gives ``<prefix>``; the Python running AVA adds ``sys.prefix``
    and ``sys.base_prefix`` (a virtual environment and the Python it was made from)."""
    out = []
    for e in executables:
        path = shutil.which(e) if not os.path.isabs(e) else e
        if not path:
            continue
        for p in {os.path.realpath(path), os.path.abspath(path)}:
            d = os.path.dirname(p)
            pre = os.path.dirname(d) if os.path.basename(d) == "bin" else d
            if not _covered(pre):
                out.append(pre)
    if any(os.path.realpath(e) == os.path.realpath(sys.executable) for e in executables if os.path.exists(e)):
        out += [p for p in (sys.prefix, sys.base_prefix) if not _covered(p)]
    return sorted(set(out))


def wrap(argv: Sequence[str], *, workdir: Path, read_only: Iterable[Path] = (),
         tools: Iterable[str] = (), chdir: Optional[Path] = None) -> Tuple[List[str], Dict[str, Any]]:
    """``argv`` under bwrap, and what the sandbox exposes (recorded in the evidence).

    ``workdir`` is the one writable directory; the command starts in ``chdir`` (default
    ``workdir``), which must be ``workdir`` or inside one of ``read_only``."""
    p = probe()
    if not p["usable"]:
        raise RuntimeError(p["reason"])
    work = os.path.realpath(workdir)
    ro = sorted(({os.path.realpath(r) for r in read_only if r is not None and os.path.exists(r)}
                 | set(_prefixes([sys.executable, *tools, argv[0]]))) - {work})
    args = _base(p["path"])
    for r in ro:
        args += ["--ro-bind", r, r]
    # bound last, so the work dir is writable even when it lies inside a read-only input
    start = os.path.realpath(chdir) if chdir is not None else work
    if not any(start == d or start.startswith(d.rstrip("/") + "/") for d in [work, *ro]):
        raise ValueError(f"{start} is not inside the sandbox")
    args += ["--bind", work, work, "--chdir", start, "--setenv", "HOME", work, "--"]
    return args + list(argv), {"sandbox": "bwrap", "bwrap": p["path"], "bwrap_version": p["version"],
                               "network": "none (empty network namespace)",
                               "read_only": [*SYSTEM_RO, *ro], "writable": [work],
                               "home": "not mounted", "tmp": "private tmpfs"}
