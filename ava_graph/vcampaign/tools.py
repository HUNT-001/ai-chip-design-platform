"""Which verification tools are here, and at which version.

A probe is ``ava_evidence.manifest.tool_version(<exe>, <args>)``: the first
line of the tool's own version output, the same call a reproduction attempt
makes (``ava_evidence.repro.reproduce``), so a recorded version can be
compared with a re-run's.  A tool that is not on PATH, or whose version query
fails, is unavailable; nothing downstream may treat it as present.

Names are executable names.  ``cocotb-config`` stands for the cocotb Python
package it ships with.  ``yosys-smtbmc`` ships with yosys and has no version
flag: its probe checks it is on PATH and it is not listed in a record's
tools (the yosys entry carries the version).
"""
from __future__ import annotations

import shutil
from typing import Any, Dict, Sequence

from ava_evidence import manifest as M

ADAPTER_VERSION = "ava-vcampaign-adapter/1.0"

VERSION_ARGS: Dict[str, Sequence[str]] = {
    "verilator": ("--version",),
    "iverilog": ("-V",),
    "yosys": ("-V",),
    "z3": ("--version",),
    "cocotb-config": ("--version",),
}
PRESENCE_ONLY = ("yosys-smtbmc",)


def probe(name: str) -> Dict[str, Any]:
    """``{"name", "version", "version_args"}``; ``version`` None (with ``unavailable``) when absent."""
    if name in PRESENCE_ONLY:
        if shutil.which(name) is None:
            return {"name": name, "version": None, "unavailable": "not on PATH"}
        return {"name": name, "version": "present (no version flag; see yosys)", "record": False}
    if name not in VERSION_ARGS:
        return {"name": name, "version": None, "unavailable": "unknown tool"}
    t = M.tool_version(name, VERSION_ARGS[name])
    t["version_args"] = list(VERSION_ARGS[name])
    return t


def available(name: str) -> bool:
    return probe(name).get("version") is not None


def probe_all(names: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    return {n: probe(n) for n in names}


def record_entry(p: Dict[str, Any]) -> Dict[str, Any]:
    """The tools[] entry a record gets: name, version and how the version was read."""
    out = {"name": p["name"], "version": p.get("version")}
    if p.get("version_args"):
        out["version_args"] = list(p["version_args"])
    return out


def record_entries(probes: Dict[str, Dict[str, Any]]) -> list:
    return [record_entry(p) for p in probes.values() if p.get("record", True)]
