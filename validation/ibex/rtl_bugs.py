#!/usr/bin/env python3
"""Real RTL bugs in Ibex: the bug table, and how a run on them is judged.

Each bug is a one-line edit to Ibex's own RTL at the pinned commit, kept as a
patch in `rtl_bugs/`.  `run_rtl_bugs.sh` builds Ibex once per bug, and once
unpatched as a control, through the same RVFI build, runs every program, and
compares each against Spike's RVFI-channel log with `compare.py`.  This script
reads those verdicts and says what was caught.

Rules, per (variant, program, comparator):
  - The orchestrator's `pass`/`mismatch`/`incomplete` maps to 0/1/3, as in
    run_mutations.py; AGENT_D's exit is its class.
  - A bug is `detected` by a comparator if it gives exit 1 on at least one of
    the bug's target programs.  Exit 0 or 3 there is a miss: incomplete is
    never detection.
  - The unpatched control must give no exit 1 on any program; one that does
    is a false alarm.
  - A missing or unreadable verdict, or a variant whose patch, build or run
    failed (a marker file the shell script writes), is an error.

Exit: 0 every bug detected by both comparators and no false alarm; 1 any miss
or false alarm; 3 any error.  3 outranks 1.  The JSON has sorted keys, no
timestamps and no paths, so two summaries of the same verdicts are identical.

Usage: rtl_bugs.py list
       rtl_bugs.py summarise --dir BUGS_OUT [--spike-dir OUT] [-o FILE]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

HERE = Path(__file__).resolve().parent
BUGS_DIR = HERE / "rtl_bugs"
IBEX_COMMIT = "041098fe2380124dea536a0985cb85469fb206c4"
PROGRAMS = ("arith_branch", "muldiv", "loadstore", "csr", "trap")
COMPARATORS = ("orchestrator", "agent_d")
MARKERS = ("patch_failed", "build_failed")
ORCH_EXIT = {"pass": 0, "mismatch": 1, "incomplete": 3}


class Bug(NamedTuple):
    id: str
    file: str
    targets: Tuple[str, ...]
    reaches: str


BUGS: Tuple[Bug, ...] = (
    Bug("alu_shift_arith_on_srl", "rtl/ibex_alu.sv", ("arith_branch",),
        "SRL fills with the sign bit and SRA fills with zeros: srli s4, a1, 3 on a1 = -7"),
    Bug("alu_sltu_compares_signed", "rtl/ibex_alu.sv", ("arith_branch",),
        "SLTU/SLTIU compare signed: sltu s2, a1, a0 with a1 = -7 gives 1, not 0"),
    Bug("lsu_lb_byte3_zero_extends", "rtl/ibex_load_store_unit.sv", ("loadstore",),
        "LB from byte 3 of a word zero-extends: lb s1, 11(s0) loads 0xca"),
    Bug("lsu_sb_offset1_wrong_lane", "rtl/ibex_load_store_unit.sv", ("loadstore",),
        "SB at byte offset 1 drives the wrong byte: sb a1, 1(s0), then lw t0, 0(s0)"),
    Bug("div_by_zero_returns_zero", "rtl/ibex_multdiv_fast.sv", ("muldiv",),
        "DIV/DIVU by zero return 0, not -1: div s8, a0, zero"),
    Bug("csr_clear_sets_bits", "rtl/ibex_cs_registers.sv", ("csr",),
        "CSRRC sets the bits it should clear: csrrc s2, mscratch, a0, then csrrwi reads it"),
    Bug("trap_mepc_saves_next_pc", "rtl/ibex_cs_registers.sv", ("trap",),
        "A trap saves pc + 4 in mepc: ecall, then the handler's csrr t4, mepc"),
)
BUG_BY_ID: Dict[str, Bug] = {b.id: b for b in BUGS}
VARIANTS = ("clean",) + tuple(b.id for b in BUGS)


def _sha256(path: Path) -> Optional[str]:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _exits(path: Path) -> Dict[str, int]:
    """{comparator: exit} from one compare.py verdict; raises if unreadable."""
    d = json.loads(path.read_text(encoding="utf-8"))
    verdict = d["orchestrator"]["verdict"]
    if verdict not in ORCH_EXIT:
        raise ValueError(f"orchestrator verdict {verdict!r}")
    agent_d = d["agent_d_raw"].get("exit")
    if agent_d not in (0, 1, 3):
        raise ValueError(f"AGENT_D exit {agent_d!r}")
    return {"orchestrator": ORCH_EXIT[verdict], "agent_d": agent_d}


def _variant(root: Path, variant: str, errors: List[str]) -> Dict[str, Any]:
    d = root / variant
    for m in MARKERS:
        if (d / m).is_file():
            reason = (d / m).read_text(encoding="utf-8", errors="replace").strip().splitlines()
            errors.append(f"{variant}: {m}: {reason[0] if reason else ''}".rstrip(": "))
            return {"failed": m, "programs": {}}
    programs: Dict[str, Any] = {}
    for p in PROGRAMS:
        f = d / f"{p}.rvfi.verdict.json"
        if not f.is_file():
            note = d / f"{p}.error"
            why = note.read_text(encoding="utf-8", errors="replace").strip() if note.is_file() else ""
            errors.append(f"{variant}:{p}: no verdict" + (f" ({why})" if why else ""))
            programs[p] = None
            continue
        try:
            programs[p] = _exits(f)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            errors.append(f"{variant}:{p}: {type(e).__name__}: {e}")
            programs[p] = None
    return {"failed": None, "programs": programs}


def summarise(root: Path, spike_dir: Optional[Path] = None) -> Dict[str, Any]:
    errors: List[str] = []
    runs = {v: _variant(root, v, errors) for v in VARIANTS}

    false_alarms = sorted(
        f"{p}:{c}" for p, ex in runs["clean"]["programs"].items() if ex
        for c in COMPARATORS if ex[c] == 1)

    bugs: Dict[str, Any] = {}
    missed: List[str] = []
    for b in BUGS:
        r = runs[b.id]
        outcome = {}
        for c in COMPARATORS:
            if r["failed"]:
                outcome[c] = "error"
                continue
            got = [r["programs"].get(p) for p in b.targets]
            if any(ex is not None and ex[c] == 1 for ex in got):
                outcome[c] = "detected"
            elif any(ex is None for ex in got):
                outcome[c] = "error"
            else:
                outcome[c] = "missed"
                missed.append(f"{b.id}:{c}")
        bugs[b.id] = {"file": b.file, "targets": list(b.targets), "reaches": b.reaches,
                      "outcome": outcome, "exits": r["programs"], "failed": r["failed"]}

    spike = {}
    if spike_dir is not None:
        spike = {p: _sha256(spike_dir / f"{p}.spike_rvfi.jsonl") for p in PROGRAMS}
    code = 3 if errors else (1 if missed or false_alarms else 0)
    return {
        "kind": "ibex_rtl_bugs",
        "ibex_commit": IBEX_COMMIT,
        "channel": "rvfi",
        "programs": list(PROGRAMS),
        "patch_sha256": {b.id: _sha256(BUGS_DIR / f"{b.id}.patch") for b in BUGS},
        "spike_rvfi_sha256": spike,
        "clean": runs["clean"],
        "bugs": bugs,
        "missed": sorted(missed),
        "false_alarms": false_alarms,
        "errors": sorted(errors),
        "exit": code,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="print the bug ids, one per line")
    s = sub.add_parser("summarise", help="judge a run of run_rtl_bugs.sh")
    s.add_argument("--dir", required=True, type=Path, help="the run's BUGS_OUT")
    s.add_argument("--spike-dir", type=Path, help="where <program>.spike_rvfi.jsonl are, to record their sha256")
    s.add_argument("-o", "--output", type=Path, help="write the JSON here (default: stdout)")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        sys.stdout.write("".join(f"{b.id}\n" for b in BUGS))
        return 0

    doc = summarise(args.dir, args.spike_dir)
    text = json.dumps(doc, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    caught = sum(all(o == "detected" for o in v["outcome"].values()) for v in doc["bugs"].values())
    sys.stderr.write(f"rtl_bugs: exit {doc['exit']}: {caught}/{len(BUGS)} bugs caught by both comparators, "
                     f"{len(doc['missed'])} missed, {len(doc['false_alarms'])} false alarms, "
                     f"{len(doc['errors'])} errors\n")
    return doc["exit"]


if __name__ == "__main__":
    sys.exit(main())
