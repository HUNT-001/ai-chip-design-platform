"""Incremental verification: reuse an earlier test result only when its whole execution identity matches.

    ident = identity(test, repo, design, probe)          # before running anything
    hit = Cache(root).lookup(ident, repo)                # REUSE or REJECT/MISS, with reasons
    Cache(root).put(ident, test_id, records, run_dirs)   # after a run that reached verdicts

The identity of one catalog test (a chain of Day 14 stages) is the sha256 of
the canonical JSON of every input that can change its result:

* each stage's kind, arguments, seed and check, and the exact command
  ``vcampaign.stages.command_for`` would run (placeholders kept)
* the sha256 of every repository file the stages read (RTL, testbench, drivers),
  read from the checkout being verified
* the version string of every tool the stages need (as ``vcampaign.tools.probe``
  reports it) and the adapter version
* the design parameters, the Python version, OS and machine

Not in the identity (they cannot change a verdict that was reached): stage
timeouts and resource limits.  A run that ended without a verdict is never
cached, so a limit that cut a run short cannot be reused as a result.

``lookup`` does not trust the key alone.  A hit is reused only if: the entry's
own digest verifies; its stored inputs equal the current inputs field by field;
every stage has a sealed record whose VOE (``ava_evidence.trust``) assessment
is intact, complete and has an observed verdict, re-hashing the cached run
directory and the *current* repository files; and the recorded tool versions
equal the probe.  Anything else is rejected with the reason, and the test runs.
A reused result is an execution result only: campaign assessments are always
recomputed.
"""
from __future__ import annotations

import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ava_evidence import manifest as M
from ava_evidence import trust as TR

SCHEMA = "ava-vplan-cache/1.0"
IDENTITY_SCHEMA = "ava-vplan-identity/1.0"
ACCEPT_OVERALL = {"SUPPORTED", "VERIFIED", "FAILED"}       # trust levels a reused result may have
REJECT_REASONS = ("miss", "corrupt_entry", "inputs_differ", "missing_record", "record_invalid",
                  "artifact_changed", "no_verdict", "tool_version_differs", "incomplete_entry")


def _sha_file(repo: Path, rel: str) -> Optional[str]:
    p = Path(repo) / rel
    return M.sha256_file(p) if p.is_file() else None


def identity(test: Dict[str, Any], repo: Path, design: Dict[str, Any],
             probe: Callable[[str], Dict[str, Any]]) -> Dict[str, Any]:
    """The canonical identity of one catalog test at the checkout ``repo``."""
    from ..vcampaign import stages as ST
    from ..vcampaign import tools as T
    stages = []
    files: Dict[str, Optional[str]] = {}
    tools: Dict[str, Optional[str]] = {}
    for st in test["stages"]:
        cmd = ST.command_for(st)
        for rel in cmd["repo_sources"]:
            files[rel] = _sha_file(repo, rel)
        for name in ST.KINDS[st["kind"]]["tools"]:
            tools[name] = probe(name).get("version")
        stages.append({"id": st["id"], "kind": st["kind"], "args": st.get("args") or {}, "seed": st.get("seed"),
                       "check": st.get("check"), "requires": sorted(st.get("requires") or []),
                       "command": cmd["command"], "inputs": cmd.get("inputs") or [],
                       "write": cmd.get("write") or {}})
    inputs = {"schema": IDENTITY_SCHEMA, "test": test["id"], "stages": stages,
              "repo_files": dict(sorted(files.items())), "tools": dict(sorted(tools.items())),
              "adapter": T.ADAPTER_VERSION, "design_params": (design or {}).get("params") or {},
              "environment": {"python": platform.python_version(), "implementation": sys.implementation.name,
                              "os": platform.system(), "machine": platform.machine()}}
    missing = sorted(k for k, v in files.items() if v is None)
    return {"key": M.sha256_bytes(M.canonical_json(inputs)), "inputs": inputs, "missing_files": missing,
            "complete": not missing and all(tools.values())}


def explain_difference(a: Dict[str, Any], b: Dict[str, Any], prefix: str = "") -> List[str]:
    """Paths of fields that differ between two identity input documents."""
    out: List[str] = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{prefix}{k}")
            else:
                out += explain_difference(a[k], b[k], f"{prefix}{k}.")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += explain_difference(x, y, f"{prefix}{i}.")
    elif a != b:
        out.append(prefix.rstrip("."))
    return out


class Cache:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _dir(self, key: str) -> Path:
        if not (isinstance(key, str) and len(key) == 64 and all(c in "0123456789abcdef" for c in key)):
            raise ValueError("cache key must be a sha256 hex digest")
        return self.root / key[:2] / key

    def put(self, ident: Dict[str, Any], test_id: str, records: List[Dict[str, Any]],
            run_dirs: Dict[str, Path], campaign_id: Optional[str] = None) -> Optional[Path]:
        """Store a test's result.  Refuses (returns None) unless every stage has a record with a verdict."""
        stages = [s["id"] for s in ident["inputs"]["stages"]]
        by_stage = {(r.get("test") or {}).get("id"): r for r in records}
        if not ident["complete"] or set(stages) - set(by_stage):
            return None
        for sid in stages:
            ex = by_stage[sid].get("execution") or {}
            if ex.get("outcome") not in ("pass", "fail") or ex.get("exit_status") is None:
                return None
        d = self._dir(ident["key"])
        if d.exists():
            shutil.rmtree(d)
        (d / "records").mkdir(parents=True)
        for sid in stages:
            rec = by_stage[sid]
            eid = rec["execution_id"]
            (d / "records" / f"{eid}.json").write_bytes(M.dumps(rec))
            src = Path(run_dirs[eid])
            shutil.copytree(src, d / "runs" / eid, symlinks=False)
        entry = {"schema": SCHEMA, "key": ident["key"], "test": test_id, "inputs": ident["inputs"],
                 "stages": {sid: {"execution_id": by_stage[sid]["execution_id"],
                                  "record_digest": by_stage[sid]["record_digest"],
                                  "outcome": by_stage[sid]["execution"]["outcome"]} for sid in stages},
                 "campaign_id": campaign_id, "stored_at": datetime.now(timezone.utc).isoformat()}
        entry["entry_digest"] = M.sha256_bytes(M.canonical_json(entry))
        (d / "entry.json").write_text(json.dumps(entry, indent=1, sort_keys=True), encoding="utf-8")
        return d

    def lookup(self, ident: Dict[str, Any], repo: Path) -> Dict[str, Any]:
        key = ident["key"]
        d = self._dir(key)
        out: Dict[str, Any] = {"key": key, "test": ident["inputs"]["test"], "decision": "REJECT", "reasons": []}
        ep = d / "entry.json"
        if not ep.is_file():
            out.update(decision="MISS", reasons=["miss: no entry for this identity"])
            return out
        try:
            entry = json.loads(ep.read_text(encoding="utf-8"))
            claimed = entry.pop("entry_digest")
            if M.sha256_bytes(M.canonical_json(entry)) != claimed:
                raise ValueError("entry digest does not verify")
        except (ValueError, KeyError, TypeError) as exc:
            out["reasons"].append(f"corrupt_entry: {exc}")
            return out
        if entry.get("key") != key or entry.get("inputs") != ident["inputs"]:
            diff = explain_difference(entry.get("inputs") or {}, ident["inputs"])
            out["reasons"].append("inputs_differ: " + ", ".join(diff[:8]))
            return out
        if not ident["complete"]:
            out["reasons"].append("incomplete_entry: the current identity is missing files or tool versions: "
                                  + ", ".join(ident["missing_files"][:5]))
            return out
        results = {}
        for sid in [s["id"] for s in ident["inputs"]["stages"]]:
            st = (entry.get("stages") or {}).get(sid)
            if not st:
                out["reasons"].append(f"incomplete_entry: no stage {sid}")
                return out
            rp = d / "records" / f"{st['execution_id']}.json"
            if not rp.is_file():
                out["reasons"].append(f"missing_record: {st['execution_id']}")
                return out
            try:
                rec = json.loads(rp.read_bytes())
            except ValueError:
                out["reasons"].append(f"record_invalid: {st['execution_id']} is not JSON")
                return out
            if rec.get("record_digest") != st["record_digest"]:
                out["reasons"].append(f"record_invalid: {st['execution_id']} digest differs from the entry")
                return out
            a = TR.assess(rec, base_dir={"run": d / "runs" / st["execution_id"], "repo": Path(repo)})
            if a.evidence_integrity != "INTACT":
                out["reasons"].append(f"artifact_changed: {st['execution_id']} integrity {a.evidence_integrity} "
                                      f"({'; '.join(a.reasons[:3])})")
                return out
            if a.overall not in ACCEPT_OVERALL or a.evidence_completeness != "COMPLETE":
                out["reasons"].append(f"record_invalid: {st['execution_id']} VOE {a.overall} ({a.rule})")
                return out
            if a.execution_outcome not in ("PASSED", "FAILED"):
                out["reasons"].append(f"no_verdict: {st['execution_id']} {a.execution_outcome}")
                return out
            rtools = {t.get("name"): t.get("version") for t in rec.get("tools") or []}
            for name, ver in ident["inputs"]["tools"].items():
                if name in rtools and rtools[name] != ver:
                    out["reasons"].append(f"tool_version_differs: {name} {rtools[name]!r} vs {ver!r}")
                    return out
            results[sid] = {"execution_id": st["execution_id"], "outcome": rec["execution"]["outcome"],
                            "voe": a.overall, "integrity": a.evidence_integrity, "record": rec,
                            "run_dir": str(d / "runs" / st["execution_id"])}
        out.update(decision="REUSE", reasons=["identity, records, artifacts and tool versions verified"],
                   results=results, reused_from=entry.get("campaign_id"),
                   outcome="fail" if any(r["outcome"] == "fail" for r in results.values()) else "pass",
                   scope="execution results only; the campaign assessment is recomputed")
        return out
