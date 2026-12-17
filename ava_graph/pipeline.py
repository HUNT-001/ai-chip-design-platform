"""Build or update a verification graph from the sources that exist.

Every step reads something real and says what it added:

* ``rtl``      HDL files of this repository (``scan_tree``)
* ``ibex``     lowRISC/ibex ``rtl/`` at the pinned commit, if a checkout is given
* ``git``      this repository's history (``git log``), so commits can be ordered
* ``defects``  the injected-bug table in ``validation/ibex/rtl_bugs.py``
* ``records``  every AVA execution record under the given directories
* ``link``     source artifacts tied to repository files, checked against git
* ``annotate`` the inferred instruction-to-module links for Ibex failures

``build`` runs them all; ``update`` runs only ``records``, ``link`` and
``annotate`` for records not seen before, so adding a campaign does not
re-read the repository.  Running either twice changes nothing the second time.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .ingest import design, git as gitin, records, rtl
from .store import GraphStore

REPO_URL = "https://github.com/HUNT-001/ai-chip-design-platform"


def _repo_root(path: Optional[Path]) -> Path:
    if path:
        return Path(path).resolve()
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    return Path(out)


def _bug_table(repo: Path):
    p = repo / "validation" / "ibex" / "rtl_bugs.py"
    if not p.is_file():
        return []
    spec = importlib.util.spec_from_file_location("_ava_rtl_bugs", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return list(mod.BUGS)


def ingest_records(g: GraphStore, roots: Iterable[Path], store=None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"ingested": 0, "unchanged": 0, "quarantined": [], "conflict": [],
                           "failures": 0, "new_executions": [], "trust": {}}
    for root in roots:
        for path in records.find_records(Path(root)):
            try:
                rec = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                out["quarantined"].append({"path": str(path), "reason": f"unreadable: {exc}"})
                continue
            res = records.ingest_record(g, rec, bases=path.parent, store=store)
            if res.status in ("quarantined", "conflict"):
                out[res.status].append({"path": str(path), "execution_id": res.execution_id,
                                        "reason": res.reason})
                continue
            out[res.status] += 1
            out["failures"] += res.failures
            if res.status == "ingested":
                out["new_executions"].append(g.find("Execution", id=res.execution_id))
                out["trust"][res.trust] = out["trust"].get(res.trust, 0) + 1
    return out


def build(record_roots: Iterable[Path], *, repo: Optional[Path] = None,
          ibex: Optional[Path] = None, git_range: Optional[str] = None,
          g: Optional[GraphStore] = None) -> Dict[str, Any]:
    repo = _repo_root(repo)
    g = g if g is not None else GraphStore()
    report: Dict[str, Any] = {"repo": str(repo)}
    t0 = time.perf_counter()
    report["rtl"] = rtl.ingest_rtl(g, REPO_URL, rtl.scan_tree(repo))
    if ibex and Path(ibex).is_dir():
        report["ibex"] = design.ingest_ibex_rtl(g, Path(ibex))
    else:
        report["ibex"] = "not given: Ibex modules and the instruction annotation are skipped"
    commits = gitin.read_log(repo, git_range)
    report["git"] = gitin.ingest_commits(g, REPO_URL, commits)
    report["defects"] = design.ingest_known_defects(g, repo / "validation" / "ibex" / "rtl_bugs",
                                                    _bug_table(repo))
    rr = ingest_records(g, record_roots)
    new = rr.pop("new_executions")
    report["records"] = rr
    report["link"] = gitin.link_sources(g, repo, REPO_URL, new)
    report["annotate"] = design.annotate_failures(g)
    report["seconds"] = round(time.perf_counter() - t0, 3)
    report["stats"] = g.stats()
    return {"graph": g, "report": report}


def update(g: GraphStore, record_roots: Iterable[Path], *, repo: Optional[Path] = None,
           git_range: Optional[str] = None) -> Dict[str, Any]:
    """Add new records (and, if asked, new commits) to an existing graph."""
    repo = _repo_root(repo)
    report: Dict[str, Any] = {}
    t0 = time.perf_counter()
    if git_range:
        report["git"] = gitin.ingest_commits(g, REPO_URL, gitin.read_log(repo, git_range))
    rr = ingest_records(g, record_roots)
    new = rr.pop("new_executions")
    report["records"] = rr
    report["link"] = gitin.link_sources(g, repo, REPO_URL, new)
    report["annotate"] = design.annotate_failures(
        g, sorted({f for x in new for f in g.inn(x, "FAILURE_OCCURS_IN_EXECUTION")}))
    report["seconds"] = round(time.perf_counter() - t0, 3)
    report["stats"] = g.stats()
    return report
