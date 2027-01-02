"""A proper program end for a fabricated commit-log pair (#283).

Both comparators treat a run whose logs end together without reaching the
terminal self-loop, and without a halt the DUT declared and the logs bear out,
as incomplete: both logs may have been cut at the same point, so the program's
end was never observed.  A fabricated pair that is meant to be a complete run
has to end the way a real program does, in `j .`.

`with_ending(rtl, iss)` appends that loop to both logs: two records at one PC
on each side, because `terminal_self_loop` finds the end as a record whose next
record repeats its PC.  Each side's loop records copy that side's last record,
so a side keeps exactly the keys it had (a one-sided field stays one-sided, and
a declared log still matches its header), with every reported effect emptied.
The loop PC follows the ISS's last record, the same on both sides.  A pair
whose last records are already that `j .`, at one PC (a recording cut right
after the loop's first retirement), gets one more retirement of it instead.

A pair whose lengths differ, or with an empty side, comes back unchanged: it is
not a complete run, and an ending would move where the two logs part.
"""
import copy
from typing import Any, Dict, List, Tuple

J_SELF = "0x0000006f"           # jal x0, 0  (`j .`)

#: Effects a `j .` does not have: emptied in the loop records.
_EMPTY = {"regs": {}, "csrs": {}, "mem_writes": [], "mem_reads": [], "csr_writes": []}
#: Legacy per-record effect keys (AGENT_D's pre-schema spellings): dropped.
_DROP = ("rd", "rd_val", "mem_op", "mem_addr", "mem_val", "mem_size",
         "trap_cause", "trap_pc", "trap_tval")


def _split(log):
    if log and isinstance(log[0], dict) and "_header" in log[0]:
        return [log[0]], list(log[1:])
    return [], list(log)


def _pc(v) -> int:
    return v if isinstance(v, int) else int(str(v), 16)


def _word(e) -> int:
    try:
        return _pc(e.get("instr", ""))
    except (TypeError, ValueError):
        return -1


def _like(v, n: int):
    """`n` spelled the way `v` is: an int, or 8-digit 0x hex."""
    return n if isinstance(v, int) else f"0x{n:08x}"


def _loop_record(last: Dict[str, Any], pc: int, k: int) -> Dict[str, Any]:
    e = copy.deepcopy(last)
    for key in _DROP:
        e.pop(key, None)
    for key, empty in _EMPTY.items():
        if key in e:
            e[key] = copy.deepcopy(empty)
    e["pc"] = _like(last.get("pc"), pc)
    if "instr" in e:
        e["instr"] = J_SELF
    if "instr_width" in e:
        e["instr_width"] = 4
    if "trap" in e:
        e["trap"] = False if isinstance(e["trap"], bool) else None
    if "disasm" in e:
        e["disasm"] = "j ."
    for key in ("seq", "step", "cycle"):
        if isinstance(e.get(key), int):
            e[key] += k
    return e


def with_ending(rtl: List[Dict[str, Any]], iss: List[Dict[str, Any]]
                ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Copies of `rtl` and `iss`, each ending in the same terminal self-loop."""
    (rh, rr), (ih, ir) = _split(rtl), _split(iss)
    if not rr or not ir or len(rr) != len(ir):
        return copy.deepcopy(rtl), copy.deepcopy(iss)
    at_loop = all(_word(r[-1]) == int(J_SELF, 16) for r in (rr, ir)) and rr[-1]["pc"] == ir[-1]["pc"]
    pc = _pc(ir[-1]["pc"]) + (0 if at_loop else 4)
    out = []
    for head, recs in ((rh, rr), (ih, ir)):
        last = recs[-1]
        loop = [_loop_record(last, pc, k) for k in ((1,) if at_loop else (1, 2))]
        out.append(copy.deepcopy(head) + copy.deepcopy(recs) + loop)
    return out[0], out[1]


def ended(log: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`log` ending in a terminal self-loop, for a log both sides share."""
    return with_ending(log, log)[1]
