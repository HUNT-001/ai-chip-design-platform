#!/usr/bin/env python3
"""RVFI events from ava_rvfi_tracer.sv -> commit-log JSONL (schema 2.2.0), the DUT side.

The recorder writes what the core showed, in the order it showed it; the field
rules are here.  The log opens with a fields_reported header listing exactly
FIELDS_REPORTED (pc and instr are identity fields: every record carries them and
no header may list them).

* `regs` is the register write of the record, `{}` when there is none.  A write
  of x0 with a non-zero value is kept, so a comparator reports it (#196).
* `mem_writes` is the store when wmask != 0 and null otherwise.  Ibex sets the
  mask by access type, not by byte offset, so its population is the size and the
  data is that many low bytes.  A trapping record stores nothing.
* `csrs` is what an explicit CSR instruction wrote, gated on the CSR write
  enable, with the value the register then holds (#190).  The writes a trap entry
  or an mret performs are not reported and not compared.
* `trap` of an exception pairs the record rvfi_trap marks with the save event of
  cs_registers: cause, epc and tval are the values saved, tvec is the mtvec of
  that moment with the mode bits cleared (Ibex is vectored, and an exception goes
  to BASE).  The record is not written without them.
* An interrupt is a record of its own, in the shape of #191: the interrupt bit
  in cause, epc, no tvec and no instruction word.  The comparators stop there and
  report the run incomplete (interrupt_timing_not_modelled).
* `priv` is the mode the instruction ran in, or the mode interrupted.

Anything that cannot be represented raises ValueError naming the PC or the event;
no record is dropped or guessed.  rvfi_intr and rvfi_pc_wdata are never used.

Usage: rvfi_to_commitlog.py EVENTS.jsonl [-o OUT.jsonl]
"""
import argparse
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any, Dict, Iterable, List

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ava_shared.csr_names import CSR_NAME_TO_ADDR  # noqa: E402

SCHEMA_VERSION = "2.2.0"
#: Only a log that holds an interrupt record needs this, and then all of it is.
INTERRUPT_SCHEMA_VERSION = "2.3.0"
FIELDS_REPORTED = ("csrs", "mem_writes", "priv", "regs", "trap")

_ADDR_TO_NAME = {addr: name for name, addr in CSR_NAME_TO_ADDR.items()}
_PRIV = {0: "U", 1: "S", 3: "M"}
_STORE_SIZES = {0b0001: 1, 0b0011: 2, 0b1111: 4}


def _hex8(v: int) -> str:
    return f"0x{v:08x}"


def _record(pc: str, word: int, priv: str) -> Dict[str, Any]:
    width = 4 if word & 3 == 3 else 2
    return {"schema_version": SCHEMA_VERSION, "hart": 0, "seq": 0, "pc": pc,
            "instr": f"0x{word:0{2 * width}x}", "instr_width": width, "priv": priv,
            "trap": None, "regs": {}, "csrs": {}, "mem_writes": None, "_src": "rtl"}


def _priv(mode: int, where: str) -> str:
    if mode not in _PRIV:
        raise ValueError(f"{where}: privilege mode {mode} is not U, S or M")
    return _PRIV[mode]


def _csr_address(word: int):
    """The CSR a CSR instruction addresses, or None for any other instruction."""
    if word & 0x7f != 0x73 or (word >> 12) & 7 == 0:
        return None
    return word >> 20


def _retire(ev: Dict[str, Any], writes: List[Dict[str, Any]]) -> Dict[str, Any]:
    pc, word = ev["pc"], int(ev["insn"], 16)
    rec = _record(pc, word, _priv(ev["mode"], pc))
    rd, value = ev["rd_addr"], int(ev["rd_wdata"], 16)
    if rd or value:
        rec["regs"] = {f"x{rd}": _hex8(value)}
    for w in writes:
        addr = int(w["addr"], 16)
        if _csr_address(word) != addr:
            raise ValueError(f"{pc}: a write to CSR {w['addr']} is not this instruction's")
        if w["value"] is None or addr not in _ADDR_TO_NAME:
            raise ValueError(f"{pc}: CSR {w['addr']} was written and the recorder gives no "
                             f"value for it")
        rec["csrs"][_ADDR_TO_NAME[addr]] = w["value"]
    mask = ev["mem_wmask"]
    if mask and not ev["trap"]:
        if mask not in _STORE_SIZES:
            raise ValueError(f"{pc}: store mask {mask:#06b} is not a byte, half or word")
        size = _STORE_SIZES[mask]
        data = int(ev["mem_wdata"], 16) & ((1 << 8 * size) - 1)
        rec["mem_writes"] = [{"addr": ev["mem_addr"], "size": size,
                              "data": f"0x{data:0{2 * size}x}"}]
    return rec


def _is_interrupt(save: Dict[str, Any]) -> bool:
    return bool(int(save["cause"], 16) >> 31)


def _interrupt(save: Dict[str, Any]) -> Dict[str, Any]:
    cause = int(save["cause"], 16)
    rec = _record(save["epc"], 0, _priv(save["mode"], save["epc"]))
    rec.update(instr="", instr_width=4,
               trap={"cause": save["cause"], "epc": save["epc"], "is_interrupt": True,
                     "exception_code": cause & 0x7fffffff})
    return rec


def _fill_trap(rec: Dict[str, Any], save: Dict[str, Any]) -> None:
    if save["epc"] != rec["pc"]:
        raise ValueError(f"{rec['pc']}: the trapping record and the save event disagree "
                         f"(epc {save['epc']})")
    cause = int(save["cause"], 16)
    rec["trap"] = {"cause": save["cause"], "tval": save["tval"],
                   "tvec": _hex8(int(save["mtvec"], 16) & ~3), "epc": save["epc"],
                   "is_interrupt": False, "exception_code": cause}


def convert_events(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The records of one run.  A trapping record and its save event may arrive
    in either order and any distance apart; they are paired first in, first out."""
    out: List[Dict[str, Any]] = []
    writes: List[Dict[str, Any]] = []       # CSR writes awaiting their instruction
    trapped: deque = deque()                # trapping records awaiting a save event
    saves: deque = deque()                  # save events awaiting their record
    for n, ev in enumerate(events, 1):
        try:
            kind = ev["ev"]
            if kind == "csr":
                writes.append(ev)
            elif kind == "retire":
                rec = _retire(ev, writes)
                writes = []
                out.append(rec)
                if ev["trap"]:
                    trapped.append(rec)
            elif kind == "save":
                if _is_interrupt(ev):
                    out.append(_interrupt(ev))
                else:
                    saves.append(ev)
            else:
                raise ValueError(f"event {n}: unknown kind {kind!r}")
        except KeyError as exc:
            raise ValueError(f"event {n}: no {exc} in {ev!r}") from exc
        while trapped and saves:
            _fill_trap(trapped.popleft(), saves.popleft())
    if trapped:
        raise ValueError(f"{trapped[0]['pc']}: rvfi_trap with no save event; its cause, "
                         f"epc and tval were never captured")
    if saves:
        raise ValueError(f"epc {saves[0]['epc']}: a save event with no trapping record")
    if writes:
        raise ValueError(f"CSR {writes[0]['addr']} written with no RVFI record after it")
    if not out:
        raise ValueError("no RVFI record in the event stream")
    if any(rec["instr"] == "" for rec in out):
        for rec in out:
            rec["schema_version"] = INTERRUPT_SCHEMA_VERSION
    for seq, rec in enumerate(out):
        rec["seq"] = seq
    return out


def convert_file(path: str) -> List[Dict[str, Any]]:
    events = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{n}: not JSON: {line.strip()!r}") from exc
    return convert_events(events)


def header_record(version: str = SCHEMA_VERSION) -> Dict[str, Any]:
    return {"_header": {"schema_version": version,
                        "fields_reported": list(FIELDS_REPORTED)}}


def declared_log(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [header_record(records[0]["schema_version"]), *records]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("events")
    ap.add_argument("-o", "--output", default="-")
    args = ap.parse_args(argv)
    text = "".join(json.dumps(r) + "\n" for r in declared_log(convert_file(args.events)))
    if args.output == "-":
        sys.stdout.write(text)
    else:
        Path(args.output).write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
