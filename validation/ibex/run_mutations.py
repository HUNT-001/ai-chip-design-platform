#!/usr/bin/env python3
"""Run the mutation table on real Ibex/Spike pairs, through both comparators (#203, C2).

For each program, PAIR_DIR holds `<program>.ibex.jsonl` and
`<program>.spike.jsonl`, as the converters write them; with --channel rvfi,
`<program>.rvfi.jsonl` and `<program>.spike_rvfi.jsonl`.  Every row of the
mutation table (`ROWS` in tests/test_comparator_mutation_table.py, with the
length rows from `_length_rows` in tests/test_ibex_comparator_validation.py)
is applied to the raw pair, and each mutant goes through compare.py's
`orchestrator` and `agent_d` with Ibex's declared halt (`IBEX_RTL_ENDED`) and
no --skip-fields.  The rows are imported, never copied here.

Per (program, row, comparator) the class is:

  detected       exit 1, and only exit 1
  missed         exit 0 or 3 ("could not compare" is not detection)
  inexpressible  the row is in INEXPRESSIBLE: the Ibex trace never carries the
                 field it changes.  It is not run and never counts as detected.
  error          the comparator gave no verdict (another exit, or a crash)
  not_applicable (RVFI only) neither log holds a record of the kind the row
                 changes (RECORD_KINDS), so there is no mutant to run

INEXPRESSIBLE is the text trace's list and is not consulted for RVFI, whose
header lists those fields.  A row that cannot be expressed for any other
reason, an unlisted field included, is an error on either channel.

The unmutated pair is run too and recorded as `base` (C1).

Exit: 0 if every row is detected, inexpressible, not_applicable or named in
--allowed-misses;
1 if any other row is missed; 3 if any pair could not be run (a missing or
unreadable log), a comparator gave no verdict, or a row that INEXPRESSIBLE
does not name could not be expressed on a pair.  3 outranks 1.  A pair that
cannot be run is recorded with its error and is never a miss or a detection.

The JSON has sorted keys, no timestamps and no paths, so two runs on the same
inputs from different directories are byte-identical (C6).

Usage: run_mutations.py PROGRAM... --dir PAIR_DIR --spike SPIKE -o OUT.json
                        [--channel text|rvfi] [--allowed-misses ROW:COMPARATOR ...]
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from AGENT_A.commitlog_header import IDENTITY_FIELDS  # noqa: E402

HERE = Path(__file__).resolve().parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cmp_ = _load("ibex_compare_c2", HERE / "compare.py")
#: The round-1 module: INEXPRESSIBLE, _length_rows and, through it, the table.
_val = _load("ibex_comparator_validation_c2",
             REPO_ROOT / "tests" / "test_ibex_comparator_validation.py")
table = _val.table
INEXPRESSIBLE: Dict[str, str] = _val.INEXPRESSIBLE

COMPARATORS = ("orchestrator", "agent_d")
ORCH_EXIT = {"pass": 0, "mismatch": 1, "incomplete": 3}
#: channel -> the (RTL, ISS) file suffixes of a program's pair.
CHANNELS = {"text": ("ibex.jsonl", "spike.jsonl"),
            "rvfi": ("rvfi.jsonl", "spike_rvfi.jsonl")}


def _writes_register(i, e):
    return bool(e.get("regs"))


def _stores(i, e):
    return bool(e.get("mem_writes"))


def _traps(i, e):
    return bool(e.get("trap"))


def _writes_csr(i, e):
    return bool(e.get("csrs"))


#: row -> (field, kind, test of record i): the record the table's mutant looks
#: for.  A row not listed here is never not_applicable.
RECORD_KINDS = {
    **{row: ("regs", "register_write", _writes_register) for row in (
        "register_name", "first_register_value", "later_register_write", "missing_write_rtl",
        "missing_write_iss", "x0_nonzero_first", "x0_nonzero_not_first")},
    "extra_write": ("regs", "no_register_write", lambda i, e: not e.get("regs")),
    "csr_value": ("csrs", "csr_write", _writes_csr),
    "csr_missing_rtl": ("csrs", "csr_write", _writes_csr),
    "csr_name": ("csrs", "mscratch_write", lambda i, e: "mscratch" in (e.get("csrs") or {})),
    "trap_cause": ("trap", "trap", _traps),
    "trap_missing_rtl": ("trap", "trap", _traps),
    **{row: ("mem_writes", "store", _stores) for row in (
        "store_address", "store_data", "store_missing_rtl", "store_missing_iss",
        "store_dropped_declared")},
    # m_spurious_store looks from the fourth record on.
    "spurious_store_declared": ("mem_writes", "plain_record",
                                lambda i, e: i >= 3 and not e.get("mem_writes")
                                and not e.get("trap")),
}


def no_record_of_kind(rtl, iss, row: str) -> Optional[str]:
    """Why `row` is not applicable to this pair, or None.  Both headers must
    list the field (an unreported field proves nothing about the records) and
    neither log may hold a record of the kind."""
    if row not in RECORD_KINDS:
        return None
    field, kind, test = RECORD_KINDS[row]
    for header, records in (cmp_.split(rtl), cmp_.split(iss)):
        if field not in header["_header"]["fields_reported"]:
            return None
        if any(test(i, e) for i, e in enumerate(records)):
            return None
    return f"no_record:{kind}"


def all_rows() -> List[str]:
    return list(table.ROWS)


class PairError(Exception):
    """The pair cannot be run: a log is missing or unreadable."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_log(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        raise PairError(f"{path.name}: no such file")
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PairError(f"{path.name}: line {n} is not JSON: {exc.msg}") from None
        if not isinstance(rec, dict):
            raise PairError(f"{path.name}: line {n} is not a JSON object")
        out.append(rec)
    header, records = cmp_.split(out)
    if header is None or not isinstance(header["_header"].get("fields_reported"), list):
        raise PairError(f"{path.name}: no fields_reported header on its first line")
    if not records:
        raise PairError(f"{path.name}: no records under the header")
    return out


def _changed_fields(before: List[Dict[str, Any]], after: List[Dict[str, Any]]) -> set:
    """Record fields that differ between two logs; a record present on one side
    only counts with all of its fields."""
    changed = set()
    for i in range(max(len(before), len(after))):
        a = before[i] if i < len(before) else {}
        b = after[i] if i < len(after) else {}
        changed |= {k for k in set(a) | set(b) if a.get(k, a) != b.get(k, a)}
    return changed


def _mutant(rtl, iss, row: str):
    """(rtl, iss) for `row`, applied to fresh copies of the pair.  Raises
    ValueError saying why the row cannot be expressed on this pair."""
    (rh, rr), (ih, ir) = cmp_.split(copy.deepcopy(rtl)), cmp_.split(copy.deepcopy(iss))
    base = copy.deepcopy(rr)
    mutate = _val._length_rows(base).get(row) or table.ROWS[row][1]
    # As in round 1: the table's mutants pick a store by e["mem_writes"], and a
    # non-store's null there is "no store" under the header.
    view = [dict(e, mem_writes=e.get("mem_writes") or []) for e in base]
    before_r, before_i = copy.deepcopy(rr), copy.deepcopy(ir)
    try:
        mutate(rr, ir, view)
    except Exception as exc:   # the row needs something this pair does not hold
        raise ValueError(f"the mutant cannot be applied: {type(exc).__name__}: {exc}") from None
    if rr == ir or (rr == before_r and ir == before_i):
        raise ValueError("the mutant changes nothing")
    listed = set(rh["_header"]["fields_reported"]) | set(IDENTITY_FIELDS)
    unlisted = (_changed_fields(before_r, rr) | _changed_fields(before_i, ir)) - listed
    if unlisted:
        raise ValueError(f"the mutant changes {sorted(unlisted)}, which the Ibex header does not list")
    return cmp_.rejoin(rh, rr), cmp_.rejoin(ih, ir)


def _classify(exit_code: Optional[int]) -> str:
    if exit_code == 1:
        return "detected"
    if exit_code in (0, 3):
        return "missed"
    return "error"


def _run_orchestrator(rtl, iss, td: Path) -> Dict[str, Any]:
    try:
        res = cmp_.orchestrator(rtl, iss, td / "orch", cmp_.IBEX_RTL_ENDED)
    except Exception as exc:
        return {"class": "error", "error": f"{type(exc).__name__}: {exc}".replace(str(td), "<tmp>")}
    code = ORCH_EXIT.get(res["verdict"])
    return {"exit": code, "class": _classify(code), "verdict": res["verdict"],
            "findings": res["findings"], "unobserved": res["unobserved"]}


def _run_agent_d(rtl, iss, td: Path) -> Dict[str, Any]:
    try:
        res = cmp_.agent_d(rtl, iss, td, rtl_ended=cmp_.IBEX_RTL_ENDED)
    except Exception as exc:
        return {"class": "error", "error": f"{type(exc).__name__}: {exc}".replace(str(td), "<tmp>")}
    out = {"exit": res["exit"], "class": _classify(res["exit"]),
           "incomplete_reasons": res.get("incomplete_reasons", []),
           "mismatches": res.get("mismatches", []),
           "n_mismatches": res.get("n_mismatches")}
    if "stderr" in res:
        out["stderr"] = res["stderr"].replace(str(td), "<tmp>")
    return out


RUN = {"orchestrator": _run_orchestrator, "agent_d": _run_agent_d}


def _run_both(rtl, iss) -> Dict[str, Dict[str, Any]]:
    out = {}
    for c in COMPARATORS:
        with tempfile.TemporaryDirectory() as td:
            out[c] = RUN[c](rtl, iss, Path(td))
    return out


def run_pair(pair_dir: Path, prog: str, rows: Sequence[str],
             channel: str = "text") -> Dict[str, Any]:
    paths = {s: pair_dir / f"{prog}.{s}" for s in CHANNELS[channel]}
    try:
        rtl, iss = (_read_log(p) for p in paths.values())
    except (PairError, OSError, UnicodeDecodeError) as exc:
        return {"error": str(exc) if isinstance(exc, PairError) else f"{type(exc).__name__}"}
    rtl_fields = set(rtl[0]["_header"]["fields_reported"])
    out: Dict[str, Any] = {"inputs": {k: _sha256(p) for k, p in paths.items()},
                           "base": _run_both(rtl, iss), "rows": {}}
    for row in rows:
        if channel == "text" and row in INEXPRESSIBLE:
            field = INEXPRESSIBLE[row]
            if field in rtl_fields:
                why = f"INEXPRESSIBLE names {field}, but the Ibex header lists it"
                out["rows"][row] = {c: {"class": "error", "error": why} for c in COMPARATORS}
            else:
                why = f"field_not_reported:{field}:rtl"
                out["rows"][row] = {c: {"class": "inexpressible", "why": why} for c in COMPARATORS}
            continue
        why = no_record_of_kind(rtl, iss, row) if channel == "rvfi" else None
        if why:
            out["rows"][row] = {c: {"class": "not_applicable", "why": why} for c in COMPARATORS}
            continue
        try:
            m_rtl, m_iss = _mutant(rtl, iss, row)
        except ValueError as exc:
            out["rows"][row] = {c: {"class": "error", "error": f"not expressed: {exc}"}
                                for c in COMPARATORS}
            continue
        out["rows"][row] = _run_both(m_rtl, m_iss)
    return out


def _allowed_miss(text: str) -> str:
    row, sep, comparator = text.partition(":")
    if not sep or row not in table.ROWS or comparator not in COMPARATORS:
        raise argparse.ArgumentTypeError(
            f"{text!r}: expected ROW:COMPARATOR, ROW from the mutation table and "
            f"COMPARATOR one of {', '.join(COMPARATORS)}")
    return text


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("programs", nargs="+", help="program names, e.g. arith_branch csr loadstore muldiv")
    ap.add_argument("--dir", required=True, type=Path,
                    help="directory holding <program>.ibex.jsonl and <program>.spike.jsonl")
    ap.add_argument("--channel", choices=sorted(CHANNELS), default="text",
                    help="rvfi reads <program>.rvfi.jsonl and <program>.spike_rvfi.jsonl")
    ap.add_argument("--spike", required=True, type=Path,
                    help="the Spike binary the logs came from; only its sha256 is recorded")
    ap.add_argument("-o", "--output", required=True, type=Path, help="where to write the JSON")
    ap.add_argument("--allowed-misses", nargs="+", default=[], type=_allowed_miss,
                    metavar="ROW:COMPARATOR", help="misses that do not fail the run")
    return ap.parse_args(argv)


def _setup_sha() -> str:
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
                          capture_output=True, text=True, timeout=60)
    sha = proc.stdout.strip()
    if proc.returncode != 0 or len(sha) != 40:
        raise RuntimeError(f"git rev-parse HEAD failed: {proc.stderr.strip()}")
    return sha


def main(argv=None, rows: Optional[Sequence[str]] = None) -> int:
    """`rows` narrows the table for the runner's own tests; the command line
    always runs every row."""
    args = parse_args(argv)
    rows = all_rows() if rows is None else list(rows)
    try:
        spike_sha = _sha256(args.spike)
        setup_sha = _setup_sha()
    except (OSError, RuntimeError) as exc:
        print(f"run_mutations: cannot record the setup: {exc}", file=sys.stderr)
        return 3
    allowed = set(args.allowed_misses)
    doc: Dict[str, Any] = {
        "setup_sha": setup_sha, "spike_sha256": spike_sha, "programs": list(args.programs),
        "rtl_ended": cmp_.IBEX_RTL_ENDED, "skip_fields": [],
        "allowed_misses": sorted(allowed), "pairs": {},
    }
    missed, allowed_missed, errors, not_applicable = [], [], [], []
    for prog in args.programs:
        res = run_pair(args.dir, prog, rows, args.channel)
        doc["pairs"][prog] = res
        if "error" in res:
            errors.append(prog)
            continue
        for row, per in res["rows"].items():
            for c, got in per.items():
                label = f"{prog}/{row}/{c}"
                if got["class"] == "missed":
                    (allowed_missed if f"{row}:{c}" in allowed else missed).append(label)
                elif got["class"] == "error":
                    errors.append(label)
                elif got["class"] == "not_applicable":
                    not_applicable.append(label)
    rc = 3 if errors else (1 if missed else 0)
    doc.update(missed=sorted(missed), allowed_missed=sorted(allowed_missed),
               errors=sorted(errors), exit=rc)
    note = ""
    if args.channel == "rvfi":   # the text channel's JSON stays as round 2 wrote it
        doc.update(channel="rvfi", not_applicable=sorted(not_applicable),
                   not_applicable_counts={p: sum(n.startswith(f"{p}/") for n in not_applicable)
                                          for p in args.programs})
        note = f", {len(not_applicable)} not applicable"
    text = json.dumps(doc, indent=2, sort_keys=True) + "\n"
    args.output.write_text(text, encoding="utf-8", newline="\n")
    print(f"run_mutations: exit {rc}: {len(missed)} missed, {len(allowed_missed)} allowed, "
          f"{len(errors)} could not be run{note} -> {args.output}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
