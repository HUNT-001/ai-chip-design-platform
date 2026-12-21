"""Validation: is this record complete, intact and self-consistent?

One pass over a record yields coded findings, each with a severity, and one
state derived from the worst of them:

    INVALID        malformed, or sealed and altered since (digest or artifact
                   hash mismatch).  Nothing in it can be relied on.
    CONTRADICTORY  well-formed, but two pieces of evidence disagree (exit
                   status vs outcome, a claim vs the outcome, an independent
                   check vs the outcome, one path with two hashes).
    UNVERIFIED     a result is asserted with no execution evidence behind it.
    INCOMPLETE     well-formed and consistent, but something the activity
                   requires was never observed.
    COMPLETE       everything the activity requires is present and checks.

Missing and invalid are different findings: ``missing:<field>`` means the
value was never observed (``None``), ``invalid:<field>`` means a value is
present and wrong.  A missing *optional* field is ``info`` and changes
nothing.  What is required depends on the activity (PROFILES).

Validation never trusts a result label.  It reads the outcome only from
``execution.exit_status`` as observed by the producer (``observed_by``).
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import manifest as m

COMPLETE = "COMPLETE"
INCOMPLETE = "INCOMPLETE"
INVALID = "INVALID"
CONTRADICTORY = "CONTRADICTORY"
UNVERIFIED = "UNVERIFIED"

# worst first
_STATE_OF = {"invalid": INVALID, "contradiction": CONTRADICTORY,
             "unsupported": UNVERIFIED, "missing": INCOMPLETE}
_ORDER = [INVALID, CONTRADICTORY, UNVERIFIED, INCOMPLETE, COMPLETE]

OBSERVERS = frozenset({"process_exit", "tool_report", "engine_error"})

# What each activity must carry.  counts are minimum artifacts per role.
PROFILES: Dict[str, Dict[str, Any]] = {
    "simulation": {"seed": True, "tools": True, "exit": True,
                   "roles": {"input": 1, "output": 1, "source": 1}},
    "formal": {"seed": False, "tools": True, "exit": True,
               "roles": {"input": 1, "output": 1, "source": 1}},
    "comparison": {"seed": False, "tools": True, "exit": True,
                   "roles": {"input": 2, "output": 1}},
    "replay": {"seed": False, "tools": True, "exit": True,
               "roles": {"input": 1, "output": 1}},
    "report": {"seed": False, "tools": False, "exit": False,
               "roles": {"output": 1}, "evidence_refs": 1},
}


@dataclass
class Finding:
    code: str
    severity: str           # invalid | contradiction | unsupported | missing | warning | info
    detail: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {"code": self.code, "severity": self.severity, "detail": self.detail}


@dataclass
class ValidationResult:
    state: str
    findings: List[Finding] = field(default_factory=list)
    integrity: str = "unchecked"    # intact | incomplete | broken | unchecked
    activity: Optional[str] = None

    def codes(self, severity: Optional[str] = None) -> List[str]:
        return [f.code for f in self.findings if severity in (None, f.severity)]

    def to_dict(self) -> Dict[str, Any]:
        return {"state": self.state, "integrity": self.integrity,
                "activity": self.activity,
                "findings": [f.to_dict() for f in self.findings]}


RecordLookup = Callable[[str], Optional[Dict[str, Any]]]


def commit_in_repository(repo: Path, commit: str) -> Optional[bool]:
    """True or False when ``repo`` is the top of a full git checkout; ``None`` when
    it can't say (not a git checkout, a shallow clone that may lack the commit,
    or git missing).  Only False is evidence that the commit doesn't exist."""
    def git(*a: str) -> Optional[subprocess.CompletedProcess]:
        try:
            return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return None
    if not Path(repo).is_dir():
        return None
    top = git("rev-parse", "--show-toplevel")
    if top is None or top.returncode != 0:
        return None
    try:
        if Path(top.stdout.strip()).resolve() != Path(repo).resolve():
            return None   # repo is a folder inside some other checkout
    except OSError:
        return None
    found = git("cat-file", "-e", f"{commit}^{{commit}}")
    if found is None:
        return None
    if found.returncode == 0:
        return True
    shallow = git("rev-parse", "--is-shallow-repository")
    if shallow is None or shallow.stdout.strip() != "false":
        return None
    return False


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate(record: Any, base_dir: m.Bases = None,
             lookup: Optional[RecordLookup] = None) -> ValidationResult:
    """Validate ``record``; re-hash artifacts if ``base_dir`` is given.

    ``base_dir`` is the run directory, or ``{"run": dir, "repo": dir}`` when
    the record also cites files in the source repository.
    ``lookup(execution_id)`` resolves ``evidence_refs`` (a store's ``get``).
    """
    out: List[Finding] = []
    add = lambda code, sev, detail="": out.append(Finding(code, sev, detail))  # noqa: E731

    if not isinstance(record, dict):
        return ValidationResult(INVALID, [Finding("invalid:record", "invalid", "not a JSON object")])

    # schema and seal
    schema = record.get("schema")
    if schema is None:
        add("missing:schema", "invalid", "no schema; the record cannot be interpreted")
    elif schema not in m.SUPPORTED_SCHEMAS:
        add("invalid:schema", "invalid", f"unsupported schema {schema!r}")
    digest = record.get("record_digest")
    if digest is None:
        add("missing:record_digest", "missing", "record was never sealed")
    else:
        try:
            if digest != m.record_digest(record):
                add("invalid:record_digest", "invalid", "record changed after it was sealed")
        except m.RecordError as exc:
            add("invalid:record", "invalid", str(exc))

    # identity
    eid = record.get("execution_id")
    if eid is None:
        add("missing:execution_id", "missing")
    elif not isinstance(eid, str) or not m.EXEC_ID.match(eid):
        add("invalid:execution_id", "invalid", repr(eid))
    if record.get("campaign_id") is None:
        add("missing:campaign_id", "info", "optional")
    activity = record.get("activity")
    profile = PROFILES.get(activity) if isinstance(activity, str) else None
    if activity is None:
        add("missing:activity", "missing")
    elif profile is None:
        add("invalid:activity", "invalid", repr(activity))
    profile = profile or {"seed": False, "tools": True, "exit": True, "roles": {}}

    test = record.get("test")
    if not isinstance(test, dict) or test.get("id") in (None, ""):
        add("missing:test.id", "missing")
    else:
        if not isinstance(test["id"], str):
            add("invalid:test.id", "invalid")
        cfg = test.get("config")
        if cfg is not None and test.get("config_sha256") is not None:
            try:
                if m.config_digest(cfg) != test["config_sha256"]:
                    add("invalid:test.config_sha256", "invalid", "config changed after hashing")
            except m.RecordError as exc:
                add("invalid:test.config", "invalid", str(exc))

    # source revision
    src = record.get("source") if isinstance(record.get("source"), dict) else {}
    commit = src.get("commit")
    if commit is None:
        add("missing:source.commit", "missing", src.get("unavailable", ""))
    elif not isinstance(commit, str) or not re.match(r"^[0-9a-f]{40}([0-9a-f]{24})?$", commit):
        add("invalid:source.commit", "invalid", repr(commit))
    if isinstance(commit, str) and re.match(r"^[0-9a-f]{40}([0-9a-f]{24})?$", commit):
        repo_dir = m.base_dirs(base_dir).get("repo")
        if repo_dir is not None:
            known = commit_in_repository(Path(repo_dir), commit)
            if known is False:
                add("missing:source.commit_in_repository", "missing",
                    f"{commit[:12]} is not a commit in {repo_dir}")
            elif known is None:
                add("unchecked:source.commit_in_repository", "info",
                    "the repository base is not a full git checkout, so the commit was not looked up")
    if src.get("dirty") is True:
        add("weak:source.dirty", "warning",
            "working tree had uncommitted changes; the commit alone does not identify the source")
    elif src.get("dirty") is None and commit is not None:
        add("missing:source.dirty", "info", "cleanliness not observed")

    # tools
    tools = record.get("tools")
    if not isinstance(tools, list):
        add("invalid:tools", "invalid", "tools must be a list")
        tools = []
    if profile["tools"] and not tools:
        add("missing:tools", "missing")
    for t in tools:
        if not isinstance(t, dict) or not isinstance(t.get("name"), str):
            add("invalid:tool", "invalid", repr(t))
        elif t.get("version") is None:
            add(f"missing:tool_version:{t['name']}", "missing" if profile["tools"] else "info",
                t.get("unavailable", ""))
        elif not isinstance(t["version"], str):
            add(f"invalid:tool_version:{t['name']}", "invalid")

    # seed
    seed = record.get("seed")
    test_cfg = (record.get("test") or {}).get("config") if isinstance(record.get("test"), dict) else None
    directed = isinstance(test_cfg, dict) and test_cfg.get("directed") is True
    if seed is None:
        if profile["seed"] and directed:
            # a fixed program has no seed; the declaration is part of the
            # hashed test config, so a re-run must declare the same
            add("info:seed_not_applicable", "info", "test.config.directed is true")
        elif profile["seed"]:
            add("missing:seed", "missing")
    elif not _is_int(seed) or seed < 0:
        add("invalid:seed", "invalid", repr(seed))

    # artifacts
    arts = record.get("artifacts")
    if not isinstance(arts, list):
        add("invalid:artifacts", "invalid", "artifacts must be a list")
        arts = []
    seen: Dict[Any, Optional[str]] = {}
    roles: Dict[str, int] = {}
    good: List[Dict[str, Any]] = []
    for a in arts:
        if not isinstance(a, dict):
            add("invalid:artifact", "invalid", repr(a))
            continue
        path, role, h = a.get("path"), a.get("role"), a.get("sha256")
        try:
            m.safe_relpath(path)
        except m.RecordError as exc:
            add("invalid:artifact.path", "invalid", str(exc))
            continue
        if a.get("base", "run") not in m.BASES:
            add(f"invalid:artifact.base:{path}", "invalid", repr(a.get("base")))
            continue
        if role not in m.ROLES:
            add(f"invalid:artifact.role:{path}", "invalid", repr(role))
            continue
        if h is None:
            add(f"missing:artifact_hash:{path}", "missing" if a.get("required", True) else "info",
                a.get("unavailable", ""))
        elif not isinstance(h, str) or not m.HEX64.match(h):
            add(f"invalid:artifact_hash:{path}", "invalid", repr(h))
            continue
        else:
            good.append(a)
            roles[role] = roles.get(role, 0) + 1
        key = m.artifact_key(a)
        if key in seen and seen[key] is not None and h is not None and seen[key] != h:
            add(f"contradiction:artifact:{path}", "contradiction", "one path recorded with two hashes")
        seen.setdefault(key, h)
    for role, need in profile.get("roles", {}).items():
        if roles.get(role, 0) < need:
            add(f"missing:artifacts.{role}", "missing", f"need {need} hashed {role} artifact(s)")

    # execution and outcome
    ex = record.get("execution") if isinstance(record.get("execution"), dict) else {}
    times = {}
    for key in ("started_at", "ended_at"):
        v = ex.get(key)
        if v is None:
            if profile["exit"]:
                add(f"missing:execution.{key}", "missing")
            continue
        try:
            times[key] = m.parse_utc(v)
        except (ValueError, TypeError):
            add(f"invalid:execution.{key}", "invalid", repr(v))
    if len(times) == 2 and times["ended_at"] < times["started_at"]:
        add("invalid:execution.order", "invalid", "ended before it started")

    exit_status, observer = ex.get("exit_status"), ex.get("observed_by")
    outcome = ex.get("outcome")
    if exit_status is not None and not _is_int(exit_status):
        add("invalid:execution.exit_status", "invalid", repr(exit_status))
        exit_status = None
    observed = exit_status is not None and observer in OBSERVERS
    if exit_status is None and profile["exit"] and observer != "engine_error":
        add("missing:execution.exit_status", "missing")
    if exit_status is not None and observer not in OBSERVERS:
        add("unsupported:execution.exit_status", "unsupported",
            f"exit status not observed by a producer (observed_by={observer!r})")
    if outcome is not None:
        if outcome not in ("pass", "fail", "incomplete", "error"):
            add("invalid:execution.outcome", "invalid", repr(outcome))
        elif observed:
            want = m.outcome_for(exit_status, ex.get("exit_semantics", "posix"))
            if want != outcome:
                add("contradiction:outcome_vs_exit", "contradiction",
                    f"exit {exit_status} means {want!r}, record says {outcome!r}")
        elif observer != "engine_error":
            add("unsupported:execution.outcome", "unsupported", "outcome with no observed exit status")

    effective = outcome if observed else None
    for obs in ex.get("observations") or []:
        res = obs.get("result") if isinstance(obs, dict) else None
        if effective and res and res != effective:
            add(f"contradiction:observation:{obs.get('source', '?')}", "contradiction",
                f"{obs.get('source', '?')} indicates {res!r}; the run's outcome was {effective!r}"
                + (f" ({obs['detail']})" if obs.get("detail") else ""))
    claims = record.get("claims") if isinstance(record.get("claims"), list) else []
    for c in claims:
        res = c.get("result") if isinstance(c, dict) else None
        if res is None:
            continue
        if effective is None:
            add("unsupported:claim", "unsupported",
                f"{c.get('by', '?')} claims {res!r} with no execution evidence")
        elif res != effective:
            add("contradiction:claim", "contradiction",
                f"{c.get('by', '?')} claims {res!r}; the run's outcome was {effective!r}")

    for chk in record.get("independent_checks") or []:
        if not isinstance(chk, dict):
            add("invalid:independent_check", "invalid", repr(chk))
            continue
        res = chk.get("result")
        if effective and res and res != effective:
            sev = "warning" if chk.get("kind") == "ai" else "contradiction"
            add("contradiction:independent_check", sev,
                f"{chk.get('checker', '?')} found {res!r}; the run's outcome was {effective!r}")

    # evidence references (reports cite records)
    refs = record.get("evidence_refs") or []
    if len(refs) < profile.get("evidence_refs", 0):
        add("missing:evidence_refs", "missing", "a report must cite the records it rests on")
    if lookup is not None:
        for ref in refs:
            rid = ref.get("execution_id") if isinstance(ref, dict) else None
            target = lookup(rid) if rid else None
            if target is None:
                add(f"missing:evidence_ref:{rid}", "missing", "cited record not in the store")
            elif ref.get("record_digest") and ref["record_digest"] != target.get("record_digest"):
                add(f"invalid:evidence_ref:{rid}", "invalid", "cited record differs from the one cited")

    # artifact integrity against files on disk
    integrity = "unchecked"
    bases = m.base_dirs(base_dir)
    if bases:
        integrity = "intact"
        for a in good:
            try:
                p = m.resolve_artifact(bases, a)
            except m.RecordError as exc:
                add("invalid:artifact.path", "invalid", str(exc))
                integrity = "broken"
                continue
            if p is None:
                add(f"unchecked:artifact:{a['path']}", "info",
                    f"no directory given for base {a.get('base', 'run')!r}")
                if integrity == "intact":
                    integrity = "incomplete"
                continue
            if not p.is_file():
                sev = "missing" if a.get("required", True) else "info"
                add(f"missing:artifact_file:{a['path']}", sev, "not found")
                if sev == "missing" and integrity == "intact":
                    integrity = "incomplete"
            elif m.sha256_file(p) != a["sha256"]:
                add(f"invalid:artifact_modified:{a['path']}", "invalid", "content differs from the record")
                integrity = "broken"

    worst = COMPLETE
    for f in out:
        s = _STATE_OF.get(f.severity)
        if s and _ORDER.index(s) < _ORDER.index(worst):
            worst = s
    return ValidationResult(worst, out, integrity, activity if isinstance(activity, str) else None)
