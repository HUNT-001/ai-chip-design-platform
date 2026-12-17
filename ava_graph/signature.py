"""Bug signatures, computed exactly as Forge (ava-triage-forge, src/core/isa.js
and triage.js) and ava-relate-graph compute them.

    signature = sha256("type|field|mnemonic").hexdigest()[:12]

The mnemonic is the first token of ``disasm`` with a few pseudo-instructions
folded to their base instruction; with no disasm, the RV32IM decoder on
``instr``.  The point is a shared identity: a bug's node id here, its Jira
issue's ``ava-sig-<signature>`` label and its relate-graph node all name the
same bug.  ``tests/test_graph_forge_contract.py`` pins this against Forge's
own fixtures.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Optional

ALIASES = {
    "nop": "addi", "mv": "addi", "li": "addi", "not": "xori", "neg": "sub", "seqz": "sltiu",
    "snez": "sltu", "j": "jal", "jr": "jalr", "ret": "jalr", "beqz": "beq", "bnez": "bne",
    "blez": "bge", "bgez": "bge", "bltz": "blt", "bgtz": "blt", "csrr": "csrrs",
    "csrw": "csrrw", "csrs": "csrrs", "csrc": "csrrc",
}
_BRANCH = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}
_LOAD = {0: "lb", 1: "lh", 2: "lw", 4: "lbu", 5: "lhu"}
_STORE = {0: "sb", 1: "sh", 2: "sw"}
_OPIMM = {0: "addi", 2: "slti", 3: "sltiu", 4: "xori", 6: "ori", 7: "andi"}
_OP = {(0, 0): "add", (0, 32): "sub", (1, 0): "sll", (2, 0): "slt", (3, 0): "sltu",
       (4, 0): "xor", (5, 0): "srl", (5, 32): "sra", (6, 0): "or", (7, 0): "and"}
_MULDIV = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
_CSR = {1: "csrrw", 2: "csrrs", 3: "csrrc", 5: "csrrwi", 6: "csrrsi", 7: "csrrci"}
_SYS = {0x00000073: "ecall", 0x00100073: "ebreak", 0x30200073: "mret", 0x10500073: "wfi"}


def decode(word: int) -> Optional[str]:
    word &= 0xFFFFFFFF
    op = word & 0x7F
    f3 = (word >> 12) & 7
    f7 = word >> 25
    if op == 0x37:
        return "lui"
    if op == 0x17:
        return "auipc"
    if op == 0x6F:
        return "jal"
    if op == 0x67:
        return "jalr" if f3 == 0 else None
    if op == 0x63:
        return _BRANCH.get(f3)
    if op == 0x03:
        return _LOAD.get(f3)
    if op == 0x23:
        return _STORE.get(f3)
    if op == 0x13:
        if f3 == 1 and f7 == 0:
            return "slli"
        if f3 == 5:
            return {0: "srli", 32: "srai"}.get(f7)
        return _OPIMM.get(f3)
    if op == 0x33:
        return _MULDIV[f3] if f7 == 1 else _OP.get((f3, f7))
    if op == 0x0F:
        return "fence"
    if op == 0x73:
        return _SYS.get(word) if f3 == 0 else _CSR.get(f3)
    return None


def _parse_int_js(raw: Any) -> Optional[int]:
    """JavaScript's Number.parseInt(s, 16) / Number(x) for the inputs AVA writes."""
    if isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw) if raw == raw else None
    if isinstance(raw, str):
        s = raw.strip()
        if s[:2].lower() == "0x":
            s = s[2:]
        digits = ""
        for ch in s:
            if ch in "0123456789abcdefABCDEF":
                digits += ch
            else:
                break
        return int(digits, 16) if digits else None
    return None


def mnemonic(rec: Optional[Dict[str, Any]]) -> str:
    rec = rec or {}
    dis = rec.get("disasm")
    if dis:
        tok = str(dis).strip().split()
        tok = tok[0].lower() if tok else ""
        return ALIASES.get(tok, tok)
    raw = rec.get("instr")
    if raw is None:
        return "unknown"
    word = _parse_int_js(raw)
    if word is None:
        return "unknown"
    return decode(word & 0xFFFFFFFF) or "unknown"


def signature(mtype: str, field: str, mnem: str) -> str:
    return hashlib.sha256(f"{mtype}|{field}|{mnem}".encode("utf-8")).hexdigest()[:12]


def of_mismatch(m: Dict[str, Any]) -> Dict[str, str]:
    """type, field, mnemonic and signature of one bug_report.json mismatch, by
    Forge's rules (``findings`` in triage.js)."""
    entry = m.get("rtl_entry") or m.get("iss_entry") or {}
    mtype = m.get("mismatch_type") or m.get("type") or "UNKNOWN"
    field = m.get("differing_field") or m.get("field") or "-"
    mn = mnemonic(entry)
    return {"type": str(mtype), "field": str(field), "mnemonic": mn,
            "signature": signature(str(mtype), str(field), mn)}
