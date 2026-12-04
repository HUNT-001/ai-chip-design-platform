"""CSR names to 12-bit addresses, for both comparators (#159, #173).

A commit log keys `csrs` by name (AGENT_A/commitlog.schema.json).  Two writes
are to the same CSR when they are to the same address, so `mscratch` and
`0x340` are one CSR.  One table, read by AGENT_D and by the orchestrator, so
the two cannot resolve a name differently.

The names and addresses are the RISC-V standard CSRs: the privileged spec's
machine, supervisor, user-counter and debug/trace CSRs, and the F extension's
fflags/frm/fcsr.  Spike prints each write as `c<address in decimal>_<name>`;
tests/test_csr_writes_compared.py holds this table to every one the recorded
Spike logs print.

A key that is neither a name here nor an address is *unknown*.  It is never
some other CSR: before #173 AGENT_D read every unknown name as address 0.
"""
import re
from typing import Any, Dict, Optional

_FIXED = {
    # F extension
    "fflags": 0x001, "frm": 0x002, "fcsr": 0x003,
    # Supervisor
    "sstatus": 0x100, "sie": 0x104, "stvec": 0x105, "scounteren": 0x106,
    "senvcfg": 0x10A, "sscratch": 0x140, "sepc": 0x141, "scause": 0x142,
    "stval": 0x143, "sip": 0x144, "satp": 0x180, "scontext": 0x5A8,
    # Machine: trap setup and handling
    "mstatus": 0x300, "misa": 0x301, "medeleg": 0x302, "mideleg": 0x303,
    "mie": 0x304, "mtvec": 0x305, "mcounteren": 0x306, "menvcfg": 0x30A,
    "mstatush": 0x310, "menvcfgh": 0x31A, "mcountinhibit": 0x320,
    "mscratch": 0x340, "mepc": 0x341, "mcause": 0x342, "mtval": 0x343,
    "mip": 0x344, "mtinst": 0x34A, "mtval2": 0x34B,
    "mseccfg": 0x747, "mseccfgh": 0x757,
    # Machine: information
    "mvendorid": 0xF11, "marchid": 0xF12, "mimpid": 0xF13, "mhartid": 0xF14,
    "mconfigptr": 0xF15,
    # Machine: counters
    "mcycle": 0xB00, "minstret": 0xB02, "mcycleh": 0xB80, "minstreth": 0xB82,
    # User counters
    "cycle": 0xC00, "time": 0xC01, "instret": 0xC02,
    "cycleh": 0xC80, "timeh": 0xC81, "instreth": 0xC82,
    # Debug/trace
    "tselect": 0x7A0, "tdata1": 0x7A1, "tdata2": 0x7A2, "tdata3": 0x7A3,
    "mcontext": 0x7A8, "dcsr": 0x7B0, "dpc": 0x7B1,
    "dscratch0": 0x7B2, "dscratch1": 0x7B3,
}

CSR_NAME_TO_ADDR: Dict[str, int] = dict(_FIXED)
for _n in range(3, 32):
    CSR_NAME_TO_ADDR[f"mhpmcounter{_n}"] = 0xB00 + _n
    CSR_NAME_TO_ADDR[f"mhpmcounter{_n}h"] = 0xB80 + _n
    CSR_NAME_TO_ADDR[f"mhpmevent{_n}"] = 0x320 + _n
    CSR_NAME_TO_ADDR[f"hpmcounter{_n}"] = 0xC00 + _n
    CSR_NAME_TO_ADDR[f"hpmcounter{_n}h"] = 0xC80 + _n
for _n in range(16):
    CSR_NAME_TO_ADDR[f"pmpcfg{_n}"] = 0x3A0 + _n
for _n in range(64):
    CSR_NAME_TO_ADDR[f"pmpaddr{_n}"] = 0x3B0 + _n

_ADDR_RE = re.compile(r"^0x[0-9a-f]{1,3}$")


def csr_address(key: Any) -> Optional[int]:
    """The 12-bit address `key` names, or None if it names no CSR.

    `key` is a standard CSR name (any case) or an address: an int, or `0x`
    and at most three hex digits.  The `0x` is required, so a name that
    happens to be hex digits (`abc`) is unknown, not CSR 0xabc."""
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        return key if 0 <= key <= 0xFFF else None
    k = str(key).strip().lower()
    if k in CSR_NAME_TO_ADDR:
        return CSR_NAME_TO_ADDR[k]
    if _ADDR_RE.match(k):
        return int(k, 16)
    return None
