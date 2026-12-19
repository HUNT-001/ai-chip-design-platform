"""Operations: reconciliation, backup packages, verification and restore (Day 9).

Source of truth and derived data are kept apart:

* **Source of truth** - sealed execution records (``ava-evidence/1.0``) under each
  campaign's ``records/``, each campaign's ``campaign.json`` and hash-chained
  ``audit.jsonl``.
* **Derived** - the graph snapshot and journal, ``results.json``, panels and reports.
  All of it can be rebuilt from the records.

``reconcile`` compares the two and names every difference; with ``ingest=True`` it
ingests records the graph is missing (ingest is idempotent).  ``backup`` writes a
package directory with a manifest of SHA-256 checksums and the source revision;
``verify_package`` reports missing, changed and unexpected files; ``restore`` copies a
verified package into an empty directory and appends a ``restore`` entry to every
campaign audit log, so a restored campaign never passes for the original copy.
A checksum shows the bytes are unchanged since the package was written; it does not
prove who wrote them.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ava_evidence import manifest as M

from . import reliability as REL
from .ingest import records as RECORDS
from .intel import patch as LOG
from .store import GraphStore, journal_path

PACKAGE_SCHEMA = "ava-backup/1.0"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _record_ok(rec: Dict[str, Any]) -> bool:
    return isinstance(rec, dict) and rec.get("record_digest") == M.record_digest(rec)


def reconcile(campaign_root: Path, g: GraphStore, *, ingest: bool = False) -> Dict[str, Any]:
    """Compare campaign records (source of truth) with the graph (derived) and name every gap."""
    t0 = time.monotonic()
    out: Dict[str, Any] = {"campaigns": 0, "records": 0, "missing_in_graph": [], "digest_mismatch": [],
                           "incomplete_ingest": [], "unverified_records": [], "graph_only_executions": [],
                           "ingested": [], "not_ingested": []}
    seen: set = set()
    run_dirs: Dict[str, str] = {}
    for cdir in sorted(Path(campaign_root).glob("CP-*")):
        out["campaigns"] += 1
        res = cdir / "results.json"
        if res.exists():
            try:
                for r in json.loads(res.read_bytes()).get("results", []):
                    if r.get("execution_id") and r.get("run_dir"):
                        run_dirs[r["execution_id"]] = r["run_dir"]
            except ValueError:
                pass
        for p in sorted((cdir / "records").glob("*.json")):
            out["records"] += 1
            try:
                rec = json.loads(p.read_bytes())
            except ValueError:
                out["unverified_records"].append(f"{cdir.name}/{p.name}")
                continue
            if not _record_ok(rec):
                out["unverified_records"].append(f"{cdir.name}/{p.name}")
                continue
            eid = rec["execution_id"]
            seen.add(eid)
            x = g.find("Execution", id=eid)
            props = g.nodes[x]["props"] if x else {}
            if not x or not props.get("record_digest"):
                out["missing_in_graph"].append(eid)
            elif props["record_digest"] != rec["record_digest"]:
                out["digest_mismatch"].append(eid)
                continue
            elif props.get("ingest_complete") is False:
                out["incomplete_ingest"].append(eid)
            else:
                continue
            if ingest:
                rd = run_dirs.get(eid)
                bases = Path(rd) if rd and Path(rd).is_dir() else None
                r = RECORDS.ingest_record(g, rec, bases)
                (out["ingested"] if r.status in ("ingested", "unchanged") else out["not_ingested"]).append(
                    {"execution_id": eid, "status": r.status, "artifacts_rehashed": bases is not None,
                     "trust": r.trust, "reason": r.reason})
    cids = {Path(c).name for c in Path(campaign_root).glob("CP-*")}
    for x in g.of_kind("Execution"):
        props = g.nodes[x]["props"]
        eid = props.get("id")
        camps = [g.nodes[c]["props"].get("id") for c in g.out(x, "EXECUTION_IN_CAMPAIGN")]
        if eid not in seen and props.get("record_digest") and any(c in cids for c in camps):
            out["graph_only_executions"].append(eid)
    gaps = sum(len(out[k]) for k in ("missing_in_graph", "digest_mismatch", "incomplete_ingest",
                                     "unverified_records", "graph_only_executions"))
    out["consistent"] = gaps == 0 or (ingest and not out["digest_mismatch"] and not out["not_ingested"]
                                      and not out["unverified_records"] and not out["graph_only_executions"])
    out["duration_s"] = round(time.monotonic() - t0, 4)
    REL.event("ops", "reconcile", "ok" if out["consistent"] else "inconsistent", gaps=gaps,
              duration_s=out["duration_s"])
    return out


def _git_revision(repo: Optional[Path]) -> Dict[str, Any]:
    if repo is None:
        return {"commit": None, "dirty": None}
    try:
        commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True, timeout=30).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True,
                                    text=True, check=True, timeout=30).stdout.strip())
        return {"commit": commit, "dirty": dirty}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None, "note": "not a git checkout or git unavailable"}


def backup(out_dir: Path, *, snapshot: Optional[Path] = None, campaign_root: Optional[Path] = None,
           repo: Optional[Path] = None, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Copy the graph snapshot (+ journal) and every campaign into a new package directory."""
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"{out_dir} is not empty")
    out_dir.mkdir(parents=True, exist_ok=True)
    files: List[Dict[str, Any]] = []

    def add(src: Path, rel: str) -> None:
        dst = out_dir / "data" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        files.append({"path": rel, "sha256": _sha(dst), "size": dst.stat().st_size})

    if snapshot is not None and Path(snapshot).exists():
        add(Path(snapshot), "graph/" + Path(snapshot).name)
        jp = journal_path(Path(snapshot))
        if jp.exists():
            add(jp, "graph/" + jp.name)
    if campaign_root is not None:
        for p in sorted(Path(campaign_root).rglob("*")):
            if p.is_file() and not p.name.endswith((".lock", ".tmp")):
                add(p, "campaigns/" + p.relative_to(campaign_root).as_posix())
    man = {"schema": PACKAGE_SCHEMA, "package_id": REL.new_id("bk"),
           "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "source_revision": _git_revision(repo), "config": config or {}, "files": files,
           "note": "checksums show the bytes are unchanged since this package was written; they are not a signature"}
    raw = json.dumps(man, indent=1, sort_keys=True).encode("utf-8")
    REL.atomic_write_bytes(out_dir / "manifest.json", raw)
    REL.atomic_write_bytes(out_dir / "manifest.sha256", (hashlib.sha256(raw).hexdigest() + "\n").encode())
    return {"package": str(out_dir), "package_id": man["package_id"], "files": len(files),
            "bytes": sum(f["size"] for f in files)}


def verify_package(pkg: Path) -> Dict[str, Any]:
    pkg = Path(pkg)
    raw = (pkg / "manifest.json").read_bytes()
    want = (pkg / "manifest.sha256").read_text(encoding="utf-8").strip() if (pkg / "manifest.sha256").exists() else None
    man = json.loads(raw)
    missing, changed = [], []
    listed = set()
    for f in man["files"]:
        p = pkg / "data" / f["path"]
        listed.add(f["path"])
        if not p.exists():
            missing.append(f["path"])
        elif _sha(p) != f["sha256"]:
            changed.append(f["path"])
    extra = sorted(p.relative_to(pkg / "data").as_posix() for p in (pkg / "data").rglob("*")
                   if p.is_file() and p.relative_to(pkg / "data").as_posix() not in listed) \
        if (pkg / "data").exists() else []
    ok_man = want == hashlib.sha256(raw).hexdigest()
    return {"package_id": man.get("package_id"), "ok": ok_man and not missing and not changed and not extra,
            "manifest_checksum_ok": ok_man, "missing": missing, "changed": changed, "unexpected": extra,
            "files": len(man["files"])}


def restore(pkg: Path, dest: Path, actor: str, *, allow_partial: bool = False) -> Dict[str, Any]:
    """Restore a package into an empty ``dest``; damaged files are refused unless ``allow_partial``."""
    pkg, dest = Path(pkg), Path(dest)
    v = verify_package(pkg)
    if not v["manifest_checksum_ok"]:
        raise ValueError("the package manifest does not match its checksum; nothing restored")
    if (v["missing"] or v["changed"]) and not allow_partial:
        raise ValueError(f"package damaged: {len(v['missing'])} missing, {len(v['changed'])} changed; "
                         f"nothing restored (allow_partial restores the intact files only)")
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"{dest} is not empty")
    man = json.loads((pkg / "manifest.json").read_bytes())
    bad = set(v["missing"]) | set(v["changed"])
    restored = []
    for f in man["files"]:
        if f["path"] in bad:
            continue
        dst = dest / f["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pkg / "data" / f["path"], dst)
        restored.append(f["path"])
    marked, unmarked = [], []
    for log in sorted((dest / "campaigns").glob("CP-*/audit.jsonl")) if (dest / "campaigns").exists() else []:
        if LOG.verify_log(log)["ok"]:
            LOG.append_log(log, actor, "restore", {"package_id": man["package_id"], "created_at": man["created_at"],
                                                   "note": "restored copy; the original run is not repeated"})
            marked.append(log.parent.name)
        else:
            unmarked.append(log.parent.name)
    report = {"package_id": man["package_id"], "restored": len(restored), "skipped_damaged": sorted(bad),
              "campaigns_marked_restored": marked, "campaigns_with_broken_audit": unmarked,
              "source_revision": man["source_revision"]}
    REL.atomic_write_bytes(dest / "restore_report.json", json.dumps(report, indent=1, sort_keys=True).encode())
    return report
