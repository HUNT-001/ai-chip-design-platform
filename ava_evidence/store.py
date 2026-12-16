"""A local evidence store, and bundles to move records between machines.

Layout under the store root::

    records/<execution_id>.json     the sealed record, byte-for-byte canonical
    artifacts/<sha256>              content-addressed artifact copies
    imports/<execution_id>.json     where an imported record came from

Rules:

* a record is stored only if it is sealed and its digest still matches
* an execution_id is written once; the same id with a different digest is a
  DuplicateExecutionId, the same id with the same digest is a no-op
* writes are atomic and never clobber (temp file + hard link)
* ids and artifact names are pattern-checked before they touch a path, and
  artifact paths are resolved and refused if they leave their base
* a bundle is a zip whose members must match three exact name patterns;
  anything else (absolute names, ``..``, links, unknown files) is refused,
  every hash is re-checked on import, and the record itself is not modified:
  where it came from is written beside it, so its digest still verifies
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional

from . import manifest as m

BUNDLE_SCHEMA = "ava-evidence-bundle/1.0"
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_BUNDLE_BYTES = 4 * 1024 * 1024 * 1024
MAX_MEMBERS = 100_000
_RECORD_MEMBER = re.compile(r"^records/([A-Za-z0-9][A-Za-z0-9._-]{5,127})\.json$")
_ARTIFACT_MEMBER = re.compile(r"^artifacts/([0-9a-f]{64})$")


class StoreError(ValueError):
    pass


class DuplicateExecutionId(StoreError):
    pass


def _write_new(path: Path, data: bytes) -> bool:
    """Create ``path`` with ``data`` atomically; False if it already exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            return False
        except OSError:                       # no hard links: exclusive create
            try:
                with open(path, "xb") as f:
                    f.write(data)
            except FileExistsError:
                return False
        return True
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


class EvidenceStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.records_dir = self.root / "records"
        self.artifacts_dir = self.root / "artifacts"
        self.imports_dir = self.root / "imports"

    # records ---------------------------------------------------------------
    def _record_path(self, eid: Any) -> Optional[Path]:
        if not isinstance(eid, str) or not m.EXEC_ID.match(eid):
            return None
        return self.records_dir / f"{eid}.json"

    def put(self, record: Dict[str, Any]) -> str:
        path = self._record_path(record.get("execution_id"))
        if path is None:
            raise StoreError(f"bad execution_id {record.get('execution_id')!r}")
        dig = record.get("record_digest")
        if dig is None or dig != m.record_digest(record):
            raise StoreError("record is unsealed or was altered after sealing")
        if _write_new(path, m.dumps(record)):
            return "stored"
        existing = self.get(record["execution_id"])
        if existing is not None and existing.get("record_digest") == dig:
            return "exists"
        raise DuplicateExecutionId(
            f"execution_id {record['execution_id']} already holds a different record")

    def get(self, eid: Any) -> Optional[Dict[str, Any]]:
        path = self._record_path(eid)
        if path is None or not path.is_file():
            return None
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        return obj if isinstance(obj, dict) else None

    def ids(self) -> List[str]:
        if not self.records_dir.is_dir():
            return []
        return sorted(p.stem for p in self.records_dir.glob("*.json")
                      if m.EXEC_ID.match(p.stem))

    def records(self) -> Iterator[Dict[str, Any]]:
        for eid in self.ids():
            rec = self.get(eid)
            if rec is not None:
                yield rec

    def reproductions_of(self, eid: str) -> List[Dict[str, Any]]:
        return [r for r in self.records()
                if (r.get("reproduction") or {}).get("of") == eid and r.get("execution_id") != eid]

    def by_test(self, test_id: str) -> List[Dict[str, Any]]:
        return [r for r in self.records() if (r.get("test") or {}).get("id") == test_id]

    def import_origin(self, eid: str) -> Optional[Dict[str, Any]]:
        if self._record_path(eid) is None:
            return None
        p = self.imports_dir / f"{eid}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    # artifacts -------------------------------------------------------------
    def add_artifacts(self, record: Dict[str, Any], base_dir: m.Bases) -> Dict[str, str]:
        """Copy every hashed artifact of ``record`` into the content-addressed
        area, re-hashing each.  Returns ``base:path`` -> outcome."""
        out: Dict[str, str] = {}
        bases = m.base_dirs(base_dir)
        for a in record.get("artifacts") or []:
            h = a.get("sha256")
            rel = ":".join(m.artifact_key(a))
            if not h or not m.HEX64.match(h):
                out[rel] = "no hash"
                continue
            try:
                src = m.resolve_artifact(bases, a)
            except m.RecordError:
                out[rel] = "unsafe path"
                continue
            if src is None:
                out[rel] = "base not given"
                continue
            if not src.is_file():
                out[rel] = "missing"
                continue
            data = src.read_bytes()
            if m.sha256_bytes(data) != h:
                out[rel] = "modified"
                continue
            _write_new(self.artifacts_dir / h, data)
            out[rel] = "stored"
        return out

    def checkout(self, eid: str, dest: Path) -> Dict[str, Path]:
        """Rebuild a record's artifacts as ``dest/<base>/<path>``.  Returns the
        base directories to validate against; what could not be restored is
        simply absent, so validation reports it missing."""
        rec = self.get(eid)
        if rec is None:
            raise StoreError(f"no record {eid}")
        bases: Dict[str, Path] = {}
        for a in rec.get("artifacts") or []:
            h, rel, base = a.get("sha256"), a.get("path"), a.get("base", "run")
            if base not in m.BASES:
                continue
            bases[base] = Path(dest) / base
            src = self.artifacts_dir / h if h and m.HEX64.match(h) else None
            if src is None or not src.is_file():
                continue
            target = m.resolve_inside(bases[base], rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        for b in bases.values():
            b.mkdir(parents=True, exist_ok=True)
        return bases

    # bundles ---------------------------------------------------------------
    def export_bundle(self, ids: Iterable[str], dest: Path) -> Dict[str, Any]:
        ids = list(ids)
        manifest: Dict[str, Any] = {"bundle_schema": BUNDLE_SCHEMA, "records": {},
                                    "artifacts": {}}
        dest = Path(dest)
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for eid in ids:
                rec = self.get(eid)
                if rec is None:
                    raise StoreError(f"no record {eid}")
                z.writestr(f"records/{eid}.json", m.dumps(rec))
                manifest["records"][eid] = rec["record_digest"]
                for a in rec.get("artifacts") or []:
                    h = a.get("sha256")
                    p = self.artifacts_dir / h if h and m.HEX64.match(h) else None
                    if p is not None and p.is_file() and h not in manifest["artifacts"]:
                        z.write(p, f"artifacts/{h}")
                        manifest["artifacts"][h] = p.stat().st_size
            z.writestr("bundle.json", m.dumps(manifest))
        return {"bundle": str(dest), "sha256": m.sha256_file(dest), **manifest}

    def import_bundle(self, src: Path, label: str = "") -> Dict[str, Any]:
        """Import a bundle.  Nothing in it is trusted until re-hashed."""
        src = Path(src)
        report: Dict[str, Any] = {"stored": [], "exists": [], "refused": {},
                                  "artifacts": {"stored": 0, "refused": {}}}
        bundle_sha = m.sha256_file(src)
        with zipfile.ZipFile(src) as z:
            infos = z.infolist()
            if len(infos) > MAX_MEMBERS:
                raise StoreError("bundle has too many members")
            if sum(i.file_size for i in infos) > MAX_BUNDLE_BYTES:
                raise StoreError("bundle expands past the size limit")
            names = {i.filename: i for i in infos}
            for i in infos:
                is_link = (i.external_attr >> 16) & 0o170000 == 0o120000
                ok = i.filename == "bundle.json" or _RECORD_MEMBER.match(i.filename) \
                    or _ARTIFACT_MEMBER.match(i.filename)
                if not ok or is_link or i.file_size > MAX_MEMBER_BYTES:
                    raise StoreError(f"bundle member refused: {i.filename!r}")
            if "bundle.json" not in names:
                raise StoreError("bundle.json missing")
            try:
                meta = json.loads(z.read("bundle.json"))
            except (ValueError, RecursionError) as exc:
                raise StoreError(f"bundle.json unreadable: {type(exc).__name__}") from exc
            if not isinstance(meta, dict):
                raise StoreError("bundle.json is not an object")
            if meta.get("bundle_schema") != BUNDLE_SCHEMA:
                raise StoreError(f"unsupported bundle schema {meta.get('bundle_schema')!r}")
            for name in names:
                mm = _ARTIFACT_MEMBER.match(name)
                if not mm:
                    continue
                data = z.read(name)
                if m.sha256_bytes(data) != mm.group(1):
                    report["artifacts"]["refused"][mm.group(1)] = "content does not match its name"
                    continue
                _write_new(self.artifacts_dir / mm.group(1), data)
                report["artifacts"]["stored"] += 1
            for name in sorted(names):
                mm = _RECORD_MEMBER.match(name)
                if not mm:
                    continue
                eid = mm.group(1)
                try:
                    rec = json.loads(z.read(name))
                except (ValueError, RecursionError):
                    report["refused"][eid] = "not JSON"
                    continue
                if not isinstance(rec, dict) or rec.get("execution_id") != eid:
                    report["refused"][eid] = "file name and execution_id differ"
                    continue
                if (meta.get("records") or {}).get(eid) != rec.get("record_digest"):
                    report["refused"][eid] = "digest differs from bundle.json"
                    continue
                try:
                    outcome = self.put(rec)
                except StoreError as exc:
                    report["refused"][eid] = str(exc)
                    continue
                report[outcome].append(eid)
                if outcome == "stored":
                    _write_new(self.imports_dir / f"{eid}.json", m.dumps({
                        "execution_id": eid, "record_digest": rec["record_digest"],
                        "imported_at": m.utc_now(), "bundle_sha256": bundle_sha,
                        "label": label}))
        return report
