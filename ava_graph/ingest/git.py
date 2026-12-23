"""Git history: commits, their parents and the files each one changes.

Reads ``git log`` of a local clone.  Each commit's file list is its diff
against its first parent (``--diff-merges=first-parent``), so a merge commit
lists everything the merged branch brought in.  Author e-mail addresses are
not stored.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import schema as S
from ..store import GraphStore

_SEP = "\x1e"


def utc(stamp: str) -> str:
    """An ISO 8601 time as UTC, so times from different offsets sort correctly."""
    from datetime import datetime, timezone
    try:
        return datetime.fromisoformat(stamp).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return stamp
_FMT = "%x1e%H%x1f%P%x1f%an%x1f%cI%x1f%s"


def read_log(repo: Path, rev_range: Optional[str] = None, max_count: Optional[int] = None,
             paths: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    cmd = ["git", "-C", str(repo), "log", f"--format={_FMT}", "--name-status", "-M",
           "--no-color", "--diff-merges=first-parent"]
    if max_count:
        cmd.append(f"--max-count={int(max_count)}")
    cmd.append(rev_range or "HEAD")
    if paths:
        cmd += ["--", *paths]
    text = subprocess.run(cmd, check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout
    commits = []
    for chunk in text.split(_SEP):
        chunk = chunk.strip("\n")
        if not chunk:
            continue
        head, _, rest = chunk.partition("\n")
        sha, parents, author, when, subject = (head.split("\x1f") + [""] * 5)[:5]
        files = []
        for line in rest.splitlines():
            parts = line.split("\t")
            if len(parts) < 2 or not parts[0]:
                continue
            status = parts[0][0]
            if status in "RC" and len(parts) >= 3:
                files.append({"status": status, "path": parts[2], "old_path": parts[1]})
            else:
                files.append({"status": status, "path": parts[1]})
        commits.append({"sha": sha, "parents": parents.split() if parents else [],
                        "author": author, "committed_at": when, "subject": subject[:200],
                        "files": files})
    return commits


def ingest_commits(g: GraphStore, repo_url: str, commits: List[Dict[str, Any]]) -> Dict[str, int]:
    rid, _ = g.upsert_node("Repository", {"url": repo_url})
    n_files = n_new = 0
    known = set(g.of_kind("Commit"))
    for c in commits:
        cid, _ = g.upsert_node("Commit", {"sha": c["sha"]},
                               {"author": c["author"], "committed_at": c["committed_at"],
                                "committed_utc": utc(c["committed_at"]),
                                "subject": c["subject"], "parents": c["parents"]})
        if cid not in known:
            n_new += 1
        prov = [f"git:{c['sha']}"]
        g.upsert_edge("COMMIT_IN_REPOSITORY", cid, rid, strength=S.RECORDED, provenance=prov)
        for f in c["files"]:
            fid, _ = g.upsert_node("SourceFile", {"repo": repo_url, "path": f["path"]})
            g.upsert_edge("FILE_IN_REPOSITORY", fid, rid, strength=S.RECORDED, provenance=prov)
            props = {"status": f["status"]}
            if "old_path" in f:
                props["old_path"] = f["old_path"]
            g.upsert_edge("COMMIT_MODIFIES_FILE", cid, fid, strength=S.RECORDED,
                          provenance=prov, props=props)
            n_files += 1
    # parents last, so a parent read in the same batch exists; a parent outside
    # the batch gets a stub node (its sha is recorded by the child)
    for c in commits:
        cid = S.node_id("Commit", {"sha": c["sha"]})
        for p in c["parents"]:
            pid, _ = g.upsert_node("Commit", {"sha": p})
            g.upsert_edge("COMMIT_CHILD_OF", cid, pid, strength=S.RECORDED,
                          provenance=[f"git:{c['sha']}"])
    return {"commits": len(commits), "new_commits": n_new, "file_changes": n_files}


SRC_PREFIX = "_src/"


def link_sources(g: GraphStore, repo: Path, repo_url: str,
                 executions: Optional[List[str]] = None) -> Dict[str, int]:
    """Tie source artifacts to the repository file: those kept as ``_src/<repo path>``, and those
    a record cites in the repository itself (``base: repo``, as Day 14 stage records do).

    The link is made only when the artifact's sha256 equals the sha256 of the
    git blob ``<commit>:<repo path>`` for the commit the execution ran at, so it
    is checked against git, not taken from the naming convention."""
    import hashlib
    cache: Dict[tuple, Optional[str]] = {}
    linked = mismatched = 0
    for xid in sorted(g.of_kind("Execution") if executions is None else executions):
        commits = [c for rv in g.out(xid, "EXECUTION_AT_REVISION")
                   for c in g.out(rv, "REVISION_OF_COMMIT")]
        if len(commits) != 1:
            continue
        sha = g.nodes[commits[0]]["props"]["sha"]
        for e in g.out_edges(xid, "EXECUTION_READS_EVIDENCE"):
            path = (e["props"] or {}).get("path") or ""
            if e["props"].get("role") != "source":
                continue
            if path.startswith(SRC_PREFIX):
                rel = path[len(SRC_PREFIX):]
            elif e["props"].get("base") == "repo" and path and not path.startswith(("/", "..")):
                rel = path          # Day 14 records cite repository files directly
            else:
                continue
            key = (sha, rel)
            if key not in cache:
                proc = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"{sha}:{rel}"],
                                      capture_output=True)
                cache[key] = hashlib.sha256(proc.stdout).hexdigest() if proc.returncode == 0 else None
            ev = g.nodes[e["dst"]]["props"]["sha256"]
            if cache[key] != ev:
                mismatched += 1
                continue
            fid, _ = g.upsert_node("SourceFile", {"repo": repo_url, "path": rel})
            g.upsert_edge("EVIDENCE_COPY_OF_FILE", e["dst"], fid, strength=S.DERIVED,
                          provenance=[f"git:{sha}"])
            linked += 1
    return {"linked": linked, "not_matching_git": mismatched}
