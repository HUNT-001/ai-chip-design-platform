"""Run catalog tests against one revision, optionally with a diff, in a throwaway git worktree.

    out = run_at(repo, rev, tests, catalog, root, engineer, diff=None, nonce="exp-1")

* the worktree is created on a local ``ava-validate/<nonce>`` branch (with a
  diff: ``intel.patch.isolate``, which applies it with ``git apply --check``
  first and commits it as ``ava-patch-engine``) or detached at ``rev`` (no diff);
* the tests run as a Day 14 campaign through ``planning.engine.day14_executor``
  (scheduler, sealed records, VOE intake, normalisation) with the worktree as
  the repository, so every record names the commit that was tested;
* every ref and the main worktree's status are compared before and after
  (``intel.patch.refs_snapshot``); any change raises;
* the worktree and its branch are removed in ``finally``; the campaign
  directory (records, logs, analysis) stays under ``root``.

Repository hooks never run (Day 7 rule: ``core.hooksPath`` is the null device).
Nothing here pushes, merges or touches the main worktree.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..intel import patch as P
from ..planning import engine as E


class SandboxError(RuntimeError):
    pass


def run_at(repo: Path, rev: str, tests: List[str], catalog: Dict[str, Any], root: Path, engineer: str,
           diff: Optional[str] = None, nonce: Optional[str] = None, required: Optional[List[str]] = None,
           probe: Optional[Callable[[str], Dict[str, Any]]] = None, keep_branch: bool = False,
           executor_factory: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    repo, root = Path(repo), Path(root)
    nonce = nonce or uuid.uuid4().hex[:10]
    root.mkdir(parents=True, exist_ok=True)
    wt = root / f"wt-{nonce}"
    branch = f"ava-validate/{nonce}"
    before = P.refs_snapshot(repo)
    applied, commit, detail = True, rev, ""
    try:
        if diff is not None:
            (root / "sandbox").mkdir(exist_ok=True)
            df = root / "sandbox" / f"{nonce}.diff"
            df.write_bytes(diff.encode("utf-8"))
            applied, detail = P.isolate(repo, rev, df, wt, branch)
            if not applied:
                return {"applied": False, "detail": detail, "commit": None, "tests": {}, "nonce": nonce}
            commit = detail
        else:
            P.git(repo, "worktree", "add", "-q", "--detach", str(wt), rev)
        factory = executor_factory or (lambda r, w, e: E.day14_executor(r, w, e, probe=probe))
        ex = factory(root / "campaigns", wt, engineer)
        spec = E.vspec_for(tests, catalog, f"{nonce}", list(required or []))
        t0 = time.monotonic()
        out = ex(spec, f"{nonce}-{uuid.uuid4().hex[:6]}")
        wall = round(time.monotonic() - t0, 3)
        res = E.test_outcomes(catalog, tests, out["analysis"])
        return {"applied": True, "commit": commit, "base_revision": rev, "tests": res, "wall_s": wall,
                "campaign_id": out["campaign_id"], "cdir": str(out["cdir"]), "worktree": str(wt),
                "conflicts": [{"type": c.get("type"), "check": c.get("check")}
                              for c in out["analysis"].get("conflicts") or []],
                "nonce": nonce, "diff_sha256": P._sha(diff.encode()) if diff is not None else None}
    finally:
        P.remove_worktree(repo, wt, None if keep_branch else (branch if diff is not None else None))
        P.git(repo, "worktree", "prune", check=False)
        after = P.refs_snapshot(repo)      # ava-validate/* and ava-patch/* branches are excluded by design
        if before != after:
            raise SandboxError("a ref or the main worktree changed while running in the sandbox")


def save(path: Path, obj: Any) -> str:
    b = (json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n").encode("utf-8")
    Path(path).write_bytes(b)
    return P._sha(b)
