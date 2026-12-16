"""python -m ava_evidence <command> ...   (run from the repository root)

  record     run a command and write its sealed execution record
  validate   check a record (and its files, with --run-dir / --repo)
  assess     categorical trust assessment of a record
  migrate    build a record from an AVA run directory or replay evidence.json
  store-put  add records (and their files) to a store
  export     write a transfer bundle (zip) of stored records
  import     read a bundle into a store, re-checking every hash
  package    write a reproducibility package for a record
  reproduce  re-run a package and record the attempt (needs --yes)

Exit: 0 success; 2 the record is not COMPLETE / not assessed as asked / the
step was refused; 1 bad usage or unreadable input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from . import manifest as m
from . import repro
from . import trust as t
from . import validate as v
from .ava_adapter import migrate
from .store import EvidenceStore


def _bases(a) -> Optional[Dict[str, Path]]:
    b: Dict[str, Path] = {}
    if getattr(a, "run_dir", None):
        b["run"] = Path(a.run_dir)
    if getattr(a, "repo", None):
        b["repo"] = Path(a.repo)
    return b or None


def _load(path: str) -> Dict[str, Any]:
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"{path}: not a JSON object")
    return obj


def _emit(obj: Any) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, sort_keys=True, default=str) + "\n")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m ava_evidence", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("record", help="run a command and record it")
    r.add_argument("--activity", required=True, choices=m.ACTIVITIES)
    r.add_argument("--test-id", required=True)
    r.add_argument("--execution-id")
    r.add_argument("--campaign")
    r.add_argument("--seed", type=int)
    r.add_argument("--config", default="{}", help="test config as a JSON object")
    r.add_argument("--workdir", required=True)
    r.add_argument("--repo")
    for flag in ("input", "output", "source", "repo-source", "repo-input"):
        r.add_argument(f"--{flag}", action="append", default=[])
    r.add_argument("--tool", action="append", default=[],
                   help="tool name to version-query with --version, e.g. verilator")
    r.add_argument("--exit-semantics", default="posix", choices=["posix", "ava"])
    r.add_argument("--timeout", type=float)
    r.add_argument("--out", required=True)
    r.add_argument("command", nargs=argparse.REMAINDER)

    for name in ("validate", "assess"):
        s = sub.add_parser(name)
        s.add_argument("record")
        s.add_argument("--run-dir")
        s.add_argument("--repo")
        s.add_argument("--store")

    s = sub.add_parser("migrate")
    s.add_argument("path")
    s.add_argument("--repo")
    s.add_argument("--out", required=True)

    s = sub.add_parser("store-put")
    s.add_argument("store")
    s.add_argument("records", nargs="+")
    s.add_argument("--run-dir")
    s.add_argument("--repo")

    s = sub.add_parser("export")
    s.add_argument("store")
    s.add_argument("bundle")
    s.add_argument("ids", nargs="+")

    s = sub.add_parser("import")
    s.add_argument("store")
    s.add_argument("bundle")
    s.add_argument("--label", default="")

    s = sub.add_parser("package")
    s.add_argument("record")
    s.add_argument("out_dir")
    s.add_argument("--run-dir", required=True)
    s.add_argument("--repo")

    s = sub.add_parser("reproduce")
    s.add_argument("package")
    s.add_argument("--workdir", required=True)
    s.add_argument("--repo")
    s.add_argument("--store")
    s.add_argument("--timeout", type=float)
    s.add_argument("--yes", action="store_true", help="actually run the recorded command")

    a = p.parse_args(argv)
    try:
        return _dispatch(a)
    except (OSError, ValueError, m.RecordError) as exc:
        # ASCII-escaped, so an unencodable path cannot change the exit code (#147)
        sys.stderr.write(f"error: {exc}\n".encode("ascii", "backslashreplace").decode("ascii"))
        return 1


def _dispatch(a) -> int:
    if a.cmd == "record":
        cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
        if not cmd:
            raise ValueError("give the command after --")
        rec = m.new_record(activity=a.activity, test_id=a.test_id, execution_id=a.execution_id,
                           campaign_id=a.campaign, seed=a.seed, test_config=json.loads(a.config))
        rec = m.run_and_record(rec, cmd, Path(a.workdir), inputs=a.input, outputs=a.output,
                               sources=a.source, repo=Path(a.repo) if a.repo else None,
                               repo_sources=a.repo_source, repo_inputs=a.repo_input,
                               tools=[m.tool_version(n) for n in a.tool],
                               timeout=a.timeout, exit_semantics=a.exit_semantics)
        Path(a.out).write_bytes(m.dumps(rec))
        _emit({"execution_id": rec["execution_id"], "outcome": rec["execution"]["outcome"],
               "exit_status": rec["execution"]["exit_status"], "record": a.out})
        return 0
    if a.cmd in ("validate", "assess"):
        rec = _load(a.record)
        store = EvidenceStore(Path(a.store)) if a.store else None
        if a.cmd == "validate":
            res = v.validate(rec, base_dir=_bases(a), lookup=store.get if store else None)
            _emit(res.to_dict())
            return 0 if res.state == v.COMPLETE else 2
        res = t.assess(rec, base_dir=_bases(a), store=store)
        _emit(res.to_dict())
        return 0 if res.overall in (t.SUPPORTED, t.VERIFIED) else 2
    if a.cmd == "migrate":
        rec, report = migrate(Path(a.path), Path(a.repo) if a.repo else None)
        Path(a.out).write_bytes(m.dumps(rec))
        _emit(report)
        return 0
    if a.cmd == "store-put":
        st = EvidenceStore(Path(a.store))
        out = {}
        for f in a.records:
            rec = _load(f)
            out[rec.get("execution_id")] = st.put(rec)
            if _bases(a):
                st.add_artifacts(rec, _bases(a))
        _emit(out)
        return 0
    if a.cmd == "export":
        _emit(EvidenceStore(Path(a.store)).export_bundle(a.ids, Path(a.bundle)))
        return 0
    if a.cmd == "import":
        rep = EvidenceStore(Path(a.store)).import_bundle(Path(a.bundle), a.label)
        _emit(rep)
        return 2 if rep["refused"] else 0
    if a.cmd == "package":
        pkg = repro.build_package(_load(a.record), _bases(a), Path(a.out_dir))
        _emit({"status": pkg["status"], "gaps": pkg["gaps"], "package": a.out_dir})
        return 0 if pkg["status"] == "READY" else 2
    if a.cmd == "reproduce":
        res = repro.reproduce(Path(a.package), Path(a.workdir),
                              repo=Path(a.repo) if a.repo else None,
                              store=EvidenceStore(Path(a.store)) if a.store else None,
                              confirm=a.yes, timeout=a.timeout)
        _emit(res)
        return 0 if res.get("comparison") == "match" else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
