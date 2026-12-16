"""Evidence intake — how VOE takes in AVA execution records.

AVA writes records (``ava-evidence/1.x``, EVIDENCE_MANIFEST_SPEC.md); VOE
reads them.  Neither imports the other: the contract is the record format
plus the ``ava_evidence`` library that validates and assesses it.

Intake keeps the kernel's witness discipline:

* every record is validated and assessed on the way in; the assessment is
  never stored, it is recomputed from the evidence each time it is asked for,
  so it cannot drift from what the files say
* failed, incomplete and contradictory records are stored and stay
  inspectable; only records that cannot be trusted as records at all
  (unsealed, altered, unknown major version) go to quarantine, with a reason
* ``witnesses`` are in the kernel's own stamped form (``path#sha256:<16 hex>``,
  as ``evidence_channels.verify_witness`` checks them), issued only for files
  whose full SHA-256 still matches the record
* ``to_voe_evidence`` says ``pass`` only for SUPPORTED or VERIFIED; anything
  less is ``unsupported``, which the workers already treat as no evidence
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ava_evidence import manifest as m          # noqa: E402
from ava_evidence import trust as t             # noqa: E402
from ava_evidence import validate as v          # noqa: E402
from ava_evidence.store import EvidenceStore, StoreError  # noqa: E402

CONTRACT_MAJOR = "ava-evidence/1."


@dataclass
class IntakeResult:
    execution_id: Optional[str]
    accepted: bool
    stored: str = ""                    # stored | exists | quarantined
    reason: str = ""
    validation: Dict[str, Any] = field(default_factory=dict)
    assessment: Dict[str, Any] = field(default_factory=dict)
    witnesses: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


class EvidenceIntake:
    def __init__(self, store_root: Path):
        self.store = EvidenceStore(Path(store_root))
        self.quarantine_dir = Path(store_root) / "quarantine"

    def _quarantine(self, raw: bytes, reason: str) -> str:
        digest = m.sha256_bytes(raw)
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        (self.quarantine_dir / f"{digest}.json").write_bytes(raw)
        (self.quarantine_dir / f"{digest}.reason.txt").write_text(reason + "\n", encoding="utf-8")
        return digest

    def ingest(self, record: Any, base_dir: m.Bases = None) -> IntakeResult:
        """Validate, store, assess.  ``record`` is a dict or a path to one."""
        if isinstance(record, (str, Path)):
            raw = Path(record).read_bytes()
            try:
                record = json.loads(raw)
            except (ValueError, RecursionError):
                self._quarantine(raw, "not JSON")
                return IntakeResult(None, False, "quarantined", "not JSON")
        try:
            raw = m.canonical_json(record)
        except m.RecordError as exc:
            return IntakeResult(None, False, "", f"not serialisable: {exc}")
        eid = record.get("execution_id") if isinstance(record, dict) else None
        schema = record.get("schema") if isinstance(record, dict) else None
        if not isinstance(schema, str) or not schema.startswith(CONTRACT_MAJOR):
            why = f"unsupported contract {schema!r}; VOE reads {CONTRACT_MAJOR}x"
            self._quarantine(raw, why)
            return IntakeResult(eid, False, "quarantined", why)
        val = v.validate(record, base_dir=base_dir, lookup=self.store.get)
        try:
            stored = self.store.put(record)
        except StoreError as exc:
            self._quarantine(raw, str(exc))
            return IntakeResult(eid, False, "quarantined", str(exc), val.to_dict())
        if base_dir is not None:
            self.store.add_artifacts(record, base_dir)
        a = t.assess(record, base_dir=base_dir, store=self.store, validation=val)
        return IntakeResult(eid, True, stored, "", val.to_dict(), a.to_dict(),
                            self.witnesses(record, base_dir))

    # lookups -------------------------------------------------------------------
    def lookup(self, eid: str) -> Optional[Dict[str, Any]]:
        return self.store.get(eid)

    def assessment(self, eid: str, base_dir: m.Bases = None) -> Optional[t.Assessment]:
        """Recomputed from the evidence.  Without ``base_dir`` the artifacts are
        checked against the store's own copies."""
        rec = self.store.get(eid)
        if rec is None:
            return None
        if base_dir is None and self.store.artifacts_dir.is_dir():
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                bases = self.store.checkout(eid, Path(td))
                return t.assess(rec, base_dir=bases, store=self.store)
        return t.assess(rec, base_dir=base_dir, store=self.store)

    def evidence(self, eid: str) -> List[Dict[str, Any]]:
        rec = self.store.get(eid) or {}
        out = []
        for a in rec.get("artifacts") or []:
            h = a.get("sha256")
            cas = self.store.artifacts_dir / h if h and m.HEX64.match(h) else None
            out.append({"path": a.get("path"), "base": a.get("base", "run"),
                        "role": a.get("role"), "sha256": h,
                        "stored_copy": str(cas) if cas is not None and cas.is_file() else None})
        return out

    def report(self, eid: str) -> Optional[Dict[str, Any]]:
        """Everything VOE knows about one execution, linked to its files."""
        rec = self.store.get(eid)
        if rec is None:
            return None
        a = self.assessment(eid)
        return {"execution_id": eid, "record_digest": rec.get("record_digest"),
                "test": (rec.get("test") or {}).get("id"), "activity": rec.get("activity"),
                "assessment": a.to_dict() if a else None,
                "evidence": self.evidence(eid),
                "imported_from": self.store.import_origin(eid),
                "migrated_from": (rec.get("lineage") or {}).get("migrated_from")}

    # the kernel's view -----------------------------------------------------------
    @staticmethod
    def witnesses(record: Dict[str, Any], base_dir: m.Bases,
                  roles: Optional[tuple] = None) -> List[str]:
        bases = m.base_dirs(base_dir)
        out: List[str] = []
        for a in record.get("artifacts") or []:
            h = a.get("sha256")
            if not h or not m.HEX64.match(h) or (roles and a.get("role") not in roles):
                continue
            try:
                p = m.resolve_artifact(bases, a)
            except m.RecordError:
                continue
            if p is not None and p.is_file() and m.sha256_file(p) == h:
                out.append(f"{p}#sha256:{h[:16]}")
        return out

    def to_voe_evidence(self, eid: str, base_dir: m.Bases = None) -> Optional[Dict[str, Any]]:
        """Fields for ``evidence_channels.Evidence``: channel, status, witness,
        detail.  The witness is the first intact output file; with no intact
        output there is no witness and the status is ``unsupported``."""
        rec = self.store.get(eid)
        if rec is None:
            return None
        a = self.assessment(eid, base_dir)
        outs = self.witnesses(rec, base_dir, roles=("output",))
        if not outs:
            status = "unsupported"
        elif a.overall in (t.SUPPORTED, t.VERIFIED):
            status = "pass"
        elif a.overall == t.FAILED:
            status = "fail"
        else:
            status = "unsupported"
        return {"channel": "formal" if rec.get("activity") == "formal" else "sim",
                "status": status, "witness": outs[0] if status != "unsupported" else "",
                "detail": f"{a.overall} ({a.rule}); record {str(rec.get('record_digest'))[:16]}"}
