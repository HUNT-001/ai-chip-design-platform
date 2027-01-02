#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compare_commitlogs.py — Agent D: Comparator & Triage  (SOTA v2)
================================================================
Stream-compares two RISC-V commit logs (RTL vs ISS/golden), classifies
every divergence, and emits structured artefacts consumed by the AVA
verification pipeline.

Design goals
------------
* Zero RAM explosion: pure iterator pipeline; only a bounded context
  window and collected mismatches ever live in memory.
* Transparent compression: auto-detects .gz / .bz2 / .lzma / .xz.
* Robust ingestion: UTF-8 BOM stripping, blank/comment-line skip,
  configurable tolerance for malformed JSON lines.
* Step continuity checks: duplicate steps, gaps, and out-of-order
  steps are reported separately before field comparison.
* RISC-V semantic checks: x0 hardwired-zero invariant enforced on
  every commit for both RTL and ISS independently.
* XLEN-aware hex comparison: values masked to 32 or 64 bits before
  numerical comparison so 0xffffffff == -1 for RV32.
* CSR write order normalisation: sorted by address before compare.
* Configurable skip rules and bit-masks per CSR address.
* Multiple output formats: JSON bug-report, JUnit XML, Markdown, SARIF.
* Self-test suite: --self-test runs all built-in regression cases.
* Batch mode: YAML/JSON manifest for multiple log pairs.
* AVA VerificationResult.bugs drop-in: CompareResult.bugs returns a
  list of strings in the expected format.

Commit-log schema (JSONL, one object per line)
----------------------------------------------
Required:
  step      int          monotone commit index
  pc        hex-string   "0x00001000"
  instr     hex-string   "0x00a50533"
  trap      bool

Optional:
  disasm    string
  rd        int          destination GPR index (0-31)
  rd_val    hex-string
  rs1/rs2   int
  rs1_val/rs2_val  hex-string
  mem_addr  hex-string
  mem_val   hex-string
  mem_op    "load"|"store"|"amo"
  mem_size  int          bytes: 1|2|4|8
  csr_writes  [{csr: hex-string, val: hex-string}, ...]
  trap_cause  hex-string
  trap_tval   hex-string
  trap_pc     hex-string
  trap_tvec   hex-string
  privilege   "M"|"S"|"U"

Exit codes: 0=PASS  1=MISMATCH  2=ERROR
"""

from __future__ import annotations

import argparse
import bz2
import gzip
import hashlib
import io
import json
import logging
import lzma
import os
import re
import shlex
import sys
import textwrap
import time
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import (
    Any, Deque, Dict, FrozenSet, Iterator,
    List, Optional, Set, Tuple,
)

import queue
import threading

# Shared code lives at the repo root.  Appended, not inserted at 0, so nothing
# that already resolves from this directory changes.
sys.path.append(str(Path(__file__).resolve().parent.parent))
from ava_shared.manifest_io import (  # noqa: E402
    ManifestPathConflict,
    atomic_update_manifest as _shared_atomic_update_manifest,
)

__version__ = "3.0.0"
__all__ = [
    "compare_logs",
    "compare_logs_batch",
    "CommitEntry",
    "Mismatch",
    "CompareResult",
    "CompareConfig",
    "MismatchType",
    "Severity",
    "ComparatorError",
    "LogFormatError",
    "MalformedLogError",
    "ParseError",
    "ConfigError",
    # AVA exit-code constants
    "EXIT_PASS",
    "EXIT_MISMATCH",
    "EXIT_INFRA",
    "EXIT_CONFIG",
    "EXIT_INCOMPLETE",
    "exit_code_for",
]

_log = logging.getLogger(__name__)

# ── AVA-standard exit codes ────────────────────────────────────────────────────
EXIT_PASS     = 0   # logs identical within comparison rules
EXIT_MISMATCH = 1   # at least one logical divergence found
EXIT_INFRA    = 2   # infrastructure error (I/O, parse, thread)
EXIT_CONFIG   = 3   # configuration / manifest error (bad paths, missing fields)
#: Exit 3 is "could not compare": a configuration error, or a field exactly one
#: side reports (#164).  Neither is a divergence, and neither is a pass.
EXIT_INCOMPLETE = EXIT_CONFIG

# ── The log header: fields_reported (#177, schema 2.2.0) ──────────────────────
#: A log may open with {"_header": {"schema_version": "2.2.0", "fields_reported": [...]}}.
HEADER_KEY = "_header"
HEADER_SCHEMA_VERSIONS = ("2.2.0", "2.3.0")
#: What the result records for a side whose log has no header.
LEGACY_FIELDS_REPORTED = "undeclared (legacy)"
#: The names a header may list: every record property but the identity fields
#: (AGENT_A/commitlog.schema.json, $defs.log_header).  Copied rather than read
#: from AGENT_A so AGENT_D runs from any directory;
#: tests/test_agent_d_fields_reported.py holds the copy to the schema.
DECLARABLE_FIELDS = frozenset({
    "cycle", "disasm", "priv", "trap", "regs", "csrs", "mem_writes", "mem_reads",
    "fp_regs", "mem_seq", "mem_order_tag", "perf_counters", "clk_domain",
    "reset_event", "power_state", "_run_id",
})
#: The schema's identity fields, which every record carries and no header lists.
IDENTITY_FIELDS = frozenset({"schema_version", "hart", "seq", "pc", "instr", "instr_width", "_src"})
#: Declarable fields the schema gives no null.  Under a header null on a listed
#: field is "reported, none" (#192); on one of these it is a malformed log.
#: Copied like DECLARABLE_FIELDS; tests/test_orchestrator_fields_reported.py
#: holds the copy to the schema.
NON_NULLABLE_FIELDS = frozenset({"_run_id", "csrs", "disasm", "priv", "regs"})
#: The declarable fields this comparator compares, by record property name.
COMPARED_FIELDS = ("csrs", "mem_writes", "priv", "regs", "trap")
#: AGENT_D's pre-schema spellings of declarable fields.  A declared log uses the
#: schema's names only, or `rd` would report registers its header says it does not.
_LEGACY_KEYS = {
    "rd": "regs", "rd_val": "regs", "csr_writes": "csrs", "privilege": "priv",
    "mem_addr": "mem_writes", "mem_val": "mem_writes", "mem_op": "mem_writes",
    "mem_size": "mem_writes", "trap_cause": "trap", "trap_tval": "trap", "trap_pc": "trap",
    "trap_tvec": "trap",
}


# ═══════════════════════════════════════════════════════════════════════════════
# Enumerations
# ═══════════════════════════════════════════════════════════════════════════════

class MismatchType(str, Enum):
    """Complete AVA error-code taxonomy (11 canonical codes + extras).

    The *value* of each member is the exact string the AVA orchestrator and
    downstream agents expect in bug_report.json.  Python attribute names use
    underscores for readability; canonical wire-format strings are camelCase-
    free per the AVA contract.

    AVA-required canonical codes (11)
    ----------------------------------
    PCMISMATCH, REGMISMATCH, CSRMISMATCH, MEMMISMATCH, TRAPMISMATCH,
    LENGTHMISMATCH, SEQGAP, X0WRITTEN, ALIGNMENTERROR, SCHEMAINVALID,
    BINARYHASHMISMATCH

    Additional codes (comparator-internal)
    ----------------------------------------
    INSTRMISMATCH, TRAPCAUSEMISMATCH, PRIVILEGEMISMATCH, PARSEERROR
    """
    # ── AVA canonical ─────────────────────────────────────────────────────────
    PC_MISMATCH           = "PCMISMATCH"
    REG_MISMATCH          = "REGMISMATCH"
    CSR_MISMATCH          = "CSRMISMATCH"
    MEM_MISMATCH          = "MEMMISMATCH"
    TRAP_MISMATCH         = "TRAPMISMATCH"
    LENGTH_MISMATCH       = "LENGTHMISMATCH"    # log has fewer commits than peer
    SEQ_GAP               = "SEQGAP"            # step-number discontinuity
    X0_WRITTEN            = "X0WRITTEN"         # x0 hardwired-zero violated
    ALIGN_ERROR           = "ALIGNMENTERROR"    # unaligned memory access
    SCHEMA_INVALID        = "SCHEMAINVALID"     # commit-log record fails schema
    BINARY_HASH_MISMATCH  = "BINARYHASHMISMATCH"# binary SHA-256 mismatch vs manifest

    # ── Comparator-internal (not in AVA-11 but useful) ────────────────────────
    INSTR_MISMATCH        = "INSTRMISMATCH"     # instruction word divergence
    TRAP_CAUSE_MISMATCH   = "TRAPCAUSEMISMATCH" # mcause/mepc/mtval differ
    PRIVILEGE_MISMATCH    = "PRIVILEGEMISMATCH" # M/S/U mode differs
    PARSE_WARNING         = "PARSEERROR"        # malformed / skipped line

    # ── Backward-compatible aliases (same value → Python alias, not new member)
    # These exist so callers using the old underscore API still resolve correctly.
    LOG_LENGTH         = "LENGTHMISMATCH"   # alias for LENGTH_MISMATCH
    STEP_DISCONTINUITY = "SEQGAP"           # alias for SEQ_GAP
    X0_INVARIANT       = "X0WRITTEN"        # alias for X0_WRITTEN

    @property
    def human(self) -> str:
        return _MISMATCH_HUMAN.get(self.value, self.value)


_MISMATCH_HUMAN: Dict[str, str] = {
    "PCMISMATCH":          "Program counter divergence",
    "REGMISMATCH":         "General-purpose register write-back mismatch",
    "CSRMISMATCH":         "CSR write value mismatch",
    "MEMMISMATCH":         "Memory address or value mismatch",
    "TRAPMISMATCH":        "Trap/exception signalling mismatch",
    "LENGTHMISMATCH":      "Logs have different commit counts",
    "SEQGAP":              "Step-number sequence discontinuity (gap/duplicate/reorder)",
    "X0WRITTEN":           "x0 hardwired-zero invariant violated",
    "ALIGNMENTERROR":      "Unaligned memory access detected",
    "SCHEMAINVALID":       "Commit-log record fails required schema",
    "BINARYHASHMISMATCH":  "Binary SHA-256 mismatch vs manifest expected hash",
    "INSTRMISMATCH":       "Instruction word divergence (fetch/decode error)",
    "TRAPCAUSEMISMATCH":   "Trap taken but mcause/mepc/mtval differ",
    "PRIVILEGEMISMATCH":   "Privilege mode (M/S/U) mismatch at commit",
    "PARSEERROR":          "Malformed or skipped commit-log line",
}


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    ERROR    = "ERROR"
    WARNING  = "WARNING"
    INFO     = "INFO"


_SEVERITY_MAP: Dict[str, Severity] = {
    "PCMISMATCH":         Severity.CRITICAL,
    "LENGTHMISMATCH":     Severity.CRITICAL,
    "SEQGAP":             Severity.CRITICAL,
    "SCHEMAINVALID":      Severity.CRITICAL,
    "BINARYHASHMISMATCH": Severity.CRITICAL,
    "INSTRMISMATCH":      Severity.ERROR,
    "TRAPMISMATCH":       Severity.ERROR,
    "TRAPCAUSEMISMATCH":  Severity.ERROR,
    "X0WRITTEN":          Severity.ERROR,
    "ALIGNMENTERROR":     Severity.ERROR,
    "REGMISMATCH":        Severity.WARNING,
    "CSRMISMATCH":        Severity.WARNING,
    "MEMMISMATCH":        Severity.WARNING,
    "PRIVILEGEMISMATCH":  Severity.WARNING,
    "PARSEERROR":         Severity.INFO,
}

def _severity_for(mt: MismatchType) -> Severity:
    """Look up severity by canonical wire-value (alias-safe)."""
    return _SEVERITY_MAP.get(mt.value, Severity.WARNING)

_SARIF_LEVEL: Dict[Severity, str] = {
    Severity.CRITICAL: "error",
    Severity.ERROR:    "error",
    Severity.WARNING:  "warning",
    Severity.INFO:     "note",
}


# ═══════════════════════════════════════════════════════════════════════════════
# Exceptions
# ═══════════════════════════════════════════════════════════════════════════════

class ComparatorError(Exception):
    """Base class for all comparator errors."""


class LogFormatError(ComparatorError):
    """Log file cannot be opened or has an unsupported format."""


class ParseError(ComparatorError):
    """Hard JSON parse failure when max_parse_errors=0."""
    def __init__(self, path: str, lineno: int, line: str, cause: Exception) -> None:
        self.path   = path
        self.lineno = lineno
        self.line   = line
        self.cause  = cause
        super().__init__(f"{path}:{lineno}: {cause}  — {line[:80]!r}")


class MalformedLogError(LogFormatError):
    """A declared (headered) log that breaks its own header (#177).

    It is unreadable input, like a log that cannot be opened: the CLI exits
    EXIT_INFRA (2), never 0 or 1, because nothing was compared.  The message
    names the side, the line and the field."""


class StepError(ComparatorError):
    """Step-number discontinuity in strict mode."""


class ConfigError(ComparatorError):
    """Bad manifest, missing required field, or incompatible configuration.

    Catching this exception should cause the caller to exit with EXIT_CONFIG (3).
    """
    def __init__(self, message: str, field: Optional[str] = None) -> None:
        self.field = field
        super().__init__(message)


# ═══════════════════════════════════════════════════════════════════════════════
# Configuration
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class CompareConfig:
    """All comparison-control knobs.

    Can be built programmatically or deserialised from a YAML/JSON config::

        cfg = CompareConfig.from_dict(yaml.safe_load(open("cfg.yaml")))
    """

    # ── RISC-V parameters ────────────────────────────────────────────────────
    xlen: int = 32
    """Word width: 32 or 64.  Values are masked to this width."""

    extensions: FrozenSet[str] = field(
        default_factory=lambda: frozenset({"I", "M"})
    )

    # ── Comparison rules ─────────────────────────────────────────────────────
    skip_fields: FrozenSet[str] = field(default_factory=frozenset)
    """Field names to exclude.  Valid names: pc instr rd rd_val csr_writes
    mem_addr mem_val mem_size mem_op trap trap_cause trap_tval trap_pc trap_tvec
    privilege.

    A field one side reports and the other does not makes the run incomplete
    (exit 3) unless it is listed here, so skipping is always an explicit choice.
    A source that never prints a field (Spike prints no store size) is skipped
    by name, e.g. ``--skip-fields mem_size``."""

    csr_masks: Dict[int, int] = field(default_factory=dict)
    """Per-CSR address bit-masks.  Only masked bits are compared.
    Example: {0x300: 0x88} compares only MIE/MPIE bits of mstatus."""

    ignored_csrs: FrozenSet[int] = field(default_factory=frozenset)
    """CSR addresses never compared (e.g. cycle/time/instret: 0xC00)."""

    enforce_x0_invariant: bool = True
    """Flag any commit where rd==0 but rd_val != 0 on either side."""

    csr_write_order_sensitive: bool = False
    """If False, CSR writes are sorted by address before comparison."""

    # ── Tolerance ────────────────────────────────────────────────────────────
    max_parse_errors: int = 10
    """Malformed JSON lines tolerated before aborting.  0 = zero tolerance."""

    max_mismatches: int = 1
    """Stop after N mismatches.  0 = unlimited.  Overridden by stop_on_first."""

    stop_on_first: bool = True
    """Shorthand for max_mismatches=1."""

    strict_steps: bool = False
    """Raise StepError on any step-number discontinuity."""

    check_alignment: bool = True
    """Emit ALIGNMENTERROR when a memory access address is not naturally aligned
    to its access size (e.g. a 4-byte load at an odd address)."""

    expected_rtl_sha256: Optional[str] = None
    """If set, compare against _sha256(rtl_path) and emit BINARYHASHMISMATCH
    on mismatch.  Allows the manifest to pin a known-good log checksum."""

    expected_iss_sha256: Optional[str] = None
    """Same as expected_rtl_sha256 but for the ISS log."""

    # ── Program end ──────────────────────────────────────────────────────────
    rtl_ended: Any = None
    """The DUT side's own account of why its log stopped (#180):
    ``{"reason": "halt_write", "addr": "0x..."}``, for a testbench that halts on
    a store and so never retires the terminal self-loop Spike keeps retiring.
    None declares nothing, and an RTL log that ends before the ISS log is then a
    LENGTHMISMATCH.  The declaration is an attestation, checked against the logs
    and never trusted (see `_DeclaredStop`); one that fails a check is a finding
    of its own.  It is carried beside the logs, not in them: the commit-log
    schema has no log-level slot."""

    # ── Context ───────────────────────────────────────────────────────────────
    window: int = 32
    """Prior commits to attach as context in each mismatch record."""

    # ── Progress ─────────────────────────────────────────────────────────────
    progress_every: int = 100_000
    """Log a progress message every N steps (0 = disabled)."""

    def __post_init__(self) -> None:
        if self.xlen not in (32, 64):
            raise ValueError(f"xlen must be 32 or 64, got {self.xlen!r}")
        if self.window < 0:
            raise ValueError(f"window must be >= 0, got {self.window!r}")
        if self.stop_on_first:
            self.max_mismatches = 1

    @property
    def value_mask(self) -> int:
        return (1 << self.xlen) - 1

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "CompareConfig":
        d = dict(raw)
        if "extensions" in d:
            d["extensions"] = frozenset(d["extensions"])
        if "skip_fields" in d:
            d["skip_fields"] = frozenset(d["skip_fields"])
        if "ignored_csrs" in d:
            d["ignored_csrs"] = frozenset(
                int(x, 16) if isinstance(x, str) else int(x)
                for x in d["ignored_csrs"]
            )
        if "csr_masks" in d:
            d["csr_masks"] = {
                (int(k, 16) if isinstance(k, str) else int(k)):
                (int(v, 16) if isinstance(v, str) else int(v))
                for k, v in d["csr_masks"].items()
            }
        valid_keys = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        d = {k: v for k, v in d.items() if k in valid_keys}
        return cls(**d)


# ═══════════════════════════════════════════════════════════════════════════════
# Hex utilities
# ═══════════════════════════════════════════════════════════════════════════════

_HEX_RE = re.compile(r"^(0[xX])?[0-9A-Fa-f]+$")

# ── Schema compatibility helpers ──────────────────────────────────────────────
# Canonical AGENT-A schema uses "xN" register names and CSR mnemonics.
# These lookups let from_dict() accept both canonical and legacy formats.

_REG_NAME_TO_IDX: Dict[str, int] = {f"x{i}": i for i in range(32)}
_REG_NAME_TO_IDX.update({
    "zero": 0, "ra": 1,  "sp": 2,  "gp": 3,  "tp": 4,
    "t0":   5, "t1": 6,  "t2": 7,  "s0": 8,  "fp": 8, "s1": 9,
    "a0":  10, "a1": 11, "a2": 12, "a3": 13, "a4": 14,
    "a5":  15, "a6": 16, "a7": 17, "s2": 18, "s3": 19,
    "s4":  20, "s5": 21, "s6": 22, "s7": 23, "s8": 24,
    "s9":  25, "s10": 26,"s11": 27,"t3": 28, "t4": 29,
    "t5":  30, "t6": 31,
})

# CSR names resolve through the table the orchestrator reads too (#173).
from ava_shared.csr_names import csr_address  # noqa: E402


def _regs_dict_to_rd(regs: Dict[str, Any], mask: int):
    """Convert canonical regs object to (rd_idx, rd_val) or (None, None)."""
    for reg_name, hex_val in regs.items():
        idx = _REG_NAME_TO_IDX.get(reg_name.lower())
        if idx is not None:
            return idx, _parse_hex(hex_val, "regs." + reg_name) & mask
    return None, None


def _regs_dict_to_map(regs: Dict[str, Any], mask: int) -> Dict[Any, int]:
    """Every register write in a canonical regs object, keyed by register
    index (a name not in _REG_NAME_TO_IDX is kept lowercased), x0 dropped:
    x0 is architecturally zero and the schema forbids it in regs (#159)."""
    out: Dict[Any, int] = {}
    for reg_name, hex_val in regs.items():
        key = _REG_NAME_TO_IDX.get(str(reg_name).lower(), str(reg_name).lower())
        if key != 0:
            out[key] = _parse_hex(hex_val, "regs." + str(reg_name)) & mask
    return out


def _csrs_dict_to_list(csrs: Dict[str, Any], xlen: int):
    """Convert canonical csrs object to (list of CsrWrite, unknown names).

    A key that names no CSR is returned as unknown and is not a CsrWrite:
    it was once read as address 0, so two different unknown names compared
    equal (#173)."""
    mask = (1 << xlen) - 1
    result = []
    unknown = []
    for name_or_addr, hex_val in csrs.items():
        addr = csr_address(name_or_addr)
        if addr is None:
            unknown.append(str(name_or_addr))
            continue
        result.append(CsrWrite(
            csr=addr,
            val=_parse_hex(hex_val, "csrs." + str(name_or_addr)) & mask,
        ))
    return result, tuple(unknown)


def _parse_hex(value: Any, field_name: str = "?") -> int:
    """Parse a hex string or integer.  Raises ValueError on failure."""
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if not s:
        raise ValueError(f"Field {field_name!r} is empty")
    if not _HEX_RE.match(s):
        raise ValueError(
            f"Field {field_name!r} has non-hex value {s!r}; "
            "expected e.g. '0x1000' or '1000'"
        )
    return int(s, 16)


def _parse_hex_opt(value: Any, field_name: str = "?") -> Optional[int]:
    return None if value is None else _parse_hex(value, field_name)


def _fmt_hex(value: Optional[int], width: int = 8) -> Optional[str]:
    return None if value is None else f"0x{value:0{width}x}"


# ═══════════════════════════════════════════════════════════════════════════════
# Delta-based shadow state for context window
# ═══════════════════════════════════════════════════════════════════════════════
# Instead of storing the full to_dict() of every commit in the sliding window
# (which copies all optional fields even when unchanged), we store only the
# fields that *changed* from the previous commit.  On mismatch we reconstruct
# the full context by forward-replaying deltas from a base snapshot.
#
# Memory saving: a typical RV32IM commit writes 1 register + maybe 1 CSR.
# A full to_dict() is ~25 keys; a delta is 4-5 keys.  For a window of 32 the
# saving is ~5×: ~40 KB → ~8 KB per mismatch event on a 1M-instruction trace.
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class _DeltaEntry:
    """One commit's delta vs the previous commit in the window."""
    step:   int
    pc:     int
    instr:  int
    # changed fields only (None means "same as previous commit")
    rd:      Optional[int]  = None
    rd_val:  Optional[int]  = None
    mem_op:  Optional[str]  = None
    mem_addr:Optional[int]  = None
    mem_val: Optional[int]  = None
    trap:    Optional[bool] = None
    disasm:  Optional[str]  = None
    # Always stored (cheap, needed for context display)
    raw_csr_writes: Optional[str] = None   # JSON string, only when CSRs changed


class _DeltaWindow:
    """Fixed-depth sliding window that stores deltas, not full dicts.

    ``push(entry)`` is O(1).  ``snapshot()`` reconstructs the full list of
    dicts (for attaching to a Mismatch) in O(window) time.
    """

    def __init__(self, maxlen: int) -> None:
        self._maxlen  = max(maxlen, 0)
        self._ring:   Deque[_DeltaEntry] = deque(maxlen=self._maxlen)
        self._prev:   Optional[CommitEntry] = None   # type: ignore[name-defined]

    def push(self, entry: "CommitEntry") -> None:  # type: ignore[name-defined]
        if self._maxlen == 0:
            return
        p = self._prev
        delta = _DeltaEntry(
            step    = entry.step,
            pc      = entry.pc,
            instr   = entry.instr,
            rd      = entry.rd      if (p is None or entry.rd      != p.rd)      else None,
            rd_val  = entry.rd_val  if (p is None or entry.rd_val  != p.rd_val)  else None,
            mem_op  = entry.mem_op  if (p is None or entry.mem_op  != p.mem_op)  else None,
            mem_addr= entry.mem_addr if (p is None or entry.mem_addr!= p.mem_addr) else None,
            mem_val = entry.mem_val  if (p is None or entry.mem_val != p.mem_val)  else None,
            trap    = entry.trap    if (p is None or entry.trap    != p.trap)    else None,
            disasm  = entry.disasm  if (p is None or entry.disasm  != p.disasm)  else None,
            raw_csr_writes = (
                json.dumps([c.to_dict() for c in entry.csr_writes])
                if (p is None or entry.csr_writes != p.csr_writes)
                else None
            ),
        )
        self._ring.append(delta)
        self._prev = entry

    def snapshot(self) -> List[Dict[str, Any]]:
        """Reconstruct full commit dicts from stored deltas (forward replay)."""
        out: List[Dict[str, Any]] = []
        # Start with zero state
        state: Dict[str, Any] = {
            "rd": None, "rd_val": None, "mem_op": None,
            "mem_addr": None, "mem_val": None, "trap": False,
            "disasm": None, "csr_writes": [],
        }
        for d in self._ring:
            if d.rd       is not None: state["rd"]       = d.rd
            if d.rd_val   is not None: state["rd_val"]   = _fmt_hex(d.rd_val)
            if d.mem_op   is not None: state["mem_op"]   = d.mem_op
            if d.mem_addr is not None: state["mem_addr"] = _fmt_hex(d.mem_addr)
            if d.mem_val  is not None: state["mem_val"]  = _fmt_hex(d.mem_val)
            if d.trap     is not None: state["trap"]     = d.trap
            if d.disasm   is not None: state["disasm"]   = d.disasm
            if d.raw_csr_writes is not None:
                state["csr_writes"] = json.loads(d.raw_csr_writes)
            out.append({
                "step":       d.step,
                "pc":         _fmt_hex(d.pc),
                "instr":      _fmt_hex(d.instr),
                "rd":         state["rd"],
                "rd_val":     state["rd_val"],
                "mem_op":     state["mem_op"],
                "mem_addr":   state["mem_addr"],
                "mem_val":    state["mem_val"],
                "trap":       state["trap"],
                "disasm":     state["disasm"],
                "csr_writes": state["csr_writes"],
            })
        return out


# ═══════════════════════════════════════════════════════════════════════════════
# Core data structures
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class CsrWrite:
    csr: int   # CSR address as int
    val: int   # written value (XLEN-masked)

    def to_dict(self) -> Dict[str, str]:
        return {"csr": f"0x{self.csr:03x}", "val": f"0x{self.val:08x}"}

    @staticmethod
    def from_dict(d: Dict[str, Any], xlen: int) -> "CsrWrite":
        mask = (1 << xlen) - 1
        return CsrWrite(
            csr=_parse_hex(d["csr"], "csr.csr"),
            val=_parse_hex(d["val"], "csr.val") & mask,
        )



def _mem_from_canonical(d: Dict[str, Any], mask: int):
    """Extract (addr, val, op, size, errors) from canonical mem_writes/mem_reads.

    Returns (None, None, None, None, []) when neither array is present, so the
    caller can fall back to the legacy flat fields.

    Per AGENT_A/commitlog.schema.json a store may emit TWO entries when it
    crosses a word boundary.  CommitEntry holds a single address/value pair, so
    only the first entry can participate in the comparison.  Truncating that
    silently would recreate the very bug this function fixes -- a divergence in
    the second half would read as PASS -- so the extra entries are reported as
    a schema violation rather than dropped quietly.
    """
    errs: List[str] = []
    for key, op in (("mem_writes", "store"), ("mem_reads", "load")):
        arr = d.get(key)
        if not arr or not isinstance(arr, list):
            continue
        if len(arr) > 1:
            errs.append(
                f"{key} has {len(arr)} entries; only the first participates in "
                f"comparison (unaligned access: see commitlog.schema.json)")
        first = arr[0]
        if not isinstance(first, dict):
            errs.append(f"{key}[0] is not an object")
            return None, None, None, None, errs
        addr = first.get("addr")
        data = first.get("data")
        return (
            None if addr is None else _parse_hex(addr, f"{key}[0].addr") & mask,
            None if data is None else _parse_hex(data, f"{key}[0].data") & mask,
            op,
            (lambda v: int(v) if v is not None else None)(first.get("size")),
            errs,
        )
    return None, None, None, None, errs


def _store_addrs(d: Dict[str, Any], mask: int, mem_op: Optional[str],
                 mem_addr: Optional[int]) -> Tuple[int, ...]:
    """Addresses of all the stores a record reports.

    `mem_writes` wins when it is a list, as in the orchestrator's `_stores`;
    otherwise the legacy flat fields.  An address that does not parse is left
    out, so it can never match a declared halt address.
    """
    writes = d.get("mem_writes")
    if isinstance(writes, list):
        out: List[int] = []
        for w in writes:
            if isinstance(w, dict) and w.get("addr") is not None:
                try:
                    out.append(_parse_hex(w["addr"], "mem_writes.addr") & mask)
                except ValueError:
                    pass
        return tuple(out)
    if mem_op == "store" and mem_addr is not None:
        return (mem_addr,)
    return ()


def _trap_from_canonical(d: Dict[str, Any], mask: int):
    """Extract (cause, tval, epc, tvec) from a canonical nested trap object.

    Returns four Nones when `trap` is absent or is not a dict, so the caller
    falls back to the legacy top-level trap_cause/trap_tval/trap_pc/trap_tvec.
    """
    t = d.get("trap")
    if not isinstance(t, dict):
        return None, None, None, None

    def _g(k: str):
        v = t.get(k)
        return None if v is None else _parse_hex(v, f"trap.{k}") & mask

    return _g("cause"), _g("tval"), _g("epc"), _g("tvec")


@dataclass
class CommitEntry:
    """One decoded, XLEN-masked commit-log record.

    All numeric fields are stored as Python ints after normalisation,
    so comparison is pure integer equality — no string juggling.
    """
    # Required
    step:  int
    pc:    int
    instr: int
    trap:  bool

    # Write-back
    rd:      Optional[int] = None
    rd_val:  Optional[int] = None

    # Source registers (context only, never compared by default)
    rs1:     Optional[int] = None
    rs1_val: Optional[int] = None
    rs2:     Optional[int] = None
    rs2_val: Optional[int] = None

    # Memory
    mem_addr: Optional[int] = None
    mem_val:  Optional[int] = None
    mem_op:   Optional[str] = None   # "load" | "store" | "amo"
    mem_size: Optional[int] = None   # bytes

    # CSR side-effects
    csr_writes: List[CsrWrite] = field(default_factory=list)
    # `csrs` keys that name no CSR (#173).  Not in csr_writes, never compared:
    # each is reported as csr_name_unknown:<name>:<side>.
    unknown_csrs: Tuple[str, ...] = ()

    # Trap / interrupt
    trap_cause: Optional[int] = None
    trap_tval:  Optional[int] = None
    trap_pc:    Optional[int] = None
    trap_tvec:  Optional[int] = None

    # Privilege
    privilege: Optional[str] = None   # "M" | "S" | "U"

    # Metadata (never compared)
    disasm: Optional[str] = None
    lineno: int           = 0
    raw_pc: str           = ""

    # Every register write of the record, keyed by index, x0 dropped; None
    # when the record does not report register writes (#159).
    reg_writes:      Optional[Dict[Any, int]] = None

    # Set by reader
    x0_violation:    bool = False  # x0 written non-zero, anywhere in the record
    x0_val:          Optional[int] = None  # the value it was written with (#196)
    schema_violation: bool = False  # record failed optional-field type checks
    schema_errors:   List[str] = field(default_factory=list)  # human-readable reasons

    # Compared fields the record did not carry at all (key absent or null), as
    # opposed to carrying them empty: "regs", "stores", "csrs".  Set by from_dict (#164, #176).
    unreported:      FrozenSet[str] = field(default_factory=frozenset)

    # Address of every store the record reports (mem_writes may hold two for an
    # access that crosses a word); the comparison itself reads only the first.
    # Used to check a declared halt write (#180).  Never compared.
    store_addrs:     Tuple[int, ...] = ()

    @staticmethod
    def from_dict(
        d:      Dict[str, Any],
        *,
        xlen:   int = 32,
        lineno: int = 0,
        source: str = "",
    ) -> "CommitEntry":
        mask = (1 << xlen) - 1

        def _h(k: str) -> Optional[int]:
            v = d.get(k)
            return None if v is None else _parse_hex(v, k) & mask

        # ── Field compatibility: canonical schema uses "seq"; legacy used "step"
        if "seq" not in d and "step" not in d:
            raise KeyError(
                "Required field 'seq' (or legacy 'step') missing at line " + str(lineno)
                + (" in " + repr(source) if source else "")
            )
        for req in ("pc", "instr"):
            if req not in d:
                raise KeyError(
                    "Required field " + repr(req) + " missing at line " + str(lineno)
                    + (" in " + repr(source) if source else "")
                )

        # CSR list: canonical "csrs" dict OR legacy "csr_writes" list
        unknown_csrs: Tuple[str, ...] = ()
        if "csrs" in d and isinstance(d["csrs"], dict):
            csr_list, unknown_csrs = _csrs_dict_to_list(d["csrs"], xlen)
            for name in unknown_csrs:
                _log.warning("%s:%d: csrs names %r, which is no CSR: reported as unknown (#173)",
                             source or "?", lineno, name)
        else:
            raw_csrs = d.get("csr_writes") or []
            if not isinstance(raw_csrs, list):
                raise ValueError("'csr_writes' must be a list at line " + str(lineno))
            csr_list = [CsrWrite.from_dict(c, xlen) for c in raw_csrs]

        raw_pc = str(d["pc"])
        pc_int = _parse_hex(raw_pc, "pc") & mask

        # ── Memory: canonical "mem_writes"/"mem_reads" arrays OR legacy flat
        #    "mem_addr"/"mem_val"/"mem_op".  Same widening pattern already used
        #    for csrs/csr_writes and regs/rd above.  Without this branch, every
        #    canonical record lost its memory data during parsing and the
        #    comparator compared None to None -- reporting PASS on runs that
        #    contained real store-data corruption.
        c_addr, c_val, c_op, c_size, mem_errs = _mem_from_canonical(d, mask)

        # ── Trap: canonical nested object OR legacy top-level fields.
        c_cause, c_tval, c_epc, c_tvec = _trap_from_canonical(d, mask)

        # Register writeback: canonical "regs" dict OR legacy "rd"/"rd_val"
        if "regs" in d and isinstance(d["regs"], dict):
            rd, rd_val = _regs_dict_to_rd(d["regs"], mask)
            reg_writes = _regs_dict_to_map(d["regs"], mask)
        else:
            _rd_raw = d.get("rd")
            rd      = int(_rd_raw) if _rd_raw is not None else None
            rd_val  = _h("rd_val")
            reg_writes = None if rd is None else ({} if rd == 0 else {rd: rd_val})

        e = CommitEntry(
            step        = int(d.get("seq", d.get("step", 0))),
            pc          = pc_int,
            instr       = _parse_hex(d["instr"], "instr") & mask,
            # Schema: trap is non-null when a trap is taken.  bool({}) is
            # False, so a present-but-empty object would silently read as "no
            # trap"; presence is the signal for the canonical nested form.
            trap        = (isinstance(d.get("trap"), dict)
                           or bool(d.get("trap", False))),
            rd          = int(rd) if rd is not None else None,
            rd_val      = rd_val,
            reg_writes  = reg_writes,
            rs1         = (lambda v: int(v) if v is not None else None)(d.get("rs1")),
            rs1_val     = _h("rs1_val"),
            rs2         = (lambda v: int(v) if v is not None else None)(d.get("rs2")),
            rs2_val     = _h("rs2_val"),
            mem_addr    = c_addr if c_op else _h("mem_addr"),
            mem_val     = c_val  if c_op else _h("mem_val"),
            mem_op      = c_op   or d.get("mem_op"),
            mem_size    = (c_size if c_op else
                           (lambda v: int(v) if v is not None else None)(d.get("mem_size"))),
            csr_writes  = csr_list,
            unknown_csrs = unknown_csrs,
            trap_cause  = c_cause if c_cause is not None else _h("trap_cause"),
            trap_tval   = c_tval  if c_tval  is not None else _h("trap_tval"),
            trap_pc     = c_epc   if c_epc   is not None else _h("trap_pc"),
            trap_tvec   = c_tvec  if c_tvec  is not None else _h("trap_tvec"),
            privilege   = d.get("privilege") or d.get("priv"),
            disasm      = d.get("disasm"),
            lineno      = lineno,
            raw_pc      = raw_pc,
            unreported  = frozenset(
                name for name, keys in (
                    ("regs",   ("regs", "rd")),
                    ("stores", ("mem_writes", "mem_reads", "mem_op", "mem_addr")),
                    ("csrs",   ("csrs", "csr_writes")),
                ) if all(d.get(k) is None for k in keys)
            ),
            store_addrs = _store_addrs(d, mask, c_op or d.get("mem_op"),
                                       c_addr if c_op else _h("mem_addr")),
        )
        # x0 written non-zero, in any position of regs, not only the first
        # register (#196).  reg_writes has dropped x0, so it is read here.
        if isinstance(d.get("regs"), dict):
            for reg_name, hex_val in d["regs"].items():
                if _REG_NAME_TO_IDX.get(str(reg_name).lower()) == 0:
                    v = _parse_hex(hex_val, "regs." + str(reg_name)) & mask
                    if v != 0:
                        e.x0_val = v
        elif e.rd == 0 and e.rd_val is not None and e.rd_val != 0:
            e.x0_val = e.rd_val
        e.x0_violation = e.x0_val is not None

        # ── Schema validation: optional-field type/range checks ───────────────
        schema_errs: List[str] = list(mem_errs)
        if e.rd is not None and not (0 <= e.rd <= 31):
            schema_errs.append(f"rd={e.rd} out of range 0-31")
        if e.rs1 is not None and not (0 <= e.rs1 <= 31):
            schema_errs.append(f"rs1={e.rs1} out of range 0-31")
        if e.rs2 is not None and not (0 <= e.rs2 <= 31):
            schema_errs.append(f"rs2={e.rs2} out of range 0-31")
        if e.mem_op is not None and e.mem_op not in ("load", "store", "amo"):
            schema_errs.append(f"mem_op={e.mem_op!r} not in {{load,store,amo}}")
        if e.mem_size is not None and e.mem_size not in (1, 2, 4, 8):
            schema_errs.append(f"mem_size={e.mem_size} not in {{1,2,4,8}}")
        if e.privilege is not None and e.privilege not in ("M", "S", "U"):
            schema_errs.append(f"privilege={e.privilege!r} not in {{M,S,U}}")
        if e.step < 0:
            schema_errs.append(f"step={e.step} is negative")
        if schema_errs:
            e.schema_violation = True
            e.schema_errors    = schema_errs
        return e

    def to_dict(self) -> Dict[str, Any]:
        def _h(v: Optional[int], w: int = 8) -> Optional[str]:
            return None if v is None else f"0x{v:0{w}x}"
        return {
            "step":       self.step,
            "pc":         _h(self.pc),
            "instr":      _h(self.instr),
            "disasm":     self.disasm,
            "trap":       self.trap,
            "rd":         self.rd,
            "rd_val":     _h(self.rd_val),
            "rs1":        self.rs1,
            "rs1_val":    _h(self.rs1_val),
            "rs2":        self.rs2,
            "rs2_val":    _h(self.rs2_val),
            "mem_addr":   _h(self.mem_addr),
            "mem_val":    _h(self.mem_val),
            "mem_op":     self.mem_op,
            "mem_size":   self.mem_size,
            "csr_writes": [c.to_dict() for c in self.csr_writes],
            "trap_cause": _h(self.trap_cause),
            "trap_tval":  _h(self.trap_tval),
            "trap_pc":    _h(self.trap_pc),
            "trap_tvec":  _h(self.trap_tvec),
            "privilege":  self.privilege,
            "lineno":     self.lineno,
            "schema_violation": self.schema_violation if self.schema_violation else None,
            "schema_errors":    self.schema_errors    if self.schema_errors    else None,
        }

    def fmt_pc(self)    -> str: return f"0x{self.pc:08x}"
    def fmt_instr(self) -> str: return f"0x{self.instr:08x}"


@dataclass
class Mismatch:
    """One classified divergence event, compatible with AVA VerificationResult.bugs."""
    mismatch_type:   MismatchType
    severity:        Severity
    description:     str
    step:            int
    rtl_entry:       Optional[Dict[str, Any]]
    iss_entry:       Optional[Dict[str, Any]]
    differing_field: Optional[str] = None
    rtl_value:       Optional[str] = None
    iss_value:       Optional[str] = None
    repro_cmd:       Optional[str] = None
    context_window:  List[Dict[str, Any]] = field(default_factory=list)
    elapsed_s:       float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["mismatch_type"] = self.mismatch_type.value
        d["severity"]      = self.severity.value
        return d

    def to_ava_bug(self) -> str:
        """AVA VerificationResult.bugs compatible string."""
        return (
            f"[{self.severity.value}] step={self.step} "
            f"{self.mismatch_type.value}: {self.description} "
            f"(rtl={self.rtl_value!r} iss={self.iss_value!r})"
        )

    def to_github_annotation(self, filename: str = "commitlog") -> str:
        level = "error" if self.severity in (Severity.CRITICAL, Severity.ERROR) else "warning"
        return (
            f"::{level} file={filename},line={self.step},"
            f"title={self.mismatch_type.value}::"
            f"{self.description} (rtl={self.rtl_value} iss={self.iss_value})"
        )


@dataclass
class CompareStats:
    total_steps:           int   = 0
    total_mismatches:      int   = 0
    rtl_parse_warnings:    int   = 0
    iss_parse_warnings:    int   = 0
    rtl_x0_violations:     int   = 0
    iss_x0_violations:     int   = 0
    rtl_step_anomalies:    int   = 0
    iss_step_anomalies:    int   = 0
    first_divergence_step: Optional[int] = None
    elapsed_s:             float = 0.0
    mismatch_by_type:      Dict[str, int] = field(
        default_factory=lambda: defaultdict(int)
    )

    def record(self, m: Mismatch) -> None:
        self.total_mismatches += 1
        self.mismatch_by_type[m.mismatch_type.value] += 1
        if self.first_divergence_step is None:
            self.first_divergence_step = m.step

    def to_dict(self) -> Dict[str, Any]:
        # NB: dataclasses.asdict() cannot reconstruct a defaultdict field on
        # Python 3.10 (its ctor reads the first positional arg as a factory),
        # so build the dict from the instance and coerce defaultdicts to dict.
        return {k: (dict(v) if isinstance(v, defaultdict) else v)
                for k, v in vars(self).items()}


@dataclass
class CompareResult:
    """
    Top-level result object.  Import-and-use example for AVA::

        from compare_commitlogs import compare_logs
        result = compare_logs("rtl.commitlog.jsonl", "iss.commitlog.jsonl", seed=42)
        verification_result.bugs.extend(result.bugs)
        if not result.passed:
            Path("bug_report.json").write_text(
                json.dumps(result.to_bug_report(), indent=2))
    """
    passed:     bool
    stats:      CompareStats
    mismatches: List[Mismatch]    = field(default_factory=list)
    rtl_log:    str               = ""
    iss_log:    str               = ""
    rtl_sha256: Optional[str]     = None
    iss_sha256: Optional[str]     = None
    seed:       Optional[int]     = None
    rtl_bin:    Optional[str]     = None
    iss_bin:    Optional[str]     = None
    config:     Optional[Dict]    = None
    # Fields exactly one side reported, as `field_not_reported:<field>:<side>`.
    # Their presence makes the run incomplete, not mismatched (#164).
    incomplete_reasons: List[str] = field(default_factory=list)
    # Per field, the entries where neither side reported it: not compared.
    not_compared: Dict[str, int]  = field(default_factory=dict)
    # Set when the RTL log legitimately ended before the ISS's terminal
    # self-loop on a declared halt write: what was declared and what was cut (#180).
    program_end: Optional[Dict[str, Any]] = None
    # Each side's header list, or LEGACY_FIELDS_REPORTED for a headerless log (#177).
    fields_reported: Dict[str, Any] = field(default_factory=dict)
    # Compared fields neither side's header lists: not compared, never equal.
    fields_not_compared: List[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        """passed, failed (a mismatch; it outranks a gap), or incomplete."""
        if self.mismatches:
            return "failed"
        return "incomplete" if self.incomplete_reasons else "passed"

    @property
    def bugs(self) -> List[str]:
        """Drop-in for AVA VerificationResult.bugs."""
        return [m.to_ava_bug() for m in self.mismatches]

    @property
    def total_steps(self) -> int:
        return self.stats.total_steps

    # ── JSON bug report ───────────────────────────────────────────────────────
    def to_bug_report(self) -> Dict[str, Any]:
        # AVA-contract reprocmd: a single line that re-runs the failing seed
        # through the RTL+ISS pipeline. Format: --seed N --binary PATH --iss PATH
        reprocmd: Optional[str] = None
        if self.mismatches:
            _parts: List[str] = []
            if self.seed is not None:
                _parts.append(f"--seed {self.seed}")
            if self.rtl_bin:
                _parts.append(f"--binary {shlex.quote(self.rtl_bin)}")
            if self.iss_bin:
                _parts.append(f"--iss {shlex.quote(self.iss_bin)}")
            # If no binary info, fall back to comparator repro
            reprocmd = (
                " ".join(_parts) if _parts else self.mismatches[0].repro_cmd
            )

        return {
            "schema_version": "3.0",
            "tool":           f"compare_commitlogs.py v{__version__}",
            "passed":         self.passed,
            "status":         self.status,
            "incomplete_reasons": list(self.incomplete_reasons),
            "not_compared":   dict(self.not_compared),
            "fields_reported": dict(self.fields_reported),
            "fields_not_compared": list(self.fields_not_compared),
            "program_end":    self.program_end,
            "stats":          self.stats.to_dict(),
            "rtl_log":        self.rtl_log,
            "iss_log":        self.iss_log,
            "rtl_sha256":     self.rtl_sha256,
            "iss_sha256":     self.iss_sha256,
            "seed":           self.seed,
            "rtl_bin":        self.rtl_bin,
            "iss_bin":        self.iss_bin,
            # AVA contract: reprocmd = single-line simulator re-run command
            "reprocmd":       reprocmd,
            # Full comparator repro (re-runs just the comparison, not the sim)
            "comparator_repro_cmd": self.mismatches[0].repro_cmd if self.mismatches else None,
            "config":         self.config,
            "mismatches":     [m.to_dict() for m in self.mismatches],
            "ava_bugs":       self.bugs,
        }

    # ── SARIF v2.1 ────────────────────────────────────────────────────────────
    def to_sarif(self) -> Dict[str, Any]:
        rules = [
            {
                "id":   mt.value,
                "name": mt.value.replace("_", " ").title(),
                "shortDescription": {"text": mt.human},
                "defaultConfiguration": {"level": _SARIF_LEVEL[_SEVERITY_MAP[mt]]},
            }
            for mt in MismatchType
        ]
        results_list = []
        for m in self.mismatches:
            results_list.append({
                "ruleId":  m.mismatch_type.value,
                "level":   _SARIF_LEVEL[m.severity],
                "message": {"text": m.description},
                "locations": [{
                    "logicalLocations": [{
                        "name":          (m.rtl_entry or {}).get("pc", "?"),
                        "decoratedName": f"step={m.step}",
                        "kind":          "commitStep",
                    }]
                }],
                "properties": {"rtl_value": m.rtl_value, "iss_value": m.iss_value},
            })
        return {
            "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0.json",
            "version": "2.1.0",
            "runs": [{
                "tool":    {"driver": {
                    "name":    "compare_commitlogs",
                    "version": __version__,
                    "rules":   rules,
                }},
                "results": results_list,
            }],
        }

    # ── JUnit XML ─────────────────────────────────────────────────────────────
    def to_junit_xml(self) -> str:
        suite = ET.Element(
            "testsuite",
            name="commit_log_comparison",
            tests=str(self.stats.total_steps),
            failures=str(self.stats.total_mismatches),
            errors="1" if self.status == "incomplete" else "0",
            time=f"{self.stats.elapsed_s:.3f}",
        )
        if self.status == "incomplete":
            tc = ET.SubElement(suite, "testcase",
                               name="full_log_comparison",
                               classname="CommitLogComparator",
                               time=f"{self.stats.elapsed_s:.3f}")
            err = ET.SubElement(tc, "error",
                                message="could not compare: " + ", ".join(self.incomplete_reasons),
                                attrib={"type": "incomplete"})
            err.text = "\n".join(self.incomplete_reasons)
        elif self.passed:
            tc = ET.SubElement(suite, "testcase",
                               name="full_log_comparison",
                               classname="CommitLogComparator",
                               time=f"{self.stats.elapsed_s:.3f}")
            ET.SubElement(tc, "system-out").text = (
                f"PASS — {self.stats.total_steps:,} steps compared"
            )
        else:
            for m in self.mismatches:
                tc = ET.SubElement(suite, "testcase",
                                   name=f"step_{m.step}_{m.mismatch_type.value}",
                                   classname="CommitLogComparator",
                                   time="0")
                fail = ET.SubElement(tc, "failure",
                                     message=m.description,
                                     attrib={"type": m.mismatch_type.value})
                fail.text = (
                    f"step={m.step}\n"
                    f"type={m.mismatch_type.value}\n"
                    f"severity={m.severity.value}\n"
                    f"rtl={m.rtl_value}\n"
                    f"iss={m.iss_value}\n"
                    f"repro: {m.repro_cmd}"
                )
        try:
            ET.indent(suite, space="  ")
        except AttributeError:
            pass   # Python < 3.9 — skip indentation
        return ET.tostring(suite, encoding="unicode", xml_declaration=False)

    # ── Markdown ──────────────────────────────────────────────────────────────
    def to_markdown(self) -> str:
        lines = [
            "# Commit Log Comparison Report",
            "",
            f"**Tool:** compare_commitlogs.py v{__version__}  ",
            f"**RTL log:** `{self.rtl_log}`  ",
            f"**ISS log:** `{self.iss_log}`  ",
            f"**Seed:** `{self.seed}`  ",
            f"**Steps:** {self.stats.total_steps:,}  ",
            f"**Status:** {'✅ PASS' if self.passed else '❌ MISMATCH'}"
            if self.status != "incomplete" else
            "**Status:** ⚠ INCOMPLETE — could not compare: "
            + ", ".join(f"`{r}`" for r in self.incomplete_reasons),
            "",
        ]
        if self.mismatches:
            lines += [
                "## Mismatches",
                "",
                "| # | Step | Type | Severity | Field | RTL | ISS |",
                "|---|------|------|----------|-------|-----|-----|",
            ]
            for i, m in enumerate(self.mismatches, 1):
                lines.append(
                    f"| {i} | {m.step} | `{m.mismatch_type.value}` "
                    f"| {m.severity.value} "
                    f"| `{m.differing_field or '—'}` "
                    f"| `{m.rtl_value or '—'}` "
                    f"| `{m.iss_value or '—'}` |"
                )
            lines += ["", "## Statistics", "", "| Type | Count |", "|------|-------|"]
            for k, v in sorted(self.stats.mismatch_by_type.items(), key=lambda x: -x[1]):
                lines.append(f"| `{k}` | {v} |")
            if self.mismatches[0].repro_cmd:
                lines += ["", "## Reproduction", "", "```bash",
                           self.mismatches[0].repro_cmd, "```"]
            if self.mismatches and self.mismatches[0].context_window:
                lines += ["", "## Context (last commits before first divergence)", "", "```"]
                for c in self.mismatches[0].context_window[-8:]:
                    lines.append(
                        f"  step={c.get('step','?'):>7}  "
                        f"pc={c.get('pc','?')}  "
                        f"instr={c.get('instr','?')}  "
                        f"{c.get('disasm','')}"
                    )
                lines.append("```")
        return "\n".join(lines) + "\n"


# ═══════════════════════════════════════════════════════════════════════════════
# Log reader — transparent decompression, BOM, tolerance
# ═══════════════════════════════════════════════════════════════════════════════

def _open_log_file(path: str) -> io.TextIOBase:
    """Open a JSONL commit log with transparent decompression and BOM stripping.

    Supports: .gz  .bz2  .lzma  .xz  (plain text otherwise)
    Also accepts ``"-"`` for stdin.
    Raises LogFormatError on missing file or open failure.
    """
    if path == "-":
        return io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8-sig")
    p = Path(path)
    if not p.exists():
        raise LogFormatError(f"Commit log not found: {path!r}")
    suffix = p.suffix.lower()
    try:
        if suffix == ".gz":
            return gzip.open(str(p), "rt", encoding="utf-8-sig")   # type: ignore[return-value]
        if suffix == ".bz2":
            return bz2.open(str(p), "rt", encoding="utf-8-sig")    # type: ignore[return-value]
        if suffix in (".lzma", ".xz"):
            return lzma.open(str(p), "rt", encoding="utf-8-sig")   # type: ignore[return-value]
        return open(str(p), "r", encoding="utf-8-sig")             # type: ignore[return-value]
    except (OSError, EOFError, Exception) as exc:
        raise LogFormatError(f"Cannot open {path!r}: {exc}") from exc


def _sha256(path: str) -> Optional[str]:
    """Return SHA-256 hex digest of *path*, or None if unavailable."""
    if path == "-":
        return None
    p = Path(path)
    if not p.exists():
        return None
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _parse_header(obj: Dict[str, Any], where: str) -> List[str]:
    """The sorted fields_reported of a header record, or MalformedLogError.

    The header's shape is the schema's `$defs.log_header`: exactly
    `{"_header": {"schema_version": "2.2.0" or "2.3.0", "fields_reported": [...]}}`,
    the list holding distinct declarable names (docs/dut_commit_log.md section 4)."""
    def bad(why: str) -> MalformedLogError:
        return MalformedLogError(f"{where}: malformed log: header {why}")

    extra = sorted(k for k in obj if k != HEADER_KEY)
    if extra:
        raise bad(f"record carries {extra} besides {HEADER_KEY!r}")
    h = obj[HEADER_KEY]
    if not isinstance(h, dict):
        raise bad(f"{HEADER_KEY!r} is a {type(h).__name__}, not an object")
    for k in sorted(set(h) - {"schema_version", "fields_reported"}):
        raise bad(f"key {k!r} is not defined by the format")
    for k in ("schema_version", "fields_reported"):
        if k not in h:
            raise bad(f"has no {k!r}")
    if h["schema_version"] not in HEADER_SCHEMA_VERSIONS:
        raise bad(f"schema_version is {h['schema_version']!r}, not one of {HEADER_SCHEMA_VERSIONS}")
    fr = h["fields_reported"]
    if not isinstance(fr, list):
        raise bad(f"fields_reported is a {type(fr).__name__}, not a list")
    for name in fr:
        if not isinstance(name, str) or name not in DECLARABLE_FIELDS:
            why = ("an identity field, carried by every record" if name in IDENTITY_FIELDS
                   else "not a field a producer may leave out")
            raise bad(f"lists {name!r}, which is {why}")
        if fr.count(name) > 1:
            raise bad(f"lists {name!r} more than once")
    return sorted(fr)


def _check_declared(d: Any, declared: FrozenSet[str], where: str) -> None:
    """Hold one record to its log's header, rules 1 and 4 (#177): every listed
    field present (null is a value), nothing unlisted, even null.  Null is
    "reported, none" only where the schema has a null (#192)."""
    if not isinstance(d, dict):
        return      # not a record at all: from_dict reports it as today
    for f in sorted(declared):
        if f not in d:
            raise MalformedLogError(
                f"{where}: malformed log: {f!r} is listed in fields_reported but missing "
                f"from this record (under a header, null is 'none here'; absence is not)")
        if d[f] is None and f in NON_NULLABLE_FIELDS:
            raise MalformedLogError(
                f"{where}: malformed log: {f!r} is null, which the schema does not allow "
                f"(under a header null is 'reported, none', and {f!r} has no null)")
    for f in sorted(DECLARABLE_FIELDS - declared):
        if f in d:
            raise MalformedLogError(
                f"{where}: malformed log: this record carries {f!r}, which "
                f"fields_reported does not list")
    for k in sorted(_LEGACY_KEYS):
        if k in d:
            raise MalformedLogError(
                f"{where}: malformed log: this record carries {k!r}, the legacy "
                f"spelling of {_LEGACY_KEYS[k]!r}; a declared log uses the schema's names")


#: Why a run whose DUT took an interrupt is never a pass.
INTERRUPT_NOT_MODELLED = "interrupt_timing_not_modelled"


def _is_interrupt_record(d: Any, xlen: int) -> bool:
    """A record of an interrupt taken (#191): no instruction word, and a trap
    whose cause has the interrupt bit."""
    trap = d.get("trap") if isinstance(d, dict) else None
    if not isinstance(trap, dict) or d.get("instr") != "":
        return False
    try:
        return bool(_parse_hex(trap.get("cause"), "trap.cause") >> (xlen - 1) & 1)
    except (ValueError, TypeError):
        return False


def _iter_commits(
    fh:               io.TextIOBase,
    *,
    path:             str,
    xlen:             int          = 32,
    max_parse_errors: int          = 10,
    stats:            Optional[CompareStats] = None,
    side:             str          = "?",
    header_box:       Optional[Dict[str, Any]] = None,
) -> Iterator[CommitEntry]:
    """Yield CommitEntry objects from an open JSONL handle.

    Handles:
    * Blank lines and lines starting with # or //
    * A header record on the first line (#177): never yielded.  Its
      fields_reported goes into ``header_box["fields"]`` before any entry is
      yielded; a headerless log puts LEGACY_FIELDS_REPORTED there.  Under a
      header every record is held to it, and a record or header that breaks
      it raises MalformedLogError whatever max_parse_errors says
    * Malformed JSON: warn-and-skip up to max_parse_errors, then stop
    * CommitEntry validation failures: same tolerance
    * x0 invariant violations: sets entry.x0_violation, increments stats
    """
    parse_errors = 0
    first = True
    declared: Optional[FrozenSet[str]] = None
    n_records = 0
    box = header_box if header_box is not None else {}
    for lineno, raw in enumerate(fh, 1):
        stripped = raw.strip()
        if not stripped or stripped[0] in ("#", "/"):
            continue

        where = f"[{side}] {path}:{lineno}"
        try:
            d = json.loads(stripped)
        except json.JSONDecodeError as exc:
            if first:
                first = False
                box["fields"] = LEGACY_FIELDS_REPORTED
            parse_errors += 1
            _log.warning("[%s] %s:%d: JSON error: %s", side, path, lineno, exc)
            if stats is not None:
                if side == "RTL":
                    stats.rtl_parse_warnings += 1
                else:
                    stats.iss_parse_warnings += 1
            if max_parse_errors == 0:
                raise ParseError(path, lineno, stripped, exc)
            if parse_errors >= max_parse_errors:
                _log.error("[%s] %s: max_parse_errors=%d reached — stopping stream",
                           side, path, max_parse_errors)
                return
            continue

        if isinstance(d, dict) and HEADER_KEY in d:
            if not first:
                raise MalformedLogError(
                    f"{where}: malformed log: a header record must be the first line, and "
                    f"only one is allowed" + (" (this is a second header)" if declared is not None else ""))
            first = False
            declared = frozenset(_parse_header(d, where))
            box["fields"] = sorted(declared)
            continue
        if first:
            first = False
            box["fields"] = LEGACY_FIELDS_REPORTED
        if declared is not None:
            _check_declared(d, declared, where)

        # An interrupt the DUT took: nothing from here on can be compared, the
        # ISS is not interrupt-injected.  The rest of a declared log is still
        # held to its header.
        if side == "RTL" and (box.get("interrupted") or _is_interrupt_record(d, xlen)):
            box["interrupted"] = True
            n_records += 1
            continue

        try:
            entry = CommitEntry.from_dict(d, xlen=xlen, lineno=lineno, source=path)
        except (KeyError, ValueError, TypeError) as exc:
            parse_errors += 1
            _log.warning("[%s] %s:%d: Entry error: %s", side, path, lineno, exc)
            if stats is not None:
                if side == "RTL":
                    stats.rtl_parse_warnings += 1
                else:
                    stats.iss_parse_warnings += 1
            if max_parse_errors == 0:
                raise LogFormatError(f"[{side}] {path}:{lineno}: {exc}") from exc
            if parse_errors >= max_parse_errors:
                _log.error("[%s] max_parse_errors reached — stopping", side)
                return
            continue

        if entry.x0_violation:
            _log.warning("[%s] x0 invariant violated: line=%d step=%d pc=%s",
                         side, lineno, entry.step, entry.fmt_pc())
            if stats is not None:
                if side == "RTL":
                    stats.rtl_x0_violations += 1
                else:
                    stats.iss_x0_violations += 1

        if entry.schema_violation:
            _log.warning("[%s] schema violation: line=%d step=%d: %s",
                         side, lineno, entry.step, "; ".join(entry.schema_errors))

        # A header that does not list trap: this producer cannot see traps, so
        # the absent key is "not reported", not "no trap" (#177).  A headerless
        # log keeps reading it as "no trap", as before.
        if declared is not None and "trap" not in declared:
            entry.unreported = entry.unreported | {"trap"}
        # A header that lists mem_writes: the key is on every record, and its
        # null is "no store here", the only way the schema can say it -- not
        # "not reported" (#192).  A headerless null keeps meaning not reported.
        if declared is not None and "mem_writes" in declared:
            entry.unreported = entry.unreported - {"stores"}

        n_records += 1
        yield entry

    if first:
        box["fields"] = LEGACY_FIELDS_REPORTED      # an empty log declares nothing
    elif declared is not None and n_records == 0:
        raise MalformedLogError(f"[{side}] {path}: malformed log: a header and no records")


# ═══════════════════════════════════════════════════════════════════════════════
# Step continuity validator
# ═══════════════════════════════════════════════════════════════════════════════

class _StepValidator:
    """Track step-number sequence for one side; report anomalies."""

    def __init__(self, side: str) -> None:
        self._side = side
        self._last: Optional[int] = None
        self._seen: Set[int]      = set()

    def check(self, entry: CommitEntry, stats: CompareStats) -> Optional[Mismatch]:
        step = entry.step

        if self._last is None:
            self._last = step - 1   # first entry: init without check

        m: Optional[Mismatch] = None

        if step in self._seen:
            m = Mismatch(
                mismatch_type   = MismatchType.SEQ_GAP,
                severity        = Severity.CRITICAL,
                description     = (
                    f"[{self._side}] Duplicate step={step} at pc={entry.fmt_pc()}"
                ),
                step            = step,
                rtl_entry       = entry.to_dict(),
                iss_entry       = None,
                differing_field = "step",
                rtl_value       = str(step),
                iss_value       = f"dup (last={self._last})",
            )
            if self._side == "RTL":
                stats.rtl_step_anomalies += 1
            else:
                stats.iss_step_anomalies += 1

        elif step != self._last + 1:
            direction = "gap" if step > self._last + 1 else "reorder"
            m = Mismatch(
                mismatch_type   = MismatchType.SEQ_GAP,
                severity        = Severity.CRITICAL,
                description     = (
                    f"[{self._side}] Step {direction}: "
                    f"expected {self._last+1} got {step} "
                    f"at pc={entry.fmt_pc()}"
                ),
                step            = step,
                rtl_entry       = entry.to_dict(),
                iss_entry       = None,
                differing_field = "step",
                rtl_value       = str(step),
                iss_value       = str(self._last + 1),
            )
            if self._side == "RTL":
                stats.rtl_step_anomalies += 1
            else:
                stats.iss_step_anomalies += 1

        self._seen.add(step)
        self._last = step
        return m


# ═══════════════════════════════════════════════════════════════════════════════
# Field-level comparators
# ═══════════════════════════════════════════════════════════════════════════════

# (type, description, field_name, rtl_val_str, iss_val_str)
_Issue = Tuple[MismatchType, str, str, Optional[str], Optional[str]]


class _FieldComparator:
    """Stateless, config-driven field comparison engine."""

    def __init__(self, cfg: CompareConfig) -> None:
        self._cfg  = cfg
        self._skip = cfg.skip_fields

    def coverage(self, rtl: CommitEntry, iss: CommitEntry):
        """What this matched pair could not compare (#164).

        Returns (one_sided, neither): `one_sided` lists (field, "rtl"|"iss")
        for each field exactly one side did not report, `neither` the fields
        neither side reported.  A field named in skip_fields is neither.  A
        reported empty value (`mem_writes: []`) is a report; only an absent or
        null one is not.
        """
        one_sided: List[Tuple[str, str]] = []
        neither: List[str] = []

        def note(name: str, rtl_missing: bool, iss_missing: bool, skips) -> None:
            if any(k in self._skip for k in skips):
                return
            if rtl_missing and iss_missing:
                neither.append(name)
            elif rtl_missing:
                one_sided.append((name, "rtl"))
            elif iss_missing:
                one_sided.append((name, "iss"))

        note("regs", "regs" in rtl.unreported, "regs" in iss.unreported, ("rd_val", "rd"))
        note("csrs", "csrs" in rtl.unreported, "csrs" in iss.unreported, ("csr_writes",))
        note("privilege", rtl.privilege is None, iss.privilege is None, ("privilege",))
        if not {"mem_addr", "mem_val", "mem_op"}.issubset(self._skip):
            note("stores", "stores" in rtl.unreported, "stores" in iss.unreported, ())
        # Only a header can make trap unreported; a headerless log reads an
        # absent trap as "no trap", so this never fires for one (#177).
        note("trap", "trap" in rtl.unreported, "trap" in iss.unreported, ("trap",))
        if rtl.mem_op is not None and rtl.mem_op == iss.mem_op:
            note("store_addr", rtl.mem_addr is None, iss.mem_addr is None, ("mem_addr",))
            note("store_data", rtl.mem_val is None, iss.mem_val is None, ("mem_val",))
            note("store_size", rtl.mem_size is None, iss.mem_size is None, ("mem_size",))
        if rtl.trap and iss.trap and "trap" not in self._skip:
            note("trap_cause", rtl.trap_cause is None, iss.trap_cause is None, ("trap_cause",))
            note("trap_tval", rtl.trap_tval is None, iss.trap_tval is None, ("trap_tval",))
            note("trap_pc", rtl.trap_pc is None, iss.trap_pc is None, ("trap_pc",))
            note("trap_tvec", rtl.trap_tvec is None, iss.trap_tvec is None, ("trap_tvec",))
        return one_sided, neither

    def compare(self, rtl: CommitEntry, iss: CommitEntry) -> List[_Issue]:
        """Compare one matched commit pair.  Returns all issues found.

        Check order:
          1. Schema violations (both sides)
          2. x0 invariant (both sides, independent)
          3. PC — abort further checks on mismatch
          4. Instruction word — abort on mismatch
          5. Trap signalling + cause fields
          6. Register write-back
          7. CSR writes
          8. Memory (addr → val → alignment)
          9. Privilege mode
        """
        issues: List[_Issue] = []

        # ── 1. Schema validation (per-side, independent) ─────────────────────
        for side_name, entry in (("RTL", rtl), ("ISS", iss)):
            if entry.schema_violation:
                for err in entry.schema_errors:
                    issues.append((
                        MismatchType.SCHEMA_INVALID,
                        f"[{side_name}] Schema violation at {entry.fmt_pc()}: {err}",
                        "schema",
                        err if side_name == "RTL" else None,
                        err if side_name == "ISS" else None,
                    ))

        # ── 2. x0 invariant (per-side, independent) ──────────────────────────
        if self._cfg.enforce_x0_invariant:
            for side_name, entry in (("RTL", rtl), ("ISS", iss)):
                if entry.x0_violation:
                    issues.append((
                        MismatchType.X0_WRITTEN,
                        f"[{side_name}] x0 written with "
                        f"{_fmt_hex(entry.x0_val)} at {entry.fmt_pc()}"
                        + (" (a reference problem)" if side_name == "ISS" else ""),
                        "rd_val",
                        _fmt_hex(entry.x0_val) if side_name == "RTL" else "0x00000000",
                        "0x00000000" if side_name == "RTL" else _fmt_hex(entry.x0_val),
                    ))

        # ── 3. PC ─────────────────────────────────────────────────────────────
        if "pc" not in self._skip and rtl.pc != iss.pc:
            issues.append((
                MismatchType.PC_MISMATCH,
                f"PC diverged: rtl={rtl.fmt_pc()} iss={iss.fmt_pc()}",
                "pc", rtl.fmt_pc(), iss.fmt_pc(),
            ))
            return issues   # all further comparisons meaningless

        # ── 4. Instruction word ───────────────────────────────────────────────
        if "instr" not in self._skip and rtl.instr != iss.instr:
            issues.append((
                MismatchType.INSTR_MISMATCH,
                f"Instruction word mismatch at {rtl.fmt_pc()}: "
                f"rtl={rtl.fmt_instr()} iss={iss.fmt_instr()}",
                "instr", rtl.fmt_instr(), iss.fmt_instr(),
            ))
            return issues   # fetch divergence → rest not comparable

        # ── 5. Trap signalling ────────────────────────────────────────────────
        # A side whose header does not list trap has no trap to compare: its
        # False is "not reported", and coverage() names the gap (#177).
        if ("trap" not in self._skip
                and "trap" not in rtl.unreported and "trap" not in iss.unreported):
            if rtl.trap != iss.trap:
                issues.append((
                    MismatchType.TRAP_MISMATCH,
                    f"Trap mismatch at {rtl.fmt_pc()}: "
                    f"rtl.trap={rtl.trap} iss.trap={iss.trap}",
                    "trap", str(rtl.trap), str(iss.trap),
                ))
            elif rtl.trap:
                for attr, label in (
                    ("trap_cause", "trap_cause"),
                    ("trap_tval",  "trap_tval"),
                    ("trap_pc",    "trap_pc"),
                    ("trap_tvec",  "trap_tvec"),
                ):
                    if attr in self._skip:
                        continue
                    rv = getattr(rtl, attr)
                    iv = getattr(iss, attr)
                    if rv is not None and iv is not None and rv != iv:
                        issues.append((
                            MismatchType.TRAP_CAUSE_MISMATCH,
                            f"{label} mismatch at {rtl.fmt_pc()}: "
                            f"rtl={_fmt_hex(rv)} iss={_fmt_hex(iv)}",
                            label, _fmt_hex(rv), _fmt_hex(iv),
                        ))

        # ── 6. Register write-back ────────────────────────────────────────────
        # When both sides report register writes, the record's writes are
        # compared as a whole: the same registers with the same values.  A
        # write on one side only is a mismatch (#159).
        if ("rd_val" not in self._skip
                and rtl.reg_writes is not None and iss.reg_writes is not None):
            for reg in sorted(set(rtl.reg_writes) | set(iss.reg_writes), key=str):
                name = f"x{reg}" if isinstance(reg, int) else reg
                rv, iv = rtl.reg_writes.get(reg), iss.reg_writes.get(reg)
                if reg in rtl.reg_writes and reg in iss.reg_writes:
                    if rv != iv:
                        issues.append((
                            MismatchType.REG_MISMATCH,
                            f"{name} write-back mismatch at {rtl.fmt_pc()}: "
                            f"rtl={_fmt_hex(rv)} iss={_fmt_hex(iv)}",
                            "rd_val", _fmt_hex(rv), _fmt_hex(iv),
                        ))
                else:
                    issues.append((
                        MismatchType.REG_MISMATCH,
                        f"{name} written on one side only at {rtl.fmt_pc()}: "
                        f"rtl={_fmt_hex(rv) if reg in rtl.reg_writes else 'no write'} "
                        f"iss={_fmt_hex(iv) if reg in iss.reg_writes else 'no write'}",
                        "rd",
                        _fmt_hex(rv) if reg in rtl.reg_writes else None,
                        _fmt_hex(iv) if reg in iss.reg_writes else None,
                    ))

        # ── 7. CSR writes ─────────────────────────────────────────────────────
        if "csr_writes" not in self._skip:
            issues.extend(self._cmp_csrs(rtl, iss))

        # ── 8. Memory (address, value, then alignment) ────────────────────────
        if not {"mem_addr", "mem_val", "mem_op"}.issubset(self._skip):
            issues.extend(self._cmp_mem(rtl, iss))

        # ── 9. Privilege mode ─────────────────────────────────────────────────
        if (
            "privilege" not in self._skip
            and rtl.privilege is not None
            and iss.privilege is not None
            and rtl.privilege != iss.privilege
        ):
            issues.append((
                MismatchType.PRIVILEGE_MISMATCH,
                f"Privilege mismatch at {rtl.fmt_pc()}: "
                f"rtl={rtl.privilege} iss={iss.privilege}",
                "privilege", rtl.privilege, iss.privilege,
            ))

        return issues

    # ── CSR helper ────────────────────────────────────────────────────────────

    def _cmp_csrs(self, rtl: CommitEntry, iss: CommitEntry) -> List[_Issue]:
        issues: List[_Issue] = []
        cfg = self._cfg

        def _norm(writes: List[CsrWrite]) -> List[CsrWrite]:
            # Drop ignored CSRs
            out = [w for w in writes if w.csr not in cfg.ignored_csrs]
            # Apply per-CSR masks
            if cfg.csr_masks:
                out = [
                    CsrWrite(w.csr, w.val & cfg.csr_masks.get(w.csr, cfg.value_mask))
                    for w in out
                ]
            # Normalise order
            if not cfg.csr_write_order_sensitive:
                out = sorted(out, key=lambda w: w.csr)
            return out

        if ("csrs" in rtl.unreported) != ("csrs" in iss.unreported):
            return issues   # one side never reported CSRs at all: see coverage()

        rl = _norm(rtl.csr_writes)
        il = _norm(iss.csr_writes)

        if len(rl) != len(il):
            issues.append((
                MismatchType.CSR_MISMATCH,
                f"CSR write count at {rtl.fmt_pc()}: rtl={len(rl)} iss={len(il)}",
                "csr_writes",
                str([w.to_dict() for w in rl]),
                str([w.to_dict() for w in il]),
            ))
            return issues

        for rw, iw in zip(rl, il):
            if rw.csr != iw.csr:
                issues.append((
                    MismatchType.CSR_MISMATCH,
                    f"CSR address mismatch at {rtl.fmt_pc()}: "
                    f"rtl=0x{rw.csr:03x} iss=0x{iw.csr:03x}",
                    "csr_writes",
                    f"0x{rw.csr:03x}", f"0x{iw.csr:03x}",
                ))
            elif rw.val != iw.val:
                issues.append((
                    MismatchType.CSR_MISMATCH,
                    f"CSR[0x{rw.csr:03x}] value mismatch at {rtl.fmt_pc()}: "
                    f"rtl={_fmt_hex(rw.val)} iss={_fmt_hex(iw.val)}",
                    f"csr[0x{rw.csr:03x}]",
                    _fmt_hex(rw.val), _fmt_hex(iw.val),
                ))
        return issues

    # ── Memory helper ─────────────────────────────────────────────────────────

    def _cmp_mem(self, rtl: CommitEntry, iss: CommitEntry) -> List[_Issue]:
        issues: List[_Issue] = []

        if rtl.mem_op is None and iss.mem_op is None:
            return issues

        if ("stores" in rtl.unreported) != ("stores" in iss.unreported):
            return issues   # one side reported no memory access at all: see coverage()

        if rtl.mem_op != iss.mem_op:
            issues.append((
                MismatchType.MEM_MISMATCH,
                f"Memory op-type mismatch at {rtl.fmt_pc()}: "
                f"rtl={rtl.mem_op!r} iss={iss.mem_op!r}",
                "mem_op", str(rtl.mem_op), str(iss.mem_op),
            ))
            return issues

        if rtl.mem_addr is not None and iss.mem_addr is not None:
            if rtl.mem_addr != iss.mem_addr:
                issues.append((
                    MismatchType.MEM_MISMATCH,
                    f"Memory address mismatch at {rtl.fmt_pc()} op={rtl.mem_op}: "
                    f"rtl={_fmt_hex(rtl.mem_addr)} iss={_fmt_hex(iss.mem_addr)}",
                    "mem_addr",
                    _fmt_hex(rtl.mem_addr), _fmt_hex(iss.mem_addr),
                ))
                return issues   # addr wrong → val comparison meaningless

        if ("mem_size" not in self._skip
                and rtl.mem_size is not None and iss.mem_size is not None
                and rtl.mem_size != iss.mem_size):
            issues.append((
                MismatchType.MEM_MISMATCH,
                f"Memory size mismatch at {rtl.fmt_pc()} op={rtl.mem_op} "
                f"addr={_fmt_hex(rtl.mem_addr)}: "
                f"rtl={rtl.mem_size}B iss={iss.mem_size}B",
                "mem_size",
                str(rtl.mem_size), str(iss.mem_size),
            ))
            return issues   # different widths → val comparison meaningless

        if rtl.mem_val is not None and iss.mem_val is not None:
            size_mask = self._cfg.value_mask
            for sz in (rtl.mem_size, iss.mem_size):
                if sz is not None:
                    size_mask = min(size_mask, (1 << (sz * 8)) - 1)
            if (rtl.mem_val & size_mask) != (iss.mem_val & size_mask):
                issues.append((
                    MismatchType.MEM_MISMATCH,
                    f"Memory value mismatch at {rtl.fmt_pc()} "
                    f"op={rtl.mem_op} addr={_fmt_hex(rtl.mem_addr)}: "
                    f"rtl={_fmt_hex(rtl.mem_val)} iss={_fmt_hex(iss.mem_val)}",
                    "mem_val",
                    _fmt_hex(rtl.mem_val), _fmt_hex(iss.mem_val),
                ))

        # ── Alignment check (ALIGNMENTERROR) — per-side, independent ─────────
        if self._cfg.check_alignment:
            for side_name, entry in (("RTL", rtl), ("ISS", iss)):
                if (
                    entry.mem_addr is not None
                    and entry.mem_size is not None
                    and entry.mem_size > 1
                    and (entry.mem_addr % entry.mem_size) != 0
                ):
                    issues.append((
                        MismatchType.ALIGN_ERROR,
                        f"[{side_name}] Unaligned {entry.mem_op} at {entry.fmt_pc()}: "
                        f"addr={_fmt_hex(entry.mem_addr)} size={entry.mem_size}B "
                        f"(misalignment={(entry.mem_addr % entry.mem_size)}B)",
                        "mem_addr",
                        _fmt_hex(entry.mem_addr) if side_name == "RTL" else None,
                        _fmt_hex(entry.mem_addr) if side_name == "ISS" else None,
                    ))

        return issues


# ═══════════════════════════════════════════════════════════════════════════════
# Threaded parallel log reader
# ═══════════════════════════════════════════════════════════════════════════════
# Two producer threads push CommitEntry objects into bounded queues.  The main
# thread consumes from both queues synchronously.  This keeps I/O and JSON
# parsing off the main thread and bounds working memory to ~2×queue_size records
# regardless of trace length.  A 1M-instruction run at ~300 B/record is ~300 MB
# as a list; with queue_size=512 the working set stays under 1 MB.

_QUEUE_SENTINEL = object()  # signals end-of-stream to consumer


def _reader_thread(
    path:             str,
    xlen:             int,
    max_parse_errors: int,
    stats:            CompareStats,
    side:             str,
    q:                "queue.Queue[Any]",
    error_box:        List[Optional[Exception]],
    header_box:       Optional[Dict[str, Any]] = None,
) -> None:
    """Producer: open log → parse → enqueue CommitEntry objects."""
    try:
        fh = _open_log_file(path)
        try:
            for entry in _iter_commits(
                fh, path=path, xlen=xlen,
                max_parse_errors=max_parse_errors,
                stats=stats, side=side, header_box=header_box,
            ):
                q.put(entry)
        finally:
            fh.close()
    except Exception as exc:
        error_box[0] = exc
    finally:
        q.put(_QUEUE_SENTINEL)


# ═══════════════════════════════════════════════════════════════════════════════
# Program end: a declared halt write (#180)
# ═══════════════════════════════════════════════════════════════════════════════

#: The only stop reason a DUT may declare for a log that ends before the ISS's
#: terminal self-loop: its testbench halted on a store to `addr` (#178).
HALT_WRITE = "halt_write"
RTL_STOPPED_BEFORE_LOOP = "rtl_stopped_before_terminal_loop"
#: Both logs ended together with no terminal self-loop on either side and no
#: declared stop that holds: the program was not seen to end, so the run is
#: incomplete (#283).  With no ISS loop, a declared halt holds only if both logs
#: end on a store to its address.  The same rule as
#: `ava_patched.program_end_not_observed`.
PROGRAM_END_NOT_OBSERVED = "program_end_not_observed"


class _DeclaredStop:
    """Checks a DUT's declared stop against the two logs as they stream past.

    The same rule as the orchestrator's `ava_patched.declared_stop_problems`,
    over streams instead of lists; tests/test_comparator_differential.py holds
    the two to the same verdict.  The declaration is an attestation by the DUT
    side and is never trusted: the last RTL entry must be a store to `addr`, and
    when the ISS reaches a terminal self-loop (its first entry whose next entry
    repeats its PC), the RTL log must end exactly before it with only the loop
    and its repeats left on the ISS side.
    """

    def __init__(self, declared: Any) -> None:
        self.declared = declared
        self.n_rtl = 0
        self.last_rtl: Optional[CommitEntry] = None
        self.n_iss = 0
        self.loop_index: Optional[int] = None    # the ISS's terminal self-loop
        self.loop_pc: Optional[int] = None
        self._pc_before_loop: Optional[int] = None
        self._only_the_loop_after = True
        self._prev: Optional[int] = None         # pc of the last two ISS entries
        self._prev2: Optional[int] = None

    def see_rtl(self, e: "CommitEntry") -> None:
        self.n_rtl += 1
        self.last_rtl = e

    def see_iss(self, e: "CommitEntry") -> None:
        idx, self.n_iss = self.n_iss, self.n_iss + 1
        if self.loop_index is None:
            if self._prev is not None and e.pc == self._prev:
                self.loop_index, self.loop_pc = idx - 1, e.pc
                self._pc_before_loop = self._prev2
        elif e.pc != self.loop_pc:
            self._only_the_loop_after = False
        self._prev2, self._prev = self._prev, e.pc

    def shown(self) -> str:
        d = self.declared
        return (f"{d.get('reason')} at {d.get('addr')}" if isinstance(d, dict) else repr(d))

    def problems(self) -> List[str]:
        """Why the declared stop is not borne out by the logs; [] if it is."""
        d = self.declared
        if not isinstance(d, dict):
            return [f"expected a mapping, got {type(d).__name__}"]
        if d.get("reason") != HALT_WRITE:
            return [f"reason {d.get('reason')!r} is not {HALT_WRITE!r}"]
        try:
            addr = int(str(d.get("addr")), 0)
        except ValueError:
            return [f"addr {d.get('addr')!r} is not an address"]
        last = self.last_rtl
        if last is None:
            return ["the RTL log is empty"]
        out: List[str] = []
        if addr not in last.store_addrs:
            out.append(f"the last RTL entry (pc {last.fmt_pc()}) is not a store to {addr:#x}")
        if self.loop_index is not None:
            if self.n_rtl != self.loop_index:
                out.append(
                    f"the RTL log has {self.n_rtl} entries and the ISS reaches its terminal "
                    f"self-loop at entry {self.loop_index}, so the loop is not all the ISS has "
                    f"after the last RTL entry")
            elif last.pc != self._pc_before_loop:
                out.append(f"the last RTL entry is at {last.fmt_pc()}, the ISS has "
                           f"{_fmt_hex(self._pc_before_loop)} there")
            elif not self._only_the_loop_after:
                out.append("the ISS has other instructions after its terminal self-loop")
        return out

    def rejection(self) -> Optional[str]:
        probs = self.problems()
        if not probs:
            return None
        return f"Declared RTL stop ({self.shown()}) rejected: " + "; ".join(probs)

    def accepted_early_end(self) -> Optional[Dict[str, Any]]:
        """The program_end summary if the RTL log legitimately ended before the
        ISS's terminal self-loop, else None.  A bare early end with no terminal
        loop on the ISS side is not one: the declaration says why the RTL
        stopped, not that the ISS has nothing more to run."""
        if self.problems() or self.loop_index is None or self.n_rtl != self.loop_index:
            return None
        return {"pc": _fmt_hex(self.loop_pc), "index": self.loop_index,
                "iss_repeats_dropped": self.n_iss - self.loop_index,
                "rtl_repeats_dropped": 0, "end": RTL_STOPPED_BEFORE_LOOP,
                "rtl_ended": {"reason": self.declared["reason"], "addr": self.declared["addr"]}}


# ═══════════════════════════════════════════════════════════════════════════════
# Core streaming comparator
# ═══════════════════════════════════════════════════════════════════════════════

def compare(
    rtl_path: str,
    iss_path: str,
    *,
    cfg:              Optional[CompareConfig] = None,
    seed:             Optional[int]           = None,
    rtl_bin:          Optional[str]           = None,
    iss_bin:          Optional[str]           = None,
    repro_extra_args: str                     = "",
) -> CompareResult:
    """
    Stream-compare two commit logs using parallel reader threads.

    Architecture
    ------------
    Two daemon threads parse and enqueue CommitEntry objects from each log.
    The main thread dequeues one entry from each side per iteration, runs the
    field comparator, and records mismatches.  Only a bounded queue (512 entries
    per side) and the sliding delta-window live in memory at any time, keeping
    RAM usage under ~1 MB even for multi-million-instruction traces.

    Parameters
    ----------
    rtl_path         : path to RTL JSONL commit log (or ``"-"`` for stdin)
    iss_path         : path to ISS/golden JSONL commit log
    cfg              : comparison config; defaults applied if None
    seed             : RNG seed embedded in the repro command string
    rtl_bin          : RTL simulator binary path (for repro string)
    iss_bin          : ISS binary path (for repro string)
    repro_extra_args : appended verbatim to repro command string

    Returns
    -------
    CompareResult — raises LogFormatError / ConfigError for unrecoverable errors.
    """
    if cfg is None:
        cfg = CompareConfig()

    stats   = CompareStats()
    t0      = time.perf_counter()
    results: List[Mismatch] = []

    # ── delta-based sliding window (replaces full-dict deque) ────────────────
    dwindow = _DeltaWindow(maxlen=max(cfg.window, 0))

    # ── build repro command ───────────────────────────────────────────────────
    parts = [sys.executable, os.path.abspath(__file__), rtl_path, iss_path]
    if seed is not None:
        parts += ["--seed", str(seed)]
    if rtl_bin:
        parts += ["--rtl-bin", shlex.quote(rtl_bin)]
    if iss_bin:
        parts += ["--iss-bin", shlex.quote(iss_bin)]
    parts += ["--xlen", str(cfg.xlen), "--window", str(cfg.window)]
    if cfg.rtl_ended is not None:
        parts += ["--rtl-ended", shlex.quote(json.dumps(cfg.rtl_ended, default=str))]
    if repro_extra_args:
        parts.append(repro_extra_args)
    repro_cmd = " ".join(parts)

    # ── SHA-256 checksums (computed before opening file handles) ─────────────
    rtl_sha = _sha256(rtl_path)
    iss_sha = _sha256(iss_path)

    max_m = cfg.max_mismatches if not cfg.stop_on_first else 1

    not_reported: set = set()
    not_compared: Dict[str, int] = {}

    # The DUT's declared stop, if it made one: checked against what streams past.
    stop = _DeclaredStop(cfg.rtl_ended) if cfg.rtl_ended is not None else None
    stop_checked = False
    program_end: Optional[Dict[str, Any]] = None
    # Each side's last entry, and whether it has two consecutive entries at one
    # PC (a terminal self-loop) (#283).
    last_seen: Dict[str, Any] = {"RTL": None, "ISS": None}
    # The PC of each side's first self-loop, and whether the log then left it:
    # only a loop that runs to the end of the log is the program's end (#283).
    loop_pc: Dict[str, Any] = {"RTL": None, "ISS": None}
    left_loop: Dict[str, bool] = {"RTL": False, "ISS": False}

    def _see_pc(side: str, e: "CommitEntry") -> None:
        if loop_pc[side] is not None:
            if e.pc != loop_pc[side]:
                left_loop[side] = True
        elif last_seen[side] is not None and e.pc == last_seen[side].pc:
            loop_pc[side] = e.pc
        last_seen[side] = e

    def _ends_in_loop(side: str) -> bool:
        return loop_pc[side] is not None and not left_loop[side]

    def _end_not_observed() -> bool:
        if _ends_in_loop("RTL") or _ends_in_loop("ISS"):
            return False
        if stop is None or stop.problems():
            return True
        last_iss = last_seen["ISS"]
        return last_iss is None or int(str(stop.declared["addr"]), 0) not in last_iss.store_addrs

    def _add(m: Mismatch) -> None:
        m.repro_cmd      = repro_cmd
        m.context_window = dwindow.snapshot()
        m.elapsed_s      = time.perf_counter() - t0
        results.append(m)
        stats.record(m)
        _log.debug("Mismatch [%s]: %s", m.mismatch_type.value, m.description)

    def _limit() -> bool:
        return max_m > 0 and len(results) >= max_m

    # ── binary hash pre-flight checks ─────────────────────────────────────────
    for expected, actual, log_label in (
        (cfg.expected_rtl_sha256, rtl_sha, "RTL"),
        (cfg.expected_iss_sha256, iss_sha, "ISS"),
    ):
        if expected is not None and actual is not None:
            if expected.lower() != actual.lower():
                _add(Mismatch(
                    mismatch_type   = MismatchType.BINARY_HASH_MISMATCH,
                    severity        = Severity.CRITICAL,
                    description     = (
                        f"{log_label} log SHA-256 mismatch: "
                        f"expected {expected[:16]}… got {actual[:16]}…"
                    ),
                    step            = 0,
                    rtl_entry       = None,
                    iss_entry       = None,
                    differing_field = f"{log_label.lower()}_sha256",
                    rtl_value       = actual   if log_label == "RTL" else None,
                    iss_value       = actual   if log_label == "ISS" else None,
                    repro_cmd       = repro_cmd,
                ))
                if _limit():
                    return CompareResult(
                        passed     = False,
                        stats      = stats,
                        mismatches = results,
                        rtl_log    = rtl_path,
                        iss_log    = iss_path,
                        rtl_sha256 = rtl_sha,
                        iss_sha256 = iss_sha,
                        seed       = seed,
                        rtl_bin    = rtl_bin,
                        iss_bin    = iss_bin,
                        config     = _serialise_cfg(cfg),
                    )

    # ── launch reader threads ─────────────────────────────────────────────────
    _QUEUE_DEPTH = 512
    rtl_q:     "queue.Queue[Any]" = queue.Queue(maxsize=_QUEUE_DEPTH)
    iss_q:     "queue.Queue[Any]" = queue.Queue(maxsize=_QUEUE_DEPTH)
    rtl_err:   List[Optional[Exception]] = [None]
    iss_err:   List[Optional[Exception]] = [None]
    # Each side's fields_reported, set by its reader before its first entry (#177).
    rtl_hdr:   Dict[str, Any] = {}
    iss_hdr:   Dict[str, Any] = {}

    rtl_thread = threading.Thread(
        target=_reader_thread,
        args=(rtl_path, cfg.xlen, cfg.max_parse_errors, stats, "RTL", rtl_q, rtl_err, rtl_hdr),
        daemon=True, name="rtl-reader",
    )
    iss_thread = threading.Thread(
        target=_reader_thread,
        args=(iss_path, cfg.xlen, cfg.max_parse_errors, stats, "ISS", iss_q, iss_err, iss_hdr),
        daemon=True, name="iss-reader",
    )
    rtl_thread.start()
    iss_thread.start()

    comparator = _FieldComparator(cfg)
    rtl_sv     = _StepValidator("RTL")
    iss_sv     = _StepValidator("ISS")

    try:
        rtl_done = iss_done = False
        both_ended = False

        while not _limit():
            # ── dequeue one entry from each side ─────────────────────────────
            r: Optional[CommitEntry] = None
            i: Optional[CommitEntry] = None

            if not rtl_done:
                item = rtl_q.get()
                if item is _QUEUE_SENTINEL:
                    rtl_done = True
                else:
                    r = item
                    _see_pc("RTL", r)
                    if stop is not None:
                        stop.see_rtl(r)

            if not iss_done:
                item = iss_q.get()
                if item is _QUEUE_SENTINEL:
                    iss_done = True
                else:
                    i = item
                    _see_pc("ISS", i)
                    if stop is not None:
                        stop.see_iss(i)

            if rtl_done and iss_done:
                # Final thread-error check before exit
                for err_box, side_label in ((rtl_err, "RTL"), (iss_err, "ISS")):
                    if err_box[0] is not None:
                        raise LogFormatError(
                            f"{side_label} reader thread failed: {err_box[0]}"
                        ) from err_box[0]
                both_ended = True
                break

            stats.total_steps += 1

            # ── thread error check ────────────────────────────────────────────
            for err_box, side_label in ((rtl_err, "RTL"), (iss_err, "ISS")):
                if err_box[0] is not None:
                    raise LogFormatError(
                        f"{side_label} reader thread failed: {err_box[0]}"
                    ) from err_box[0]

            # ── one side ended early ──────────────────────────────────────────
            if rtl_done and rtl_hdr.get("interrupted"):
                break       # the RTL log stops at its interrupt, not early
            if rtl_done or iss_done:
                which   = "RTL" if rtl_done else "ISS"
                present = i if rtl_done else r
                snum    = present.step if present else stats.total_steps
                rejected: Optional[str] = None
                if stop is not None:
                    # One log has more: read all of it, then see whether the
                    # DUT's declaration is borne out by the two (#180).
                    stop_checked = True
                    longer_q, see, err_box, longer = (
                        (iss_q, stop.see_iss, iss_err, "ISS") if rtl_done
                        else (rtl_q, stop.see_rtl, rtl_err, "RTL"))
                    while True:
                        item = longer_q.get()
                        if item is _QUEUE_SENTINEL:
                            break
                        see(item)
                    if rtl_done:
                        iss_done = True
                    else:
                        rtl_done = True
                    if err_box[0] is not None:
                        raise LogFormatError(
                            f"{longer} reader thread failed: {err_box[0]}") from err_box[0]
                    if rtl_done:
                        program_end = stop.accepted_early_end()
                        if program_end is not None:
                            break
                    rejected = stop.rejection()
                _add(Mismatch(
                    mismatch_type   = MismatchType.LENGTH_MISMATCH,
                    severity        = Severity.CRITICAL,
                    description     = (
                        f"{which} log ended at step {snum}; "
                        "the other log has more commits."
                        + (f" {rejected}" if rejected else "")
                    ),
                    step            = snum,
                    rtl_entry       = r.to_dict() if r else None,
                    iss_entry       = i.to_dict() if i else None,
                    differing_field = "eof",
                    rtl_value       = "EOF" if rtl_done else f"step={snum}",
                    iss_value       = f"step={snum}" if rtl_done else "EOF",
                ))
                break

            # ── step continuity ───────────────────────────────────────────────
            for sv, entry in ((rtl_sv, r), (iss_sv, i)):
                sm = sv.check(entry, stats)  # type: ignore[arg-type]
                if sm is not None:
                    if cfg.strict_steps:
                        raise StepError(sm.description)
                    _add(sm)
                    if _limit():
                        break
            if _limit():
                break

            # ── progress ──────────────────────────────────────────────────────
            if (
                cfg.progress_every > 0
                and stats.total_steps % cfg.progress_every == 0
            ):
                _log.info(
                    "Progress: %d steps, %d mismatches",
                    stats.total_steps, stats.total_mismatches,
                )

            # ── push to delta window BEFORE field comparison ──────────────────
            dwindow.push(r)   # type: ignore[arg-type]

            # ── fields one side did not report (#164) ─────────────────────────
            if r.pc == i.pc and r.instr == i.instr:  # type: ignore[union-attr]
                one_sided, neither = comparator.coverage(r, i)  # type: ignore[arg-type]
                for fname_, side_ in one_sided:
                    not_reported.add(f"field_not_reported:{fname_}:{side_}")
                for fname_ in neither:
                    not_compared[fname_] = not_compared.get(fname_, 0) + 1

            # ── csrs keys that name no CSR: never compared, never CSR 0 (#173)
            if "csr_writes" not in cfg.skip_fields:
                for side_, e_ in (("rtl", r), ("iss", i)):
                    for name_ in e_.unknown_csrs:  # type: ignore[union-attr]
                        not_reported.add(f"csr_name_unknown:{name_}:{side_}")

            # ── field comparison ──────────────────────────────────────────────
            for (mtype, desc, fname, rval, ival) in comparator.compare(r, i):  # type: ignore[arg-type]
                _add(Mismatch(
                    mismatch_type   = mtype,
                    severity        = _severity_for(mtype),
                    description     = desc,
                    step            = r.step,   # type: ignore[union-attr]
                    rtl_entry       = r.to_dict(),  # type: ignore[union-attr]
                    iss_entry       = i.to_dict(),  # type: ignore[union-attr]
                    differing_field = fname,
                    rtl_value       = rval,
                    iss_value       = ival,
                ))
                if _limit():
                    break

        # A declared log is read to its end even when the comparison stopped
        # early (first mismatch, a short peer): a record that breaks its header
        # makes the whole log unreadable, so it must not leave behind a verdict
        # on the part that was read (#177).  A headerless log is not read
        # further, as before.
        for q_obj, ended, err_box, hdr, label in (
                (rtl_q, rtl_done, rtl_err, rtl_hdr, "RTL"),
                (iss_q, iss_done, iss_err, iss_hdr, "ISS")):
            if not isinstance(hdr.get("fields"), list):
                continue
            if not ended:
                while q_obj.get() is not _QUEUE_SENTINEL:
                    pass
            if err_box[0] is not None:
                raise LogFormatError(
                    f"{label} reader thread failed: {err_box[0]}") from err_box[0]

        # Both logs ended together: a declaration is still checked against them,
        # or one that did not hold (the last RTL entry is not the halt store)
        # would pass because no length check could see it (#180).
        if (stop is not None and both_ended and not stop_checked and not _limit()
                and not rtl_hdr.get("interrupted")):
            stop_checked = True
            rejected = stop.rejection()
            if rejected is not None:
                _add(Mismatch(
                    mismatch_type   = MismatchType.LENGTH_MISMATCH,
                    severity        = Severity.CRITICAL,
                    description     = rejected,
                    step            = stats.total_steps,
                    rtl_entry       = stop.last_rtl.to_dict() if stop.last_rtl else None,
                    iss_entry       = None,
                    differing_field = "rtl_ended",
                    rtl_value       = stop.shown(),
                    iss_value       = None,
                ))

    finally:
        # Drain queues so producer threads can unblock and exit cleanly
        for q_obj in (rtl_q, iss_q):
            while True:
                try:
                    q_obj.get_nowait()
                except queue.Empty:
                    break
        rtl_thread.join(timeout=5)
        iss_thread.join(timeout=5)

    if rtl_hdr.get("interrupted"):
        not_reported.add(INTERRUPT_NOT_MODELLED)
    elif both_ended and not _limit() and _end_not_observed():
        not_reported.add(PROGRAM_END_NOT_OBSERVED)

    stats.elapsed_s = time.perf_counter() - t0
    _log.info(
        "Done: %d steps, %d mismatches, %.3fs",
        stats.total_steps, stats.total_mismatches, stats.elapsed_s,
    )

    fields_reported = {"rtl": rtl_hdr.get("fields", LEGACY_FIELDS_REPORTED),
                       "iss": iss_hdr.get("fields", LEGACY_FIELDS_REPORTED)}
    # Neither side lists it: known only when both sides have a list.  A legacy
    # side declares nothing; its fields are inferred per record and show up,
    # as before, in not_compared.
    fields_not_compared: List[str] = []
    if all(isinstance(v, list) for v in fields_reported.values()):
        fields_not_compared = [f for f in COMPARED_FIELDS
                               if f not in fields_reported["rtl"] and f not in fields_reported["iss"]]

    return CompareResult(
        passed     = len(results) == 0 and not not_reported,
        stats      = stats,
        mismatches = results,
        rtl_log    = rtl_path,
        iss_log    = iss_path,
        rtl_sha256 = rtl_sha,
        iss_sha256 = iss_sha,
        seed       = seed,
        rtl_bin    = rtl_bin,
        iss_bin    = iss_bin,
        config     = _serialise_cfg(cfg),
        incomplete_reasons = sorted(not_reported),
        not_compared       = dict(not_compared),
        program_end        = program_end,
        fields_reported    = fields_reported,
        fields_not_compared = fields_not_compared,
    )


def exit_code_for(result: "CompareResult") -> int:
    """0 passed, 1 a mismatch (it outranks a gap), 3 could not compare."""
    if result.passed:
        return EXIT_PASS
    return EXIT_MISMATCH if result.mismatches else EXIT_INCOMPLETE


def _serialise_cfg(cfg: CompareConfig) -> Dict:
    """Return a JSON-serialisable dict from a CompareConfig.

    A non-config argument raises TypeError: it used to come back as None, which
    reads the same as "no config" (#10)."""
    d = asdict(cfg)
    for k in ("extensions", "skip_fields", "ignored_csrs"):
        if k in d:
            d[k] = list(d[k])
    return d


# ═══════════════════════════════════════════════════════════════════════════════
# Batch runner
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class BatchEntry:
    rtl_log: str
    iss_log: str
    seed:    Optional[int]  = None
    rtl_bin: Optional[str]  = None
    iss_bin: Optional[str]  = None
    label:   str            = ""
    config:  Optional[Dict] = None


def compare_logs_batch(
    entries:  List[BatchEntry],
    base_cfg: Optional[CompareConfig] = None,
) -> List[CompareResult]:
    """Compare multiple log pairs sequentially."""
    out = []
    for idx, entry in enumerate(entries, 1):
        _log.info("Batch [%d/%d] label=%r", idx, len(entries), entry.label)
        cfg = base_cfg
        if entry.config:
            merged = asdict(base_cfg) if base_cfg else {}
            merged.update(entry.config)
            cfg = CompareConfig.from_dict(merged)
        out.append(compare(
            entry.rtl_log, entry.iss_log,
            cfg=cfg, seed=entry.seed,
            rtl_bin=entry.rtl_bin, iss_bin=entry.iss_bin,
        ))
    return out


def _load_manifest(path: str) -> List[BatchEntry]:
    p = Path(path)
    if not p.exists():
        raise LogFormatError(f"Manifest not found: {path!r}")
    text = p.read_text(encoding="utf-8")
    if path.endswith(".json"):
        data = json.loads(text)
    else:
        try:
            import yaml  # type: ignore[import]
            data = yaml.safe_load(text)
        except ImportError:
            data = json.loads(text)   # YAML superset of JSON for basic cases
    raw_list = data.get("entries", data)
    if not isinstance(raw_list, list):
        raise LogFormatError("Manifest must contain a list of entries")
    return [
        BatchEntry(
            rtl_log = row["rtl_log"],
            iss_log = row["iss_log"],
            seed    = row.get("seed"),
            rtl_bin = row.get("rtl_bin"),
            iss_bin = row.get("iss_bin"),
            label   = row.get("label", ""),
            config  = row.get("config"),
        )
        for row in raw_list
    ]


# ═══════════════════════════════════════════════════════════════════════════════
# AVA Manifest mode — atomic I/O helpers
# ═══════════════════════════════════════════════════════════════════════════════

def atomic_write(path: Path, content: str) -> None:
    """Write *content* to *path* crash-safely via a unique sibling temp file.

    Uses ``tempfile.mkstemp`` in the same directory so the rename is guaranteed
    to be on the same filesystem.  ``os.replace`` is atomic and overwrites an
    existing target on POSIX and Windows alike, so the destination is never
    removed first.
    """
    import tempfile as _tf
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_str = _tf.mkstemp(dir=path.parent, prefix=".atomic_", suffix=".tmp")
    tmp = Path(tmp_str)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_update_manifest(manifest_path: Path, updates: Dict[str, Any]) -> None:
    """Apply dot-notation *updates* to the manifest, serialised against other writers.

    The work is done by ``ava_shared.manifest_io``; this wrapper keeps
    ``ConfigError`` as AGENT_D's failure type, which its callers catch::

        atomic_update_manifest(p, {"phases.compare.status": "passed"})
        # sets manifest["phases"]["compare"]["status"] = "passed"
    """
    manifest_path = Path(manifest_path)
    if not manifest_path.parent.is_dir():
        raise ConfigError(f"Cannot read manifest {manifest_path}: no such directory")
    try:
        _shared_atomic_update_manifest(manifest_path, updates)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Cannot read manifest {manifest_path}: {exc}") from exc
    except ManifestPathConflict as exc:
        raise ConfigError(f"Cannot update manifest {manifest_path}: {exc}") from exc


def main_manifest(manifest_path: Path, base_cfg: Optional[CompareConfig] = None) -> int:
    """AVA contract: ``--manifest manifest.json`` mode.

    Reads the AVA run manifest, resolves the standard log paths
    (``rundir/outputs/rtlcommit.jsonl`` and ``rundir/outputs/isscommitlog.jsonl``),
    runs the comparison, writes ``bugreport.json``, and updates the manifest
    with the comparison outcome.

    Exit codes follow the AVA standard:
      0 — PASS
      1 — logical mismatch
      2 — infrastructure error (I/O, thread failure)
      3 — configuration error (missing fields, bad paths)
    """
    manifest_path = Path(manifest_path)
    if not manifest_path.exists():
        _log.error("Manifest not found: %s", manifest_path)
        return EXIT_CONFIG

    try:
        manifest: Dict[str, Any] = json.loads(
            manifest_path.read_text(encoding="utf-8")
        )
    except (json.JSONDecodeError, OSError) as exc:
        _log.error("Cannot read manifest: %s", exc)
        return EXIT_CONFIG

    # ── resolve required fields ───────────────────────────────────────────────
    rundir_raw = manifest.get("rundir")
    if not rundir_raw:
        _log.error("Manifest missing required field 'rundir'")
        try:
            atomic_update_manifest(manifest_path, {
                "phases.compare.status": "infra_error",
                "phases.compare.error":  "Manifest missing 'rundir'",
            })
        except ConfigError:
            pass
        return EXIT_CONFIG

    rundir  = Path(rundir_raw)
    rtl_log = rundir / "outputs" / "rtlcommit.jsonl"
    iss_log = rundir / "outputs" / "isscommitlog.jsonl"

    # Also accept gzip variants automatically
    for candidate in (rtl_log, rtl_log.with_suffix(".jsonl.gz")):
        if candidate.exists():
            rtl_log = candidate
            break
    for candidate in (iss_log, iss_log.with_suffix(".jsonl.gz")):
        if candidate.exists():
            iss_log = candidate
            break

    if not rtl_log.exists() or not iss_log.exists():
        missing = [str(p) for p in (rtl_log, iss_log) if not p.exists()]
        _log.error("Missing commit logs: %s", missing)
        try:
            atomic_update_manifest(manifest_path, {
                "phases.compare.status": "infra_error",
                "phases.compare.error":  f"Missing commit logs: {missing}",
                "status":                "infra_error",
            })
        except ConfigError:
            pass
        return EXIT_CONFIG

    # ── build config from manifest fields ─────────────────────────────────────
    cfg = base_cfg or CompareConfig()
    manifest_cfg = manifest.get("compare_config", {})
    if manifest_cfg:
        try:
            cfg = CompareConfig.from_dict({**asdict(cfg), **manifest_cfg})
        except (ValueError, TypeError) as exc:
            _log.error("Invalid compare_config in manifest: %s", exc)
            try:
                atomic_update_manifest(manifest_path, {
                    "phases.compare.status": "infra_error",
                    "phases.compare.error":  f"Invalid compare_config: {exc}",
                })
            except ConfigError:
                pass
            return EXIT_CONFIG

    seed    = manifest.get("seed")
    rtl_bin = manifest.get("rtl_bin")
    iss_bin = manifest.get("iss_bin")

    # ── pin expected SHA-256 hashes if manifest provides them ─────────────────
    expected_hashes = manifest.get("expected_sha256", {})
    if expected_hashes.get("rtl_log"):
        cfg.expected_rtl_sha256 = expected_hashes["rtl_log"]
    if expected_hashes.get("iss_log"):
        cfg.expected_iss_sha256 = expected_hashes["iss_log"]

    # ── run comparison ────────────────────────────────────────────────────────
    try:
        result = compare(
            str(rtl_log), str(iss_log),
            cfg=cfg, seed=seed,
            rtl_bin=rtl_bin, iss_bin=iss_bin,
        )
    except (LogFormatError, ParseError) as exc:
        _log.error("Infrastructure error: %s", exc)
        try:
            atomic_update_manifest(manifest_path, {
                "phases.compare.status": "infra_error",
                "phases.compare.error":  str(exc),
                "status":                "infra_error",
            })
        except ConfigError:
            pass
        return EXIT_INFRA
    except Exception as exc:
        _log.exception("Unexpected comparator error: %s", exc)
        try:
            atomic_update_manifest(manifest_path, {
                "phases.compare.status": "infra_error",
                "phases.compare.error":  f"{type(exc).__name__}: {exc}",
                "status":                "infra_error",
            })
        except ConfigError:
            pass
        return EXIT_INFRA

    # ── write bugreport.json ──────────────────────────────────────────────────
    bugreport_path: Optional[Path] = None
    if not result.passed:
        bugreport_path = rundir / "bugreport.json"
        try:
            atomic_write(
                bugreport_path,
                json.dumps(result.to_bug_report(), indent=2, default=str),
            )
        except OSError as exc:
            _log.error("Cannot write bugreport.json: %s", exc)
            return EXIT_INFRA

    # ── update manifest atomically ────────────────────────────────────────────
    first_type = (
        result.mismatches[0].mismatch_type.value if result.mismatches else None
    )
    # An incomplete run could not verify; AGENT_A/interfaces.md §10.3 records
    # that as infra_error ("a partial log is not evidence of a RTL bug") and the
    # schema has no incomplete state (#164), so the reason goes in error.
    # The status literals stay at the write site: tests/test_producer_status_vocabulary.py
    # scans these dicts for them.
    try:
        atomic_update_manifest(manifest_path, {
            "phases.compare.status":         ("passed" if result.passed else
                                              "failed" if result.mismatches else "infra_error"),
            "phases.compare.total_steps":    result.stats.total_steps,
            "phases.compare.total_mismatches": result.stats.total_mismatches,
            "phases.compare.elapsed_s":      round(result.stats.elapsed_s, 4),
            "phases.compare.first_mismatch": first_type,
            "outputs.bugreport":             str(bugreport_path) if bugreport_path else None,
            "status":                        ("passed" if result.passed else
                                              "failed" if result.mismatches else "infra_error"),
            **({"phases.compare.error": ", ".join(result.incomplete_reasons)}
               if result.status == "incomplete" else {}),
        })
    except ConfigError as exc:
        _log.error("Cannot update manifest: %s", exc)
        return EXIT_INFRA

    return exit_code_for(result)


# ═══════════════════════════════════════════════════════════════════════════════
# Terminal output
# ═══════════════════════════════════════════════════════════════════════════════

_R = "\033[0m"
_RED   = "\033[31m"
_GREEN = "\033[32m"
_YEL   = "\033[33m"
_CYAN  = "\033[36m"
_BOLD  = "\033[1m"
_DIM   = "\033[2m"


def _c(text: str, code: str, enabled: bool) -> str:
    return f"{code}{text}{_R}" if enabled else text


def print_summary(
    result:    CompareResult,
    use_color: bool = True,
    file:      Any  = None,
    verbose:   bool = False,
) -> None:
    out = file or sys.stdout
    sep = "─" * 76

    def _p(s: str = "") -> None:
        print(s, file=out)

    st = result.stats

    if result.passed:
        _p(_c(
            f"\n✓  PASS  — {st.total_steps:,} steps compared in "
            f"{st.elapsed_s:.3f}s — no mismatches\n",
            _GREEN + _BOLD, use_color,
        ))
        pe = result.program_end
        if pe:
            d = pe["rtl_ended"]
            _p(f"  RTL log ended before the terminal self-loop at {pe['pc']}, on its "
               f"declared {d['reason']} at {d['addr']}; {pe['iss_repeats_dropped']} "
               f"ISS entries from the loop on were not compared")
        if result.fields_not_compared:
            _p("  Not compared, neither log reports it: "
               + ", ".join(result.fields_not_compared))
        if st.rtl_parse_warnings or st.iss_parse_warnings:
            _p(_c(
                f"  ⚠ Parse warnings: RTL={st.rtl_parse_warnings} "
                f"ISS={st.iss_parse_warnings}",
                _YEL, use_color,
            ))
        return

    if not result.mismatches:
        _p(_c(
            f"\n⚠  INCOMPLETE  — {st.total_steps:,} steps compared; could not compare: "
            + ", ".join(result.incomplete_reasons) + "\n",
            _YEL + _BOLD, use_color,
        ))
        return

    _p()
    _p(_c(sep, _RED, use_color))
    _p(_c(
        f"✗  MISMATCH  — first divergence at step "
        f"{st.first_divergence_step:,} "
        f"(of {st.total_steps:,} compared)  [{st.elapsed_s:.3f}s]",
        _RED + _BOLD, use_color,
    ))
    _p(_c(sep, _RED, use_color))

    for idx, m in enumerate(result.mismatches):
        _p()
        _p(_c(
            f"  [{idx+1}/{len(result.mismatches)}] "
            f"{m.mismatch_type.value} [{m.severity.value}] — "
            f"{m.mismatch_type.human}",
            _YEL + _BOLD, use_color,
        ))
        _p(f"      step     : {m.step:,}")
        _p(f"      field    : {m.differing_field or '—'}")
        _p(_c(f"      RTL      : {m.rtl_value}", _RED,   use_color))
        _p(_c(f"      ISS/gold : {m.iss_value}", _GREEN, use_color))
        _p(f"      detail   : {m.description}")

        if verbose:
            for side_name, entry_dict in (("RTL", m.rtl_entry), ("ISS", m.iss_entry)):
                if entry_dict:
                    _p(f"\n      {side_name} commit:")
                    for k, v in entry_dict.items():
                        if v is not None:
                            _p(f"        {k:<14}: {v}")

        if m.context_window:
            n = min(len(m.context_window), 8)
            _p()
            _p(_c(
                f"      Context window — "
                f"last {len(m.context_window)} RTL commits (showing {n})",
                _DIM, use_color,
            ))
            for c in m.context_window[-n:]:
                _p(
                    f"        step={c.get('step','?'):>7}  "
                    f"pc={c.get('pc','?')}  "
                    f"instr={c.get('instr','?')}  "
                    f"{c.get('disasm','')}"
                )

        _p()
        if m.repro_cmd:
            _p(_c(f"  ▶ Repro: {m.repro_cmd}", _CYAN, use_color))

    _p()
    _p(_c("  Mismatch summary:", _BOLD, use_color))
    for mtype, cnt in sorted(st.mismatch_by_type.items(), key=lambda x: -x[1]):
        _p(f"    {mtype:<28} {cnt}")

    if st.rtl_parse_warnings or st.iss_parse_warnings:
        _p(_c(
            f"\n  ⚠ Parse warnings: RTL={st.rtl_parse_warnings} "
            f"ISS={st.iss_parse_warnings}",
            _YEL, use_color,
        ))
    if st.rtl_x0_violations or st.iss_x0_violations:
        _p(_c(
            f"  ⚠ x0 violations: RTL={st.rtl_x0_violations} "
            f"ISS={st.iss_x0_violations}",
            _YEL, use_color,
        ))
    _p(_c(sep, _RED, use_color))
    _p()


# ═══════════════════════════════════════════════════════════════════════════════
# Sample log generator
# ═══════════════════════════════════════════════════════════════════════════════

def _mk(
    step: int, pc: int, instr: int = 0x00000013, *,
    trap:       bool            = False,
    rd:         Optional[int]   = None,
    rd_val:     Optional[int]   = None,
    csr_writes: Optional[list]  = None,
    mem_op:     Optional[str]   = None,
    mem_addr:   Optional[int]   = None,
    mem_val:    Optional[int]   = None,
    mem_size:   Optional[int]   = None,
    trap_cause: Optional[int]   = None,
    trap_pc:    Optional[int]   = None,
    privilege:  Optional[str]   = None,
    disasm:     Optional[str]   = None,
) -> Dict[str, Any]:
    e: Dict[str, Any] = {
        "step": step,
        "pc":   f"0x{pc:08x}",
        "instr": f"0x{instr:08x}",
        "trap": trap,
        "csr_writes": csr_writes or [],
    }
    if rd is not None:      e["rd"]      = rd
    if rd_val is not None:  e["rd_val"]  = f"0x{rd_val:08x}"
    if mem_op:
        e["mem_op"]   = mem_op
        e["mem_addr"] = f"0x{mem_addr:08x}" if mem_addr is not None else None
        e["mem_val"]  = f"0x{mem_val:08x}"  if mem_val  is not None else None
    if mem_size is not None: e["mem_size"] = mem_size
    if trap_cause is not None: e["trap_cause"] = f"0x{trap_cause:08x}"
    if trap_pc    is not None: e["trap_pc"]    = f"0x{trap_pc:08x}"
    if privilege:  e["privilege"] = privilege
    if disasm:     e["disasm"]    = disasm
    return e


def generate_sample_logs(output_dir: str = ".") -> None:
    """Write four sample log pairs to *output_dir*."""
    od = Path(output_dir)
    od.mkdir(parents=True, exist_ok=True)

    base: List[Dict] = [
        _mk(1, 0x1000, 0x00100093, rd=1,  rd_val=1,  disasm="addi x1,x0,1"),
        _mk(2, 0x1004, 0x00200113, rd=2,  rd_val=2,  disasm="addi x2,x0,2"),
        _mk(3, 0x1008, 0x002081B3, rd=3,  rd_val=3,  disasm="add x3,x1,x2"),
        _mk(4, 0x100C, 0x02208533, rd=10, rd_val=2,  disasm="mul x10,x1,x2"),
        _mk(5, 0x1010, disasm="nop"),
        _mk(6, 0x1014, csr_writes=[{"csr":"0x300","val":"0x00000008"}],
            disasm="csrw mstatus,t0"),
        _mk(7, 0x1018, mem_op="store", mem_addr=0x80000000, mem_val=0xDEAD,
            disasm="sw x3,0(x5)"),
        _mk(8, 0x101C, privilege="M", disasm="nop"),
        # The program's end: `j .`, retired twice, as Spike does (#283).
        _mk(9, 0x1020, 0x0000006F, disasm="j ."),
        _mk(10, 0x1020, 0x0000006F, disasm="j ."),
    ]

    def _w(name: str, entries: List[Dict]) -> None:
        p = od / name
        with open(p, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")
        print(f"  Wrote {p}")

    _w("rtl_pass.commitlog.jsonl", base)
    _w("iss_pass.commitlog.jsonl", base)

    fail_reg    = [dict(e) for e in base]
    fail_reg[3] = dict(fail_reg[3]); fail_reg[3]["rd_val"] = "0x00000000"
    _w("rtl_fail_reg.commitlog.jsonl", fail_reg)
    _w("iss_fail_reg.commitlog.jsonl", base)

    fail_trap = [dict(e) for e in base]
    fail_trap[4] = _mk(5, 0x1010, trap=True, trap_cause=0x2, trap_pc=0x1014,
                        disasm="(illegal instruction)")
    _w("rtl_fail_trap.commitlog.jsonl", base)
    _w("iss_fail_trap.commitlog.jsonl", fail_trap)

    fail_mem    = [dict(e) for e in base]
    fail_mem[6] = _mk(7, 0x1018, mem_op="store",
                       mem_addr=0x80000004, mem_val=0xDEAD,
                       disasm="sw x3,0(x5)")
    _w("rtl_fail_mem.commitlog.jsonl", fail_mem)
    _w("iss_fail_mem.commitlog.jsonl", base)

    print()
    print("Try:")
    print(f"  python compare_commitlogs.py "
          f"{od/'rtl_pass.commitlog.jsonl'} "
          f"{od/'iss_pass.commitlog.jsonl'}")
    print(f"  python compare_commitlogs.py "
          f"{od/'rtl_fail_reg.commitlog.jsonl'} "
          f"{od/'iss_fail_reg.commitlog.jsonl'} -o bug_report.json")


# ═══════════════════════════════════════════════════════════════════════════════
# Built-in self-test suite
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class _TC:
    name:            str
    rtl:             List[Dict]
    iss:             List[Dict]
    expect_pass:     bool
    expect_type:     Optional[MismatchType] = None
    expect_field:    Optional[str]          = None
    cfg:             Optional[CompareConfig] = None
    # Incomplete (exit 3, no mismatch) rather than passed or failed (#283).
    expect_incomplete: bool                 = False


def _ended(tc: _TC) -> _TC:
    """A clean case as a complete run: both logs end in the same `j .`, retired
    twice, or the run is not seen to end and is incomplete (#283)."""
    if not tc.expect_pass or not tc.rtl or len(tc.rtl) != len(tc.iss):
        return tc
    step, pc = tc.iss[-1]["step"] + 1, int(tc.iss[-1]["pc"], 16) + 4
    loop = [_mk(step, pc, 0x0000006F, disasm="j ."), _mk(step + 1, pc, 0x0000006F, disasm="j .")]
    tc.rtl = tc.rtl + [dict(e) for e in loop]
    tc.iss = tc.iss + [dict(e) for e in loop]
    return tc


def _build_tests() -> List[_TC]:
    return [_ended(tc) for tc in _cases()]


def _cases() -> List[_TC]:
    nop = lambda s, p: _mk(s, p)
    return [
        _TC("identical_pass",
            rtl=[nop(1,0x1000), nop(2,0x1004), nop(3,0x1008)],
            iss=[nop(1,0x1000), nop(2,0x1004), nop(3,0x1008)],
            expect_pass=True),

        _TC("pc_mismatch",
            rtl=[nop(1,0x1000), _mk(2,0x1008)],
            iss=[nop(1,0x1000), _mk(2,0x1004)],
            expect_pass=False,
            expect_type=MismatchType.PC_MISMATCH,
            expect_field="pc"),

        _TC("reg_mismatch",
            rtl=[nop(1,0x1000), _mk(2,0x1004,0x02208533,rd=10,rd_val=0,disasm="mul")],
            iss=[nop(1,0x1000), _mk(2,0x1004,0x02208533,rd=10,rd_val=2,disasm="mul")],
            expect_pass=False,
            expect_type=MismatchType.REG_MISMATCH,
            expect_field="rd_val"),

        _TC("x0_written",
            rtl=[_mk(1,0x1000,rd=0,rd_val=0xDEAD)],
            iss=[_mk(1,0x1000,rd=0,rd_val=0x0000)],
            expect_pass=False,
            expect_type=MismatchType.X0_WRITTEN),

        _TC("x0_both_zero_pass",
            rtl=[_mk(1,0x1000,rd=0,rd_val=0)],
            iss=[_mk(1,0x1000,rd=0,rd_val=0)],
            expect_pass=True),

        _TC("csr_mismatch",
            rtl=[_mk(1,0x1000,csr_writes=[{"csr":"0x300","val":"0x00000001"}])],
            iss=[_mk(1,0x1000,csr_writes=[{"csr":"0x300","val":"0x00000008"}])],
            expect_pass=False,
            expect_type=MismatchType.CSR_MISMATCH),

        _TC("csr_order_insensitive_pass",
            rtl=[_mk(1,0x1000,csr_writes=[
                {"csr":"0x341","val":"0x00001000"},
                {"csr":"0x300","val":"0x00000008"},
            ])],
            iss=[_mk(1,0x1000,csr_writes=[
                {"csr":"0x300","val":"0x00000008"},
                {"csr":"0x341","val":"0x00001000"},
            ])],
            expect_pass=True,
            cfg=CompareConfig(csr_write_order_sensitive=False)),

        _TC("mem_addr_mismatch",
            rtl=[_mk(1,0x1000,mem_op="load",mem_addr=0x2000,mem_val=0xCAFE)],
            iss=[_mk(1,0x1000,mem_op="load",mem_addr=0x2004,mem_val=0xCAFE)],
            expect_pass=False,
            expect_type=MismatchType.MEM_MISMATCH,
            expect_field="mem_addr"),

        _TC("mem_val_mismatch",
            rtl=[_mk(1,0x1000,mem_op="store",mem_addr=0x2000,mem_val=0x1)],
            iss=[_mk(1,0x1000,mem_op="store",mem_addr=0x2000,mem_val=0x2)],
            expect_pass=False,
            expect_type=MismatchType.MEM_MISMATCH,
            expect_field="mem_val"),

        _TC("align_error_halfword",
            # 2-byte load at odd address → ALIGNMENTERROR
            rtl=[_mk(1,0x1000,mem_op="load",mem_addr=0x2001,mem_val=0xAB,
                     mem_size=2)],
            iss=[_mk(1,0x1000,mem_op="load",mem_addr=0x2001,mem_val=0xAB,
                     mem_size=2)],
            expect_pass=False,
            expect_type=MismatchType.ALIGN_ERROR,
            cfg=CompareConfig(check_alignment=True)),

        _TC("align_error_word",
            # 4-byte load at 2-byte-aligned address → ALIGNMENTERROR
            rtl=[_mk(1,0x1000,mem_op="load",mem_addr=0x2002,mem_val=0xDEAD,
                     mem_size=4)],
            iss=[_mk(1,0x1000,mem_op="load",mem_addr=0x2002,mem_val=0xDEAD,
                     mem_size=4)],
            expect_pass=False,
            expect_type=MismatchType.ALIGN_ERROR),

        _TC("align_ok_byte_pass",
            # Byte accesses are always aligned
            rtl=[_mk(1,0x1000,mem_op="load",mem_addr=0x2001,mem_val=0xAB,
                     mem_size=1)],
            iss=[_mk(1,0x1000,mem_op="load",mem_addr=0x2001,mem_val=0xAB,
                     mem_size=1)],
            expect_pass=True),

        _TC("align_check_disabled_pass",
            # Misaligned but check_alignment=False
            rtl=[_mk(1,0x1000,mem_op="load",mem_addr=0x2001,mem_val=0xAB,
                     mem_size=4)],
            iss=[_mk(1,0x1000,mem_op="load",mem_addr=0x2001,mem_val=0xAB,
                     mem_size=4)],
            expect_pass=True,
            cfg=CompareConfig(check_alignment=False)),

        _TC("length_mismatch",
            rtl=[nop(1,0x1000), nop(2,0x1004)],
            iss=[nop(1,0x1000), nop(2,0x1004), nop(3,0x1008)],
            expect_pass=False,
            expect_type=MismatchType.LENGTH_MISMATCH),

        _TC("trap_mismatch",
            rtl=[_mk(1,0x1000,trap=True,trap_cause=0xB,trap_pc=0x1004)],
            iss=[_mk(1,0x1000,trap=False)],
            expect_pass=False,
            expect_type=MismatchType.TRAP_MISMATCH),

        _TC("trap_cause_mismatch",
            rtl=[_mk(1,0x1000,trap=True,trap_cause=0xB,trap_pc=0x1004)],
            iss=[_mk(1,0x1000,trap=True,trap_cause=0x2,trap_pc=0x1004)],
            expect_pass=False,
            expect_type=MismatchType.TRAP_CAUSE_MISMATCH),

        _TC("privilege_mismatch",
            rtl=[_mk(1,0x1000,privilege="M")],
            iss=[_mk(1,0x1000,privilege="U")],
            expect_pass=False,
            expect_type=MismatchType.PRIVILEGE_MISMATCH),

        _TC("xlen32_mask_pass",
            rtl=[_mk(1,0x1000,rd=1,rd_val=0xFFFFFFFF)],
            iss=[_mk(1,0x1000,rd=1,rd_val=0x00000000FFFFFFFF)],
            expect_pass=True,
            cfg=CompareConfig(xlen=32)),

        _TC("instr_mismatch",
            rtl=[_mk(1,0x1000,instr=0xDEADBEEF)],
            iss=[_mk(1,0x1000,instr=0x00000013)],
            expect_pass=False,
            expect_type=MismatchType.INSTR_MISMATCH,
            expect_field="instr"),

        _TC("ignored_csr_pass",
            rtl=[_mk(1,0x1000,csr_writes=[{"csr":"0xC00","val":"0x00000001"}])],
            iss=[_mk(1,0x1000,csr_writes=[{"csr":"0xC00","val":"0x00000002"}])],
            expect_pass=True,
            cfg=CompareConfig(ignored_csrs=frozenset({0xC00}))),

        _TC("empty_logs_incomplete",
            # No program at all, so no end was seen: never a pass (#283).
            rtl=[], iss=[], expect_pass=False, expect_incomplete=True),

        _TC("single_commit_pass",
            rtl=[_mk(1,0x1000,rd=1,rd_val=1)],
            iss=[_mk(1,0x1000,rd=1,rd_val=1)],
            expect_pass=True),

        _TC("skip_privilege_field",
            rtl=[_mk(1,0x1000,privilege="M")],
            iss=[_mk(1,0x1000,privilege="U")],
            expect_pass=True,
            cfg=CompareConfig(skip_fields=frozenset({"privilege"}))),

        _TC("csr_mask_pass",
            rtl=[_mk(1,0x1000,csr_writes=[{"csr":"0x300","val":"0x00000009"}])],
            iss=[_mk(1,0x1000,csr_writes=[{"csr":"0x300","val":"0x00000001"}])],
            expect_pass=True,
            cfg=CompareConfig(csr_masks={0x300: 0x00000001})),

        _TC("ava_all_11_codes_present",
            # Meta-test: verify all 11 AVA canonical codes are in the enum
            rtl=[], iss=[], expect_pass=True),

        _TC("seq_gap_detected",
            # step jumps from 1 to 3 (gap of 1)
            rtl=[nop(1,0x1000), _mk(3,0x1008)],
            iss=[nop(1,0x1000), _mk(3,0x1008)],
            expect_pass=False,
            expect_type=MismatchType.SEQ_GAP),
    ]


def _tmp_jsonl(entries: List[Dict]) -> str:
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return path


def run_self_tests(verbose: bool = False) -> bool:
    # ── AVA contract meta-check (no file I/O needed) ─────────────────────────
    _AVA_REQUIRED = {
        "PCMISMATCH", "REGMISMATCH", "CSRMISMATCH", "MEMMISMATCH",
        "TRAPMISMATCH", "LENGTHMISMATCH", "SEQGAP", "X0WRITTEN",
        "ALIGNMENTERROR", "SCHEMAINVALID", "BINARYHASHMISMATCH",
    }
    _implemented = {m.value for m in MismatchType}
    _missing     = _AVA_REQUIRED - _implemented

    cases  = _build_tests()
    passed = failed = errors = 0
    W = 60

    print(f"\n{'='*W}")
    print(f"  compare_commitlogs.py v{__version__} — self-test ({len(cases)} cases)")
    print(f"{'='*W}")

    # Print AVA contract check first
    if _missing:
        print(f"  FAIL  AVA contract: missing codes: {sorted(_missing)}")
        failed += 1
    else:
        print(f"  OK  AVA contract: all 11 canonical codes implemented")
        passed += 1

    for tc in cases:
        # The meta-test is handled above; skip the placeholder entry
        if tc.name == "ava_all_11_codes_present":
            continue

        rp = ip = ""
        try:
            rp = _tmp_jsonl(tc.rtl)
            ip = _tmp_jsonl(tc.iss)
            result = compare(rp, ip, cfg=tc.cfg or CompareConfig())

            ok  = True
            why = ""
            if result.passed != tc.expect_pass:
                ok  = False
                why = (f"expected passed={tc.expect_pass} "
                       f"got passed={result.passed}")
            elif tc.expect_incomplete:
                if result.status != "incomplete" or result.mismatches:
                    ok  = False
                    why = (f"expected incomplete, got {result.status} with "
                           f"{len(result.mismatches)} mismatches")
            elif not tc.expect_pass:
                if not result.mismatches:
                    ok  = False
                    why = "no mismatches returned"
                elif tc.expect_type and result.mismatches[0].mismatch_type != tc.expect_type:
                    ok  = False
                    why = (f"expected {tc.expect_type.value} "
                           f"got {result.mismatches[0].mismatch_type.value}")
                elif (tc.expect_field is not None
                      and result.mismatches[0].differing_field != tc.expect_field):
                    ok  = False
                    why = (f"expected field={tc.expect_field!r} "
                           f"got {result.mismatches[0].differing_field!r}")

            if ok:
                print(f"  OK  {tc.name}")
                if verbose and result.mismatches:
                    for m in result.mismatches:
                        print(f"       {m.to_ava_bug()}")
                passed += 1
            else:
                print(f"  FAIL  {tc.name}  — {why}")
                failed += 1

        except Exception as exc:
            print(f"  FAIL  {tc.name}  — EXCEPTION: {exc}")
            if verbose:
                import traceback; traceback.print_exc()
            errors += 1
        finally:
            for p in (rp, ip):
                if p:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass

    print(f"{'-'*W}")
    print(f"  Results: {passed} passed, {failed} failed, {errors} errors")
    print(f"{'='*W}\n")
    return failed == 0 and errors == 0


# ═══════════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════════

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="compare_commitlogs.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=textwrap.dedent(f"""\
            compare_commitlogs.py v{__version__} — Agent D: Comparator & Triage
            =====================================================================
            Stream-compare RTL vs ISS commit logs (JSONL), classify divergences,
            and emit structured artefacts for the AVA verification pipeline.
            Exit: 0=PASS  1=MISMATCH  2=ERROR
        """),
        epilog=textwrap.dedent("""\
            Examples
            --------
              python compare_commitlogs.py rtl.jsonl iss.jsonl
              python compare_commitlogs.py rtl.jsonl iss.jsonl \\
                  --seed 42 --xlen 32 --window 32 \\
                  --bug-report bug.json --junit ci.xml --markdown report.md
              python compare_commitlogs.py --all --max-mismatches 50 rtl.jsonl iss.jsonl
              python compare_commitlogs.py --batch manifest.yaml
              python compare_commitlogs.py --self-test
        """),
    )

    p.add_argument("rtl_log", nargs="?", default=None,
                   help="RTL commit log (JSONL, or - for stdin)")
    p.add_argument("iss_log", nargs="?", default=None,
                   help="ISS/golden commit log (JSONL)")

    rv = p.add_argument_group("RISC-V")
    rv.add_argument("--xlen", type=int, default=32, choices=[32, 64])

    cmp = p.add_argument_group("Comparison rules")
    cmp.add_argument("--skip-fields", nargs="+", default=[], metavar="FIELD")
    cmp.add_argument("--ignore-csrs", nargs="+", default=[], metavar="ADDR")
    cmp.add_argument("--no-x0-check", action="store_true")
    cmp.add_argument("--no-align-check", action="store_true",
                     help="Disable ALIGNMENTERROR checks for unaligned memory accesses")
    cmp.add_argument("--csr-order-sensitive", action="store_true")
    cmp.add_argument("--rtl-ended", default=None, metavar="JSON",
                     help="the RTL side's declaration of why its log stopped, as JSON: "
                          "'{\"reason\": \"halt_write\", \"addr\": \"0x...\"}'. An RTL log "
                          "may end before the ISS's terminal self-loop only if the last "
                          "RTL entry is a store to that address and the ISS has only "
                          "the loop after it; a declaration the logs do not bear out is "
                          "a mismatch of its own")
    cmp.add_argument("--strict", action="store_true",
                     help="Abort on step-number discontinuities")

    mode = p.add_argument_group("Mode")
    mode.add_argument("--all", action="store_true",
                      help="Collect all mismatches (not just the first)")
    mode.add_argument("--max-mismatches", type=int, default=1, metavar="N",
                      help="Stop after N mismatches (0=unlimited, default 1)")
    mode.add_argument("--max-parse-errors", type=int, default=10, metavar="N")
    mode.add_argument("--window", "-w", type=int, default=32, metavar="N")

    rep = p.add_argument_group("Reproduction metadata")
    rep.add_argument("--seed", type=int, default=None)
    rep.add_argument("--rtl-bin", default=None, metavar="PATH")
    rep.add_argument("--iss-bin", default=None, metavar="PATH")

    out = p.add_argument_group("Output")
    out.add_argument("--bug-report", "-o", default=None, metavar="FILE")
    out.add_argument("--junit", default=None, metavar="FILE")
    out.add_argument("--markdown", default=None, metavar="FILE")
    out.add_argument("--sarif", default=None, metavar="FILE")
    out.add_argument("--github-annotations", action="store_true")
    out.add_argument("--quiet", "-q", action="store_true")
    out.add_argument("--verbose", "-v", action="store_true")
    out.add_argument("--no-color", action="store_true")
    out.add_argument("--log-level", default="WARNING",
                     choices=["DEBUG", "INFO", "WARNING", "ERROR"])

    sp = p.add_argument_group("Special modes")
    sp.add_argument("--self-test", action="store_true")
    sp.add_argument("--generate-sample-logs", action="store_true")
    sp.add_argument("--sample-dir", default=".", metavar="DIR")
    sp.add_argument("--batch", default=None, metavar="MANIFEST",
                    help="Run batch comparison from YAML/JSON manifest file")
    sp.add_argument("--manifest", default=None, metavar="MANIFEST.json",
                    type=Path,
                    help=(
                        "AVA contract mode: read rundir/seed/bins from a manifest JSON, "
                        "run comparison, write bugreport.json, update manifest. "
                        "Exit 0=pass 1=mismatch 2=infra-error 3=config-error."
                    ))

    return p


def _parse_rtl_ended(text: Optional[str]) -> Any:
    """The `--rtl-ended` JSON, or None when none was given.  Text that is not
    JSON is kept as the string it is, so the check reports it as a declaration
    that is not a mapping instead of dropping it (#180)."""
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text


def _build_cfg(args: argparse.Namespace) -> CompareConfig:
    ignored: FrozenSet[int] = frozenset(
        int(a, 16) if a.lower().startswith("0x") else int(a)
        for a in (args.ignore_csrs or [])
    )
    if args.all:
        max_m = args.max_mismatches if args.max_mismatches > 0 else 0
    else:
        max_m = 1
    return CompareConfig(
        xlen                      = args.xlen,
        skip_fields               = frozenset(args.skip_fields or []),
        ignored_csrs              = ignored,
        enforce_x0_invariant      = not args.no_x0_check,
        csr_write_order_sensitive = args.csr_order_sensitive,
        strict_steps              = args.strict,
        check_alignment           = not args.no_align_check,
        max_parse_errors          = args.max_parse_errors,
        max_mismatches            = max_m,
        stop_on_first             = not args.all,
        window                    = args.window,
        rtl_ended                 = _parse_rtl_ended(args.rtl_ended),
    )


def _write(path: str, content: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def _emit_outputs(result: CompareResult, args: argparse.Namespace) -> None:
    if args.bug_report:
        _write(args.bug_report,
               json.dumps(result.to_bug_report(), indent=2, default=str))
        if not args.quiet:
            print(f"Bug report  -> {args.bug_report}")
    if args.junit:
        _write(args.junit, result.to_junit_xml())
        if not args.quiet:
            print(f"JUnit XML   -> {args.junit}")
    if args.markdown:
        _write(args.markdown, result.to_markdown())
        if not args.quiet:
            print(f"Markdown    -> {args.markdown}")
    if args.sarif:
        _write(args.sarif, json.dumps(result.to_sarif(), indent=2))
        if not args.quiet:
            print(f"SARIF       -> {args.sarif}")
    if args.github_annotations:
        for m in result.mismatches:
            print(m.to_github_annotation(filename=args.rtl_log or "commitlog"))


def _make_output_encoding_safe() -> None:
    """Let unencodable characters degrade instead of raising (#144).

    The summary prints non-ASCII marks.  On a console that cannot encode them
    (Windows cp1252, an ASCII locale) `print` raised after the comparison had
    finished, and the traceback exited 1 -- the mismatch code -- so a clean pair
    read as a mismatch.  The exit code is the verdict; how it is displayed must
    not be able to change it.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass    # not a TextIOWrapper (redirected to a custom object): leave it


def main(argv: Optional[List[str]] = None) -> int:
    _make_output_encoding_safe()
    parser = _build_parser()
    args   = parser.parse_args(argv)

    logging.basicConfig(
        level  = getattr(logging, args.log_level),
        format = "%(levelname)s: %(message)s",
        stream = sys.stderr,
    )

    # ── special modes ─────────────────────────────────────────────────────────
    if args.self_test:
        return EXIT_PASS if run_self_tests(verbose=args.verbose) else EXIT_MISMATCH

    if args.generate_sample_logs:
        print("Generating sample logs …")
        generate_sample_logs(output_dir=args.sample_dir)
        return EXIT_PASS

    # ── AVA manifest mode ────────────────────────────────────────────────────
    if args.manifest:
        cfg = None
        # Pass through any explicitly-set comparison flags to manifest mode
        if any([args.skip_fields, args.ignore_csrs, args.no_x0_check,
                args.no_align_check, args.csr_order_sensitive, args.strict,
                args.rtl_ended is not None]):
            try:
                cfg = _build_cfg(args)
            except (ValueError, TypeError) as exc:
                _log.error("Config error: %s", exc)
                return EXIT_CONFIG
        return main_manifest(args.manifest, base_cfg=cfg)

    # ── batch mode ────────────────────────────────────────────────────────────
    if args.batch:
        return _run_batch(args)

    # ── single-pair comparison ────────────────────────────────────────────────
    if not args.rtl_log or not args.iss_log:
        parser.error(
            "rtl_log and iss_log are required "
            "(or use --self-test / --generate-sample-logs / --batch / --manifest)"
        )

    try:
        cfg = _build_cfg(args)
    except (ValueError, TypeError) as exc:
        _log.error("Configuration error: %s", exc)
        return EXIT_CONFIG

    try:
        result = compare(
            args.rtl_log, args.iss_log,
            cfg=cfg, seed=args.seed,
            rtl_bin=args.rtl_bin, iss_bin=args.iss_bin,
        )
    except ConfigError as exc:
        _log.error("Configuration error: %s", exc)
        return EXIT_CONFIG
    except (LogFormatError, ParseError) as exc:
        _log.error("Infrastructure error: %s", exc)
        return EXIT_INFRA
    except StepError as exc:
        _log.error("Step discontinuity (strict mode): %s", exc)
        return EXIT_INFRA
    except Exception as exc:
        _log.exception("Unexpected error: %s", exc)
        return EXIT_INFRA

    use_color = not args.no_color and sys.stdout.isatty()
    if not args.quiet:
        print_summary(result, use_color=use_color, verbose=args.verbose)

    _emit_outputs(result, args)
    return exit_code_for(result)


def _run_batch(args: argparse.Namespace) -> int:
    try:
        entries = _load_manifest(args.batch)
    except Exception as exc:
        _log.error("Manifest error: %s", exc)
        return EXIT_INFRA

    base_cfg = _build_cfg(args)
    results  = compare_logs_batch(entries, base_cfg=base_cfg)
    n_pass   = sum(1 for r in results if r.passed)
    n_fail   = len(results) - n_pass
    use_color = not args.no_color and sys.stdout.isatty()
    out_dir  = Path(args.bug_report or ".")

    print(f"\nBatch: {n_pass}/{len(results)} PASS, {n_fail} FAIL\n")
    for entry, result in zip(entries, results):
        label  = entry.label or "run"
        status = {"passed": "PASS", "failed": "FAIL",
                  "incomplete": "INCOMPLETE"}[result.status]
        print(f"  [{status}] {label}")
        if not result.passed and not args.quiet:
            print_summary(result, use_color=use_color)
        if args.bug_report and not result.passed:
            _write(str(out_dir / f"{label}_bug_report.json"),
                   json.dumps(result.to_bug_report(), indent=2, default=str))

    codes = [exit_code_for(r) for r in results]
    if EXIT_MISMATCH in codes:
        return EXIT_MISMATCH
    return EXIT_INCOMPLETE if EXIT_INCOMPLETE in codes else EXIT_PASS


# ═══════════════════════════════════════════════════════════════════════════════
# Public importable API
# ═══════════════════════════════════════════════════════════════════════════════

def compare_logs(
    rtl_path:      str,
    iss_path:      str,
    *,
    cfg:           Optional[CompareConfig] = None,
    seed:          Optional[int]           = None,
    rtl_bin:       Optional[str]           = None,
    iss_bin:       Optional[str]           = None,
    xlen:          int                     = 32,
    window:        int                     = 32,
    stop_on_first: bool                    = True,
) -> CompareResult:
    """Primary importable API for the AVA verification pipeline.

    Minimal usage::

        from compare_commitlogs import compare_logs
        result = compare_logs("rtl.commitlog.jsonl", "iss.commitlog.jsonl", seed=42)
        verification_result.bugs.extend(result.bugs)
        if not result.passed:
            Path("bug_report.json").write_text(
                json.dumps(result.to_bug_report(), indent=2))

    Parameters
    ----------
    rtl_path      : path to RTL JSONL commit log
    iss_path      : path to ISS/golden JSONL commit log
    cfg           : full CompareConfig (takes precedence over keyword shortcuts)
    seed          : RNG seed used to generate the test
    rtl_bin       : RTL simulator binary path
    iss_bin       : ISS binary path (e.g. spike)
    xlen          : RISC-V word width 32|64 — ignored if cfg is given
    window        : context window depth — ignored if cfg is given
    stop_on_first : stop after first mismatch — ignored if cfg is given
    """
    if cfg is None:
        cfg = CompareConfig(xlen=xlen, window=window, stop_on_first=stop_on_first)
    return compare(rtl_path, iss_path, cfg=cfg, seed=seed,
                   rtl_bin=rtl_bin, iss_bin=iss_bin)


if __name__ == "__main__":
    sys.exit(main())
