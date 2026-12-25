"""Controlled patch proposals: isolated, size-limited, hash-chained and approval-gated.

``propose(g, report, repo, out)`` turns an ``ava-debug-report/1.0`` whose
conclusion names a commit into a patch proposal:

* the location is the hunks the suspect commit made in files the failing run
  read (``changed_files_read`` of the report intersected with the commit's own
  changes); the proposed patch reverses exactly those hunks;
* the patch is written to ``out/<patch_id>/patch.diff`` with a record
  (``patch.json``) carrying every field the Day 7 brief requires;
* ``isolate()`` applies it in a new ``git worktree`` on a local branch
  ``ava-patch/<patch_id>`` created from the failing revision, and checks that no
  other ref and no file of the main worktree changed.

The proposer never edits the main worktree, never overwrites the original RTL,
never pushes, merges or opens a pull request.  A revert is the only kind of edit
it writes: it restores bytes a passing run already read.  Anything else (a
hand-written fix) enters through ``propose_from_diff`` and goes through the same
checks.

Every state change is appended to ``audit.jsonl``, a hash chain: each entry
carries the SHA-256 of the previous one, so an edit or a deletion inside the log
is detectable by ``verify_log``.  The chain is tamper-evident for whoever keeps
the file; it is not a signature and proves nothing about who wrote an entry.

States::

    PROPOSED --approve_validation (engineer)--> APPROVED_FOR_VALIDATION
    APPROVED_FOR_VALIDATION --validate (system)--> VALIDATED  (with a status)
    PROPOSED | VALIDATED --reject (engineer)--> REJECTED
    VALIDATED --accept (engineer)--> ACCEPTED    (a decision record; nothing is merged)
"""
from __future__ import annotations

import contextvars
import datetime as dt
import hashlib
import json
import re
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..store import GraphStore
from . import impact as IM
from . import recommend as R

SCHEMA = "ava-patch/1.0"
MAX_DIFF_BYTES = 64 * 1024
MAX_CHANGED_LINES = 400
MAX_FILES = 10
# files that the validation flow executes; a patch may not change how it is itself tested
EXECUTED_PATTERNS = (r"\.(sh|bash|py|tcl|mk|pl|rb|js|ps1|bat|cmd)$", r"(^|/)(Makefile|GNUmakefile|Dockerfile)$",
                     r"(^|/)\.github/", r"(^|/)validation/", r"(^|/)scripts?/", r"(^|/)tests?/",
                     r"(^|/)\.gitattributes$", r"(^|/)\.gitmodules$")
# a changed path may hold only these characters: nothing a shell or a script treats as syntax
SAFE_PATH = re.compile(r"[A-Za-z0-9_./+-]+")
HARDWARE_PATTERNS = (r"\.xdc$", r"\.sdc$", r"(^|/)constraints?/", r"(^|/)fpga/", r"\.bit$", r"(^|/)boards?/")
ENGINEER_ACTIONS = {"approve_validation", "accept", "reject"}
TRANSITIONS = {
    ("PROPOSED", "approve_validation"): "APPROVED_FOR_VALIDATION",
    ("APPROVED_FOR_VALIDATION", "validate"): "VALIDATED",
    ("PROPOSED", "reject"): "REJECTED",
    ("APPROVED_FOR_VALIDATION", "reject"): "REJECTED",
    ("VALIDATED", "reject"): "REJECTED",
    ("VALIDATED", "accept"): "ACCEPTED",
}
ACCEPTABLE = {"VALIDATED_IN_AVAILABLE_ENVIRONMENT", "PARTIALLY_VALIDATED", "REQUIRES_HARDWARE_VALIDATION"}


class PatchError(ValueError):
    pass


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    # repository hooks never run: the repository and the patch are both untrusted input
    return subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args],
                          cwd=repo, capture_output=True,
                          text=True, check=check, timeout=120)


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# --- audit log -------------------------------------------------------------------------------

def _canon(o: Any) -> bytes:
    return json.dumps(o, sort_keys=True, separators=(",", ":")).encode()


# Who caused a log entry.  The API sets AUTH for the length of one request from the token it checked;
# anything else (a CLI, a script, a library call) leaves it unset, and the entry says the actor is only
# the name that was typed (#267).
AUTH: "contextvars.ContextVar[Optional[Dict[str, Any]]]" = contextvars.ContextVar("ava_auth", default=None)
UNAUTHENTICATED = {"authenticated": False, "via": "local",
                   "note": "the actor is the name as typed (CLI, script or library call); nothing verified it"}


def append_log(path: Path, actor: str, action: str, data: Dict[str, Any]) -> Dict[str, Any]:
    entries = read_log(path)
    prev = entries[-1]["hash"] if entries else "0" * 64
    e = {"seq": len(entries), "at": _now(), "actor": actor, "action": action, "data": data,
         "auth": dict(AUTH.get() or UNAUTHENTICATED), "prev": prev}
    e["hash"] = _sha(_canon(e))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(e, sort_keys=True) + "\n")
    return e


def read_log(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def verify_log(path: Path) -> Dict[str, Any]:
    prev = "0" * 64
    for i, e in enumerate(read_log(path)):
        body = {k: v for k, v in e.items() if k != "hash"}
        if e.get("seq") != i or e.get("prev") != prev or _sha(_canon(body)) != e.get("hash"):
            return {"ok": False, "broken_at": i}
        prev = e["hash"]
    return {"ok": True, "entries": len(read_log(path)), "head": prev}


# --- state -------------------------------------------------------------------------------------

def load(pdir: Path) -> Dict[str, Any]:
    rec = json.loads((pdir / "patch.json").read_text(encoding="utf-8"))
    diff = (pdir / "patch.diff").read_bytes()
    if _sha(diff) != rec["diff_sha256"]:
        raise PatchError("patch.diff does not match the digest in patch.json: modified after proposal")
    v = verify_log(pdir / "audit.jsonl")
    if not v["ok"]:
        raise PatchError(f"audit log broken at entry {v['broken_at']}")
    state = "PROPOSED"
    for e in read_log(pdir / "audit.jsonl"):
        if e["action"] in ("propose",):
            continue
        state = TRANSITIONS.get((state, e["action"]), state)
    rec["state"] = state
    return rec


def transition(pdir: Path, actor: str, action: str, data: Optional[Dict[str, Any]] = None) -> str:
    """Record an engineer decision or a system step; refuses anything the state machine does not allow."""
    rec = load(pdir)
    nxt = TRANSITIONS.get((rec["state"], action))
    if not nxt:
        raise PatchError(f"{action} is not allowed in state {rec['state']}")
    if action in ENGINEER_ACTIONS and (not actor or actor == "system"):
        raise PatchError(f"{action} needs a named engineer, not {actor!r}")
    if action == "validate" and actor != "system":
        raise PatchError("validate is recorded by the validation engine")
    if action == "accept":
        status = (read_log(pdir / "audit.jsonl")[-1].get("data") or {}).get("status")
        if status not in ACCEPTABLE:
            raise PatchError(f"cannot accept a patch whose validation status is {status}")
    append_log(pdir / "audit.jsonl", actor, action, dict(data or {}, **{"from": rec["state"], "to": nxt}))
    return nxt


# --- diff safety -------------------------------------------------------------------------------

def check_diff(diff: str, repo: Path, rev: str) -> List[str]:
    """Problems that make a diff unsafe to apply automatically (an empty list is a pass)."""
    bad = []
    if len(diff.encode()) > MAX_DIFF_BYTES:
        bad.append(f"diff larger than {MAX_DIFF_BYTES} bytes")
    changed = sum(1 for ln in diff.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
    if changed > MAX_CHANGED_LINES:
        bad.append(f"{changed} changed lines (limit {MAX_CHANGED_LINES})")
    files = re.findall(r"^diff --git a/(\S+) b/(\S+)$", diff, flags=re.M)
    if not files:
        bad.append("no file headers")
    if len(files) > MAX_FILES:
        bad.append(f"{len(files)} files (limit {MAX_FILES})")
    for a, b in files:
        if a != b:
            bad.append(f"rename {a} -> {b}")
        if (a.startswith("/") or "\\" in a or ".." in Path(a).parts or a.startswith(".git")
                or not SAFE_PATH.fullmatch(a)):
            bad.append(f"unsafe path {a}")
            continue
        if any(re.search(p, a) for p in EXECUTED_PATTERNS):
            bad.append(f"{a} is part of the test or build flow; patches may change design sources only")
            continue
        ls = git(repo, "ls-tree", rev, "--", a, check=False).stdout.split()
        if not ls:
            bad.append(f"{a} does not exist at {rev[:12]}")
        elif ls[0] != "100644":
            bad.append(f"{a} has mode {ls[0]} (only regular files are patched)")
    for marker in ("new file mode", "deleted file mode", "old mode", "new mode", "rename from", "Binary files",
                   "GIT binary patch", "similarity index"):
        if marker in diff:
            bad.append(f"diff contains '{marker}'")
    return bad


def _hunks(diff: str) -> List[Dict[str, Any]]:
    out, cur, f = [], None, None
    for ln in diff.splitlines():
        m = re.match(r"^diff --git a/(\S+) b/", ln)
        if m:
            f = m.group(1)
            continue
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", ln)
        if m:
            cur = {"file": f, "line": int(m.group(1)), "removed": [], "added": []}
            out.append(cur)
            continue
        if cur and ln.startswith("-") and not ln.startswith("---"):
            cur["removed"].append(ln[1:])
        elif cur and ln.startswith("+") and not ln.startswith("+++"):
            cur["added"].append(ln[1:])
    return out


def hardware_targets(files: List[str]) -> List[str]:
    return [f for f in files if any(re.search(p, f) for p in HARDWARE_PATTERNS)]


# --- proposal ----------------------------------------------------------------------------------

def _affected(g: GraphStore, files: List[str]) -> Dict[str, Any]:
    imp = IM.change_impact(g, files=files)
    rec = R.recommend_tests(g, files=files)
    return {"modules": [m["module"] for m in imp["modules"]["direct"]],
            "dependent_modules": [m["module"] for m in imp["modules"].get("inferred", [])],
            "tests_direct": sorted(t["test"] for t in imp["tests"]["direct"]),
            "tests_inferred": sorted(t["test"] for t in imp["tests"]["inferred"]),
            "recommended": [x["test"] for x in rec["recommendations"]]}


def _write(out: Path, rec: Dict[str, Any], diff: str, actor: str) -> Path:
    pdir = out / rec["patch_id"]
    if pdir.exists():
        raise PatchError(f"{pdir} exists; a patch id is never reused")
    pdir.mkdir(parents=True)
    # bytes, not text mode: on Windows text mode turns \n into \r\n and the digest no longer matches
    (pdir / "patch.diff").write_bytes(diff.encode("utf-8"))
    rec["diff_sha256"] = _sha(diff.encode("utf-8"))
    (pdir / "patch.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    append_log(pdir / "audit.jsonl", actor, "propose", {"patch_id": rec["patch_id"],
                                                        "diff_sha256": rec["diff_sha256"],
                                                        "record_sha256": _sha((pdir / "patch.json").read_bytes())})
    return pdir


def _record(g: GraphStore, report: Dict[str, Any], repo: Path, rev: str, diff: str, hypothesis: str,
            origin: str, why: str) -> Dict[str, Any]:
    files = sorted({a for a, _ in re.findall(r"^diff --git a/(\S+) b/(\S+)$", diff, flags=re.M)})
    hunks = _hunks(diff)
    aff = _affected(g, files)
    pid = "P-" + _sha((rev + "\0" + diff).encode())[:12]
    return {
        "schema": SCHEMA, "patch_id": pid, "origin": origin,
        "source_revision": rev, "failure_ids": [report["failure"]], "executions": [report["execution"]],
        "root_cause_hypothesis": {"tier": report["conclusion"]["tier"], "kind": report["conclusion"]["kind"],
                                  "commit": report["conclusion"]["commit"],
                                  "statement": report["conclusion"]["statement"],
                                  "tier_rationale": report["conclusion"].get("tier_rationale")},
        "modified_files": files,
        "locations": [{"file": h["file"], "line": h["line"]} for h in hunks],
        "defect_explanation": hypothesis,
        "before_after": [{"file": h["file"], "line": h["line"], "before": h["removed"], "after": h["added"]}
                         for h in hunks],
        "reasoning": why,
        "affected": aff,
        "possible_side_effects": [
            f"every test that reads {', '.join(files)} runs the changed code: {', '.join(aff['tests_direct']) or 'none recorded'}",
            "if the suspect commit's change to these lines was intended (a feature or another fix), "
            "this revert removes it as well",
        ] + ([f"hardware-facing files: {', '.join(hardware_targets(files))}"] if hardware_targets(files) else []),
        "expected_behavior": f"{report['test']} passes at the failing run's setup, and no test that passed "
                             "before the patch fails after it",
        "validation_plan": [
            "check that the patch applies to the source revision in a fresh worktree",
            "syntax/elaboration check of each modified file with the design's front end",
            f"targeted: re-run {report['test']} at the failing run's setup",
            "recommended: run the tests recommend_tests selects for the modified files",
            "broader: run every test the graph knows for this design",
            "control: run the same tests on the unpatched source revision with the same setup",
            "compare patched against control per test; any pass -> fail is a new failure",
            "record and seal every run; ingest into a separate graph and compare executions",
        ],
        "tests": {"targeted": [report["test"]], "recommended": aff["recommended"]},
        "hardware_targets": hardware_targets(files),
        "pushed": False, "merged": False,
        "created_at": _now(),
    }


def propose(g: GraphStore, report: Dict[str, Any], repo: Path, out: Path, actor: str = "system"
            ) -> Dict[str, Any]:
    """Propose a revert of the suspect commit's hunks in the files the failing run read."""
    con = report["conclusion"]
    files_read = report["steps"]["4_revision_changes"]["changed_files_read"]
    if con["kind"] != "commit" or con["tier"] not in ("confirmed", "strongly_supported") or not con["commit"]:
        return {"proposed": False, "why": f"no source patch: the conclusion is {con['tier']} / {con['kind']}",
                "suggestion": (report["steps"]["8_diagnostic_tests"]["per_hypothesis"].get(con["hypothesis"])
                               if con.get("hypothesis") else "collect the missing evidence first: "
                               + "; ".join(con.get("missing_evidence") or []))}
    rev = git(repo, "rev-parse", report["commit"]).stdout.strip()
    sha = git(repo, "rev-parse", con["commit"]).stdout.strip()
    touched = git(repo, "diff", "--name-only", f"{sha}^", sha).stdout.split()
    files = sorted(set(files_read) & set(touched))
    if not files:
        return {"proposed": False, "why": "the suspect commit changed no file the failing run read"}
    diff = git(repo, "diff", "--no-color", "--no-ext-diff", sha, f"{sha}^", "--", *files).stdout
    bad = check_diff(diff, repo, rev)
    if bad:
        return {"proposed": False, "why": "unsafe diff: " + "; ".join(bad)}
    hyp = (f"commit {sha[:12]} changed {', '.join(files)}; the failing run read these bytes and the "
           f"baseline run, which passed, read the previous ones")
    why = (f"the investigation graded the commit {con['tier']} ({con.get('tier_rationale')}); reversing only "
           f"its hunks in the files the test read restores what the passing baseline executed, and leaves the "
           f"commit's other files ({', '.join(sorted(set(touched) - set(files))) or 'none'}) alone")
    rec = _record(g, report, repo, rev, diff, hyp, "revert-hunks", why)
    pdir = _write(out, rec, diff, actor)
    return {"proposed": True, "patch_id": rec["patch_id"], "dir": str(pdir), "record": rec}


def propose_from_diff(g: GraphStore, report: Dict[str, Any], repo: Path, out: Path, diff: str, *,
                      origin: str, explanation: str, actor: str) -> Dict[str, Any]:
    """Register a hand-written patch; it gets the same checks and the same record."""
    rev = git(repo, "rev-parse", report["commit"]).stdout.strip()
    bad = check_diff(diff, repo, rev)
    rec = _record(g, report, repo, rev, diff, explanation, origin, explanation)
    rec["safety_problems"] = bad
    pdir = _write(out, rec, diff, actor)
    return {"proposed": True, "patch_id": rec["patch_id"], "dir": str(pdir), "record": rec}


# --- isolation ---------------------------------------------------------------------------------

def refs_snapshot(repo: Path) -> Dict[str, Any]:
    refs = git(repo, "for-each-ref", "--format=%(refname) %(objectname)").stdout.splitlines()
    return {"refs": sorted(r for r in refs if not r.startswith(("refs/heads/ava-patch/", "refs/heads/ava-validate/"))),
            "head": git(repo, "rev-parse", "HEAD").stdout.strip(),
            "status": git(repo, "status", "--porcelain").stdout}


def isolate(repo: Path, rev: str, diff_file: Path, wt: Path, branch: str) -> Tuple[bool, str]:
    """Create ``wt`` on a new local branch at ``rev`` and apply the patch there with a commit.

    Returns (applied, detail).  The main worktree and every other ref are compared
    before and after; any change raises PatchError."""
    before = refs_snapshot(repo)
    git(repo, "worktree", "add", "-q", "-b", branch, str(wt), rev)
    chk = git(wt, "apply", "--check", str(diff_file), check=False)
    if chk.returncode:
        detail = (chk.stderr or chk.stdout).strip()
        ok = False
    else:
        git(wt, "apply", str(diff_file))
        git(wt, "-c", "user.name=ava-patch-engine", "-c", "user.email=ava-patch@localhost.invalid",
            "commit", "-q", "-am", f"ava-patch {branch.split('/')[-1]} (local, unreviewed)")
        detail = git(wt, "rev-parse", "HEAD").stdout.strip()
        ok = True
    after = refs_snapshot(repo)
    if before != after:
        raise PatchError("the main worktree or another ref changed during isolation")
    return ok, detail


def remove_worktree(repo: Path, wt: Path, branch: Optional[str] = None) -> None:
    """Remove a worktree this module created (and its branch, if asked)."""
    git(repo, "worktree", "remove", "--force", str(wt), check=False)
    if branch:
        git(repo, "branch", "-D", branch, check=False)
