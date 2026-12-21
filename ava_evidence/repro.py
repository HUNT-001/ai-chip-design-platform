"""Reproducibility: packages, attempts, and what an attempt proves.

Status of an original record, derived, never declared:

    NOT_VERIFIED  not enough recorded to re-run it (see readiness())
    READY         everything needed to re-run it is recorded and hashed
    ATTEMPTED     a reproduction record exists but is not a valid attempt
                  (incomplete, or ran on different source, seed, config,
                  inputs or tool versions)
    SUCCEEDED     a valid attempt by a different execution observed the same
                  outcome and byte-identical outputs
    FAILED        a valid attempt observed a different outcome or output

The only way to SUCCEEDED is an attempt record in the store; metadata alone
never makes a run reproducible.  Any valid attempt that disagrees makes the
status FAILED, even if another agreed: a run that reproduces only sometimes
is not reproducible.

A package holds the original record, copies of its inputs and sources, the
expected output hashes, and two thin launchers (bash for Linux/WSL,
PowerShell for Windows) around ``python -m ava_evidence reproduce``.  The
command it runs comes from the record, so a package is code: run only
packages you or your own tooling produced.  ``reproduce`` will not execute
without ``confirm=True`` (``--yes`` on the command line).
"""
from __future__ import annotations

import json
import shlex
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import manifest as m
from . import validate as v

PACKAGE_SCHEMA = "ava-evidence-repro/1.0"
STATUSES = ("NOT_VERIFIED", "READY", "ATTEMPTED", "SUCCEEDED", "FAILED")


def readiness(record: Dict[str, Any]) -> List[str]:
    """What stops ``record`` from being re-run.  Empty means READY."""
    gaps: List[str] = []
    val = v.validate(record)
    if val.state != v.COMPLETE:
        gaps.append(f"record is {val.state}")
    ex = record.get("execution") or {}
    cmd = ex.get("command")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) for c in cmd):
        gaps.append("no recorded command")
    src = record.get("source") or {}
    if not src.get("commit"):
        gaps.append("no source commit")
    if src.get("dirty") is not False:
        gaps.append("source tree was dirty or its state is unknown")
    for t in record.get("tools") or []:
        if not t.get("version"):
            gaps.append(f"no version for tool {t.get('name')}")
    for a in record.get("artifacts") or []:
        if a.get("role") in ("input", "source", "config") and not a.get("sha256"):
            gaps.append(f"input {a.get('path')} has no hash")
    return gaps


def _hashes(rec: Dict[str, Any], roles: Tuple[str, ...]) -> Dict[str, Optional[str]]:
    return {":".join(m.artifact_key(a)): a.get("sha256") for a in rec.get("artifacts") or []
            if a.get("role") in roles}


def _tools(rec: Dict[str, Any]) -> Dict[str, Optional[str]]:
    return {t.get("name"): t.get("version") for t in rec.get("tools") or []}


def compare_attempt(original: Dict[str, Any], attempt: Dict[str, Any]) -> Tuple[str, List[str]]:
    """``("match"|"mismatch"|"not_valid", reasons)`` for one attempt record."""
    reasons: List[str] = []
    if attempt.get("execution_id") == original.get("execution_id"):
        return "not_valid", ["an attempt must be a different execution"]
    rep = attempt.get("reproduction") or {}
    if rep.get("of") != original.get("execution_id") or \
            rep.get("of_digest") != original.get("record_digest"):
        return "not_valid", ["attempt does not cite this exact record"]
    val = v.validate(attempt)
    if val.state != v.COMPLETE:
        return "not_valid", [f"attempt record is {val.state}"]
    same = [("activity",), ("test", "id"), ("test", "config_sha256"), ("seed",),
            ("source", "commit")]
    for keys in same:
        a, b = original, attempt
        for k in keys:
            a, b = (a or {}).get(k), (b or {}).get(k)
        if a != b:
            reasons.append(f"{'.'.join(keys)} differs ({a!r} vs {b!r})")
    if (attempt.get("source") or {}).get("dirty") is not False:
        reasons.append("attempt ran on a dirty or unknown tree")
    if _hashes(original, ("input", "source", "config")) != _hashes(attempt, ("input", "source", "config")):
        reasons.append("inputs or sources differ")
    if _tools(original) != _tools(attempt):
        reasons.append("tool versions differ")
    if reasons:
        return "not_valid", reasons
    o_ex, a_ex = original.get("execution") or {}, attempt.get("execution") or {}
    if o_ex.get("outcome") != a_ex.get("outcome"):
        return "mismatch", [f"outcome {o_ex.get('outcome')!r} vs {a_ex.get('outcome')!r}"]
    skip = set((original.get("test") or {}).get("config", {}).get("nondeterministic_outputs", []))
    want = {p: h for p, h in _hashes(original, ("output",)).items()
            if p.split(":", 1)[1] not in skip}
    got = _hashes(attempt, ("output",))
    diff = sorted(p for p in want if got.get(p) != want[p])
    if diff:
        return "mismatch", [f"output differs: {p}" for p in diff]
    return "match", []


def reproduction_status(record: Dict[str, Any], store=None, base_dir: Optional[Path] = None) -> str:
    attempts = store.reproductions_of(record.get("execution_id")) if store is not None and \
        hasattr(store, "reproductions_of") else []
    if attempts:
        results = [compare_attempt(record, a)[0] for a in attempts]
        if "mismatch" in results:
            return "FAILED"
        if "match" in results:
            return "SUCCEEDED"
        return "ATTEMPTED"
    return "READY" if not readiness(record) else "NOT_VERIFIED"


# ── packages ─────────────────────────────────────────────────────────────────

_SH = """#!/usr/bin/env bash
# Re-run execution {eid} from this package (Linux or WSL).
# Usage: ./reproduce.sh /path/to/ai-chip-design-platform [workdir]
# The command below comes from the recorded run; read package.json first.
set -euo pipefail
here="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
repo="${{1:?give the repository path (checked out at {commit_short})}}"
work="${{2:-$here/attempt}}"
cd "$repo"
exec python3 -m ava_evidence reproduce "$here" --repo "$repo" --workdir "$work" --yes
"""

_PS1 = """# Re-run execution {eid} from this package (Windows PowerShell).
# Usage: .\\reproduce.ps1 -Repo C:\\path\\to\\ai-chip-design-platform [-Work C:\\path\\to\\attempt]
# The command comes from the recorded run; read package.json first.
param([Parameter(Mandatory=$true)][string]$Repo, [string]$Work = "")
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Work) {{ $Work = Join-Path $here "attempt" }}
Set-Location $Repo
python -m ava_evidence reproduce $here --repo $Repo --workdir $Work --yes
exit $LASTEXITCODE
"""


def build_package(record: Dict[str, Any], base_dir: m.Bases, out_dir: Path) -> Dict[str, Any]:
    """Write a reproducibility package; status READY only if nothing is missing.

    Run-directory inputs are copied into ``inputs/``.  Repository sources are
    not copied: the attempt re-hashes them in the checkout at source.commit."""
    bases = m.base_dirs(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise m.RecordError(f"package directory {out_dir} is not empty")
    gaps = readiness(record)
    copied, missing = [], []
    for a in record.get("artifacts") or []:
        if a.get("role") not in ("input", "source", "config"):
            continue
        rel, h = a.get("path"), a.get("sha256")
        if a.get("base", "run") != "run":
            continue
        try:
            src = m.resolve_artifact(bases, a)
        except m.RecordError:
            missing.append(f"{rel}: unsafe path")
            continue
        if not h or src is None or not src.is_file() or m.sha256_file(src) != h:
            missing.append(f"{rel}: absent or changed since the run")
            continue
        dst = m.resolve_inside(out_dir / "inputs", rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        shutil.copymode(src, dst)  # keep the execute bit of a built binary
        copied.append(rel)
    gaps += missing
    ex = record.get("execution") or {}
    pkg = {
        "package_schema": PACKAGE_SCHEMA,
        "of": record.get("execution_id"),
        "of_digest": record.get("record_digest"),
        "status": "READY" if not gaps else "NOT_VERIFIED",
        "gaps": gaps,
        "activity": record.get("activity"),
        "test": record.get("test"),
        "seed": record.get("seed"),
        "source": {k: (record.get("source") or {}).get(k) for k in ("repo", "commit", "dirty")},
        "tools": record.get("tools"),
        "command": ex.get("command"),
        "exit_semantics": ex.get("exit_semantics", "posix"),
        "inputs": copied,
        "expected": {"outcome": ex.get("outcome"),
                     "outputs": {p: h for p, h in _hashes(record, ("output",)).items()}},
        "instructions": [
            "Check out the repository at source.commit with a clean working tree.",
            "Install the tools at the listed versions.",
            "Linux/WSL: ./reproduce.sh <repo>;  Windows: .\\reproduce.ps1 -Repo <repo>",
            "The attempt writes attempt_record.json; import it with "
            "'python -m ava_evidence store-put' and re-assess the original.",
        ],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "record.json").write_bytes(m.dumps(record))
    (out_dir / "package.json").write_text(json.dumps(pkg, indent=2, sort_keys=True) + "\n",
                                          encoding="utf-8")
    commit = pkg["source"]["commit"] or "unknown"
    fmt = {"eid": pkg["of"], "commit_short": commit[:12]}
    (out_dir / "reproduce.sh").write_text(_SH.format(**fmt), encoding="utf-8", newline="\n")
    (out_dir / "reproduce.sh").chmod(0o755)
    (out_dir / "reproduce.ps1").write_text(_PS1.format(**fmt), encoding="utf-8", newline="\r\n")
    return pkg


def recorded_isolation(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The isolation the original run had, so the attempt sees the same environment names and limits.

    Without it an attempt inherits the caller's whole environment, which can change what a tool
    does (cocotb refuses to run when PYTEST_CURRENT_TEST is set, for one)."""
    iso = (record.get("execution") or {}).get("isolation")
    if not isinstance(iso, dict):
        return None
    out: Dict[str, Any] = {"env_allow": [n for n in iso.get("env_names") or [] if isinstance(n, str)]}
    for k, v in (iso.get("limits_requested") or iso.get("limits") or {}).items():
        if k in ("cpu_s", "memory_mb", "file_mb") and isinstance(v, int) and not isinstance(v, bool):
            out[k] = v
    return out


def reproduce(package_dir: Path, workdir: Path, repo: Optional[Path] = None,
              store=None, confirm: bool = False, timeout: Optional[float] = None) -> Dict[str, Any]:
    """Re-run a package's command and record the attempt.

    Refuses (no execution) if the package or record fails its own checks, the
    repository is at another commit or dirty, or ``confirm`` is False.
    """
    package_dir, workdir = Path(package_dir), Path(workdir)
    pkg = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
    original = json.loads((package_dir / "record.json").read_text(encoding="utf-8"))
    result: Dict[str, Any] = {"of": original.get("execution_id"), "ran": False}
    if pkg.get("package_schema") != PACKAGE_SCHEMA:
        return {**result, "refused": f"unknown package schema {pkg.get('package_schema')!r}"}
    if original.get("record_digest") != m.record_digest(original) or \
            pkg.get("of_digest") != original.get("record_digest"):
        return {**result, "refused": "record.json was altered"}
    cmd = (original.get("execution") or {}).get("command")
    if not isinstance(cmd, list) or not cmd:
        return {**result, "refused": "no recorded command"}
    if repo is not None:
        ident = m.git_identity(repo)
        if ident.get("commit") != (original.get("source") or {}).get("commit"):
            return {**result, "refused": f"repository is at {ident.get('commit')}, "
                                         f"the run used {(original.get('source') or {}).get('commit')}"}
        if ident.get("dirty") is not False:
            return {**result, "refused": "repository working tree is not clean"}
    if not confirm:
        return {**result, "refused": "not confirmed; the command is "
                                     + " ".join(shlex.quote(c) for c in cmd)}
    if workdir.exists() and any(workdir.iterdir()):
        return {**result, "refused": f"workdir {workdir} is not empty"}
    want = {a.get("path"): a.get("sha256") for a in original.get("artifacts") or []
            if a.get("base", "run") == "run"}
    for rel in pkg.get("inputs") or []:
        src = m.resolve_inside(package_dir / "inputs", rel)
        if not src.is_file() or m.sha256_file(src) != want.get(rel):
            return {**result, "refused": f"package input {rel} is missing or changed"}
    workdir.mkdir(parents=True, exist_ok=True)
    for rel in pkg.get("inputs") or []:
        src = m.resolve_inside(package_dir / "inputs", rel)
        dst = m.resolve_inside(workdir, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        shutil.copymode(src, dst)  # keep the execute bit of a built binary
    roles = {a.get("path"): a.get("role") for a in original.get("artifacts") or []
             if a.get("base", "run") == "run"}
    repo_roles = {a.get("path"): a.get("role") for a in original.get("artifacts") or []
                  if a.get("base") == "repo"}
    repo_sources = [p for p, r in repo_roles.items() if r != "input"]
    repo_inputs = [p for p, r in repo_roles.items() if r == "input"]
    if (repo_roles or any(str(c).startswith(m.REPO_PREFIX) for c in cmd)) and repo is None:
        return {**result, "refused": "the run cites repository files; give --repo"}
    test = original.get("test") or {}
    attempt = m.new_record(activity=original["activity"], test_id=test.get("id"),
                           campaign_id=original.get("campaign_id"),
                           test_config=test.get("config"), seed=original.get("seed"),
                           producer=original.get("producer", "ava-evidence"))
    tools = [m.tool_version(t["name"], t.get("version_args", ("--version",)))
             for t in original.get("tools") or [] if t.get("name") != "python"]
    attempt = m.run_and_record(
        attempt, cmd, workdir,
        inputs=[p for p, r in roles.items() if r == "input"],
        sources=[p for p, r in roles.items() if r == "source"],
        outputs=[p for p, r in roles.items() if r == "output"],
        repo=repo, repo_sources=repo_sources, repo_inputs=repo_inputs,
        tools=tools, timeout=timeout,
        exit_semantics=pkg.get("exit_semantics", "posix"),
        isolation=recorded_isolation(original))
    attempt["reproduction"] = {"of": original["execution_id"],
                               "of_digest": original["record_digest"]}
    if repo is None:
        attempt["source"] = dict(original.get("source") or {})
        attempt["source"]["dirty"] = None
        attempt["source"]["unavailable"] = "repository not given; source not re-checked"
    attempt = m.seal(attempt)
    (workdir / "attempt_record.json").write_bytes(m.dumps(attempt))
    verdict, reasons = compare_attempt(original, attempt)
    if store is not None:
        store.put(original)
        store.put(attempt)
    return {**result, "ran": True, "attempt": attempt["execution_id"],
            "comparison": verdict, "reasons": reasons}
