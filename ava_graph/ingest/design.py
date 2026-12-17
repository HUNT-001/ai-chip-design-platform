"""Design-specific links: the Ibex core's RTL, its injected-bug table, and the
annotation that maps an instruction to the Ibex module that executes it.

Two kinds of fact live here and they are kept apart:

* recorded: Ibex's module hierarchy, parsed from lowRISC/ibex at the pinned
  commit (``validation/ibex/rtl_bugs.py`` IBEX_COMMIT), and the file each
  injected bug patches (the patch's own ``diff --git`` header)
* inferred: which module executes an instruction.  That is a reading of
  Ibex's datapath, the same table ava-relate-graph uses (its
  ``src/avagraph/rtl.py`` IMPLEMENTED_IN), not something parsed from the RTL.
  A FAILURE_AFFECTS_MODULE edge made from it is always ``inferred``.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import schema as S
from ..store import GraphStore
from . import rtl

IBEX_REPO = "https://github.com/lowRISC/ibex"
IBEX_DESIGN = "lowRISC/ibex@041098fe"
ANNOTATION = "annotation:ibex-implemented-in@1"

IMPLEMENTED_IN = {
    "ibex_alu": "lui auipc jal jalr beq bne blt bge bltu bgeu addi slti sltiu xori ori andi slli "
                "srli srai add sub sll slt sltu xor srl sra or and",
    "ibex_multdiv_fast": "mul mulh mulhsu mulhu div divu rem remu",
    "ibex_load_store_unit": "lb lh lw lbu lhu sb sh sw",
    "ibex_cs_registers": "csrrw csrrs csrrc csrrwi csrrsi csrrci",
    "ibex_controller": "ecall ebreak mret wfi fence",
}
MODULE_OF = {mn: mod for mod, names in IMPLEMENTED_IN.items() for mn in names.split()}

# Only a mismatch in what the instruction itself wrote (a register, memory, a
# CSR, x0) is about that instruction.  A PC mismatch is about the instruction
# before it, an instruction-word mismatch is about fetch, and a length
# mismatch is about where a log ends, so none of those is linked to a module.
RESULT_TYPES = ("REGMISMATCH", "MEMMISMATCH", "CSRMISMATCH", "X0WRITTEN")


def ingest_ibex_rtl(g: GraphStore, ibex_root: Path) -> Dict[str, Any]:
    """Parse ``rtl/*.sv`` of a lowRISC/ibex checkout (git-tracked files only)."""
    ibex_root = Path(ibex_root)
    commit = subprocess.run(["git", "-C", str(ibex_root), "rev-parse", "HEAD"], check=True,
                            capture_output=True, text=True).stdout.strip()
    tracked = subprocess.run(["git", "-C", str(ibex_root), "ls-files", "rtl"], check=True,
                             capture_output=True, text=True).stdout.split()
    files = rtl.scan_tree(ibex_root, [p for p in tracked if p.endswith(rtl.HDL_SUFFIXES)])
    out = rtl.ingest_rtl(g, IBEX_REPO, files, commit=commit)
    out["commit"] = commit
    return out


_DIFF_FILE = re.compile(r"^diff --git a/(\S+) b/(\S+)", re.M)


def ingest_known_defects(g: GraphStore, bugs_dir: Path, table: List[Any]) -> int:
    """KnownDefect nodes from the injected-bug table and its patches."""
    n = 0
    for bug in table:
        patch = Path(bugs_dir) / f"{bug.id}.patch"
        if not patch.is_file():
            continue
        data = patch.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        did, _ = g.upsert_node("KnownDefect", {"id": bug.id},
                               {"description": bug.reaches, "patch_sha256": digest,
                                "design": IBEX_DESIGN, "executed": False})
        prov = [f"file:validation/ibex/rtl_bugs/{bug.id}.patch@{digest}"]
        for m_ in _DIFF_FILE.finditer(data.decode("utf-8", errors="replace")):
            fid, _ = g.upsert_node("SourceFile", {"repo": IBEX_REPO, "path": m_.group(2)})
            g.upsert_edge("KNOWN_DEFECT_IN_FILE", did, fid, strength=S.RECORDED, provenance=prov)
        for prog in bug.targets:
            tid, _ = g.upsert_node("Test", {"id": f"ibex-rtl:{prog}"},
                                   {"note": "the Ibex program run_rtl_bugs.sh uses for this bug"})
            g.upsert_edge("KNOWN_DEFECT_TARGETS_TEST", did, tid, strength=S.RECORDED, provenance=prov)
        n += 1
    return n


def _design_of(g: GraphStore, xid: str) -> Optional[str]:
    import json
    for cfg in g.out(xid, "EXECUTION_USES_CONFIGURATION"):
        try:
            return json.loads(g.nodes[cfg]["props"].get("config") or "{}").get("design")
        except ValueError:
            return None
    return None


def annotate_failures(g: GraphStore, only: Optional[List[str]] = None, *,
                      repo: str = IBEX_REPO, design: str = IBEX_DESIGN,
                      module_of: Optional[Dict[str, str]] = None,
                      provenance: str = ANNOTATION) -> Dict[str, int]:
    """Link Ibex failures to the module the annotation says executes their
    instruction.  Only result mismatches (``RESULT_TYPES``) are linked; a
    failure of another type, or whose instruction the table does not list,
    gets no link and is counted.

    ``repo``, ``design``, ``module_of`` and ``provenance`` default to Ibex.
    Another design passes its own table and its own provenance tag, so its
    links never read as Ibex's."""
    table = MODULE_OF if module_of is None else module_of
    modules = {g.nodes[mid]["props"]["name"]: mid for mid in g.of_kind("Module")
               if g.nodes[mid]["props"]["repo"] == repo}
    out = {"linked": 0, "not_a_result_mismatch": 0, "instruction_not_annotated": 0}
    for fid in sorted(g.of_kind("Failure") if only is None else only):
        xs = g.out(fid, "FAILURE_OCCURS_IN_EXECUTION")
        if not xs or _design_of(g, xs[0]) != design:
            continue
        p = g.nodes[fid]["props"]
        if p.get("type") not in RESULT_TYPES:
            out["not_a_result_mismatch"] += 1
            continue
        mod = table.get(p.get("mnemonic") or "")
        if not mod or mod not in modules:
            out["instruction_not_annotated"] += 1
            continue
        g.upsert_edge("FAILURE_AFFECTS_MODULE", fid, modules[mod], strength=S.INFERRED,
                      provenance=[provenance],
                      props={"basis": f"{p.get('mnemonic')} executes in {mod}"})
        out["linked"] += 1
    return out
