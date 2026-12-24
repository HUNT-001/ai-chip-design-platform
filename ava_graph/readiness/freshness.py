"""Evidence identity against the checkout being assessed, and selective invalidation.

An execution's evidence applies to the target only if every repository file the
execution's sealed record read still has the recorded sha256 in the target
checkout.  A file the execution did not read cannot invalidate it, so a change to
``mc_fifo.sv`` leaves the ALU simulation's evidence fresh.

States (``STATES``):

    FRESH              every read file matches; tool versions match where the policy asks
    STALE_RTL          a design file it read changed
    STALE_TESTBENCH    a testbench, formal harness or driver it read changed (formal
                       assumptions and constraints live in the harness, so a constraint
                       change lands here)
    STALE_TOOL         the policy requires the same tool version and it differs
    MISSING_SOURCE     a file it read is gone from the checkout
    NO_SOURCE_RECORD   the record lists no repository sources, so freshness cannot be shown

Stale evidence is kept and shown; it never counts toward a verdict on the target.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from ava_evidence import manifest as M

STATES = ("FRESH", "STALE_RTL", "STALE_TESTBENCH", "STALE_TOOL", "MISSING_SOURCE", "NO_SOURCE_RECORD")
SCHEMA = "ava-readiness-freshness/1.0"


def file_hashes(repo: Path, paths: Iterable[str]) -> Dict[str, Optional[str]]:
    out = {}
    for p in sorted(set(paths)):
        f = Path(repo) / p
        out[p] = M.sha256_file(f) if f.is_file() else None
    return out


def target_identity(repo: Path, design_files: List[str]) -> Dict[str, Any]:
    """Commit, dirty state and design file hashes of the checkout being assessed."""
    def git(*a: str) -> Optional[str]:
        try:
            p = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        return p.stdout.strip() if p.returncode == 0 else None
    commit = git("rev-parse", "HEAD")
    st = git("status", "--porcelain", "--", *design_files)
    return {"commit": commit, "dirty_design_files": None if st is None else bool(st),
            "dirty_paths": sorted(l[3:] for l in (st or "").splitlines() if l.strip()),
            "design_sources": file_hashes(repo, design_files)}


def check(idx: Dict[str, Any], repo: Path, design_files: List[str], *, require_same_tools: bool = False,
          probe: Optional[Callable[[str], Dict[str, Any]]] = None) -> Dict[str, Dict[str, Any]]:
    """execution id -> {state, changed, missing, tool_differences}."""
    paths = {p for ex in idx["executions"].values() for p in ex["sources"]}
    now = file_hashes(repo, paths)
    design = set(design_files)
    tools_now: Dict[str, Optional[str]] = {}
    out: Dict[str, Dict[str, Any]] = {}
    for eid, ex in sorted(idx["executions"].items()):
        src = ex["sources"]
        changed = sorted(p for p, h in src.items() if now.get(p) is not None and now[p] != h)
        missing = sorted(p for p in src if now.get(p) is None)
        tdiff = []
        if require_same_tools and probe is not None:
            for t, v in sorted(ex["tools"].items()):
                if t not in tools_now:
                    tools_now[t] = (probe(t) or {}).get("version")
                if tools_now[t] is not None and v is not None and tools_now[t] != v:
                    tdiff.append({"tool": t, "recorded": v, "now": tools_now[t]})
        if not src:
            st = "NO_SOURCE_RECORD"
        elif missing:
            st = "MISSING_SOURCE"
        elif any(p in design for p in changed):
            st = "STALE_RTL"
        elif changed:
            st = "STALE_TESTBENCH"
        elif tdiff:
            st = "STALE_TOOL"
        else:
            st = "FRESH"
        out[eid] = {"state": st, "changed": changed, "missing": missing, "tool_differences": tdiff,
                    "recorded_revision": ex["revision"]}
    return out


def summary(fr: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    out = {s: 0 for s in STATES}
    for v in fr.values():
        out[v["state"]] += 1
    return out
