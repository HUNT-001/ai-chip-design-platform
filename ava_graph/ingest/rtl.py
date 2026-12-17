"""RTL structure: which file declares which module, and which module
instantiates which.

This is a structural reader, not an elaborator.  It strips comments and
strings, finds ``module NAME ... endmodule`` blocks, and inside each one
finds statements of the form ``TYPE [#(...)] INSTANCE [range] (`` where TYPE
is not a SystemVerilog keyword.  It does not evaluate ``generate`` conditions,
``ifdef``s or parameters, so an instance inside a branch that is never built
still counts.  It resolves an instantiated name to the module definitions in
the same directory first, then the same top-level directory, then anywhere in
the repository; one definition gives a recorded edge, several give one
inferred edge to each, and none leaves the instance unresolved (reported,
not guessed).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .. import schema as S
from ..store import GraphStore

HDL_SUFFIXES = (".v", ".sv", ".vh", ".svh")

KEYWORDS = set("""
accept_on alias always always_comb always_ff always_latch and assert assign assume automatic before
begin bind bins binsof bit break buf bufif0 bufif1 byte case casex casez cell chandle checker class
clocking cmos config const constraint context continue cover covergroup coverpoint cross deassign
default defparam design disable dist do edge else end endcase endchecker endclass endclocking
endconfig endfunction endgenerate endgroup endinterface endmodule endpackage endprimitive endprogram
endproperty endspecify endsequence endtable endtask enum event eventually expect export extends extern
final first_match for force foreach forever fork forkjoin function generate genvar global highz0
highz1 if iff ifnone ignore_bins illegal_bins implements implies import incdir include initial inout
input inside instance int integer interconnect interface intersect join join_any join_none large let
liblist library local localparam logic longint macromodule matches medium modport module nand negedge
nettype new nexttime nmos nor noshowcancelled not notif0 notif1 null or output package packed
parameter pmos posedge primitive priority program property protected pull0 pull1 pulldown pullup
pulsestyle_ondetect pulsestyle_onevent pure rand randc randcase randsequence rcmos real realtime ref
reg reject_on release repeat restrict return rnmos rpmos rtran rtranif0 rtranif1 s_always
s_eventually s_nexttime s_until s_until_with scalared sequence shortint shortreal showcancelled signed
small soft solve specify specparam static string strong strong0 strong1 struct super supply0 supply1
sync_accept_on sync_reject_on table tagged task this throughout time timeprecision timeunit tran
tranif0 tranif1 tri tri0 tri1 triand trior trireg type typedef union unique unique0 unsigned until
until_with untyped use uwire var vectored virtual void wait wait_order wand weak weak0 weak1 while
wildcard wire with within wor xnor xor
""".split())

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
_DIRECTIVE = re.compile(r"^[ \t]*`[^\n]*", re.M)
_MODULE = re.compile(r"\b(?:module|macromodule)\s+(?:automatic\s+|static\s+)?([A-Za-z_][\w$]*)")
_ENDMODULE = re.compile(r"\bendmodule\b")
_IDENT = re.compile(r"[A-Za-z_][\w$]*")


def strip_hdl(text: str) -> str:
    """Comments, strings and compiler directives removed; line count kept."""
    def blank(m: "re.Match[str]") -> str:
        return re.sub(r"[^\n]", " ", m.group(0))
    text = _COMMENT.sub(blank, text)
    text = _STRING.sub(blank, text)
    return _DIRECTIVE.sub(blank, text)


def _skip_balanced(s: str, i: int, open_ch: str, close_ch: str) -> int:
    """Index after the bracket that closes the one at ``s[i]`` (or len(s))."""
    depth = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _skip_ws(s: str, i: int) -> int:
    n = len(s)
    while i < n and s[i].isspace():
        i += 1
    return i


def instances(body: str) -> List[Tuple[str, str, int]]:
    """``(type, instance name, offset)`` for every module instantiation in ``body``."""
    out = []
    n = len(body)
    i = 0
    stmt_start = True
    while i < n:
        c = body[i]
        if c in ";":
            stmt_start = True
            i += 1
            continue
        if c.isspace():
            i += 1
            continue
        m = _IDENT.match(body, i)
        if not m:
            if c == "(":
                i = _skip_balanced(body, i, "(", ")")
            elif c == "{":
                i = _skip_balanced(body, i, "{", "}")
            else:
                i += 1
            stmt_start = c in ":"
            continue
        word = m.group(0)
        j = m.end()
        if word in ("begin", "end", "generate", "endgenerate", "else", "endcase", "join",
                    "fork", "endfunction", "endtask"):
            stmt_start = True
            i = j
            continue
        if stmt_start and word not in KEYWORDS:
            k = _skip_ws(body, j)
            if k < n and body[k] == "#":
                k = _skip_ws(body, k + 1)
                if k < n and body[k] == "(":
                    k = _skip_ws(body, _skip_balanced(body, k, "(", ")"))
            im = _IDENT.match(body, k)
            if im and im.group(0) not in KEYWORDS:
                k2 = _skip_ws(body, im.end())
                while k2 < n and body[k2] == "[":
                    k2 = _skip_ws(body, _skip_balanced(body, k2, "[", "]"))
                if k2 < n and body[k2] == "(":
                    out.append((word, im.group(0), i))
                    i = _skip_balanced(body, k2, "(", ")")
                    stmt_start = False
                    continue
        stmt_start = False
        i = j
    return out


def parse_hdl(text: str) -> List[Dict[str, Any]]:
    """``[{name, line, instantiates: [(type, instance)]}]`` for one file's text."""
    s = strip_hdl(text)
    mods = []
    pos = 0
    while True:
        m = _MODULE.search(s, pos)
        if not m:
            break
        end = _ENDMODULE.search(s, m.end())
        stop = end.start() if end else len(s)
        body = s[m.end():stop]
        mods.append({"name": m.group(1), "line": s.count("\n", 0, m.start()) + 1,
                     "instantiates": [(t, inst) for t, inst, _ in instances(body)]})
        pos = end.end() if end else len(s)
    return mods


def scan_tree(root: Path, rel_paths: Optional[Iterable[str]] = None,
              exclude: Tuple[str, ...] = ("_legacy/", "corpus/", ".git/")) -> Dict[str, Dict[str, Any]]:
    """Parse every HDL file under ``root``: ``{posix rel path: {sha256, modules}}``."""
    root = Path(root)
    if rel_paths is None:
        rel_paths = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                           if p.is_file() and p.suffix in HDL_SUFFIXES)
    out = {}
    for rel in rel_paths:
        if any(rel.startswith(x) or f"/{x}" in f"/{rel}" for x in exclude):
            continue
        data = (root / rel).read_bytes()
        out[rel] = {"sha256": hashlib.sha256(data).hexdigest(),
                    "modules": parse_hdl(data.decode("utf-8", errors="replace"))}
    return out


def _scope(path: str) -> Tuple[str, str]:
    p = PurePosixPath(path)
    return str(p.parent), (p.parts[0] if len(p.parts) > 1 else "")


def ingest_rtl(g: GraphStore, repo_url: str, files: Dict[str, Dict[str, Any]],
               commit: Optional[str] = None) -> Dict[str, Any]:
    """Add files, modules and instantiation edges.  Re-reading a file replaces
    the module edges an earlier read of that path recorded."""
    rid, _ = g.upsert_node("Repository", {"url": repo_url})
    defs: Dict[str, List[Tuple[str, str]]] = {}
    for path, info in files.items():
        for mod in info["modules"]:
            defs.setdefault(mod["name"], []).append((path, mod["name"]))
    stats = {"files": 0, "modules": 0, "edges_recorded": 0, "edges_inferred": 0,
             "unresolved": []}
    mids: Dict[Tuple[str, str], str] = {}
    for path, info in sorted(files.items()):
        fid, _ = g.upsert_node("SourceFile", {"repo": repo_url, "path": path},
                               {"sha256": info["sha256"], "hdl": True})
        prov = f"file:{path}@{info['sha256']}"
        g.upsert_edge("FILE_IN_REPOSITORY", fid, rid, strength=S.RECORDED,
                      provenance=[f"file:{path}"])
        g.remove_edges_from(fid, "FILE_CONTAINS_MODULE", f"file:{path}@")
        stats["files"] += 1
        for mod in info["modules"]:
            mid, _ = g.upsert_node("Module", {"repo": repo_url, "path": path, "name": mod["name"]},
                                   {"line": mod["line"], "commit": commit})
            mids[(path, mod["name"])] = mid
            g.upsert_edge("FILE_CONTAINS_MODULE", fid, mid, strength=S.RECORDED,
                          provenance=[prov], props={"line": mod["line"]})
            stats["modules"] += 1
    for path, info in sorted(files.items()):
        d, top = _scope(path)
        prov = f"file:{path}@{info['sha256']}"
        for mod in info["modules"]:
            src = mids[(path, mod["name"])]
            g.remove_edges_from(src, "MODULE_DEPENDS_ON_MODULE", f"file:{path}@")
            for typ, inst in mod["instantiates"]:
                cands = defs.get(typ, [])
                tier = ([c for c in cands if _scope(c[0])[0] == d]
                        or [c for c in cands if top and _scope(c[0])[1] == top]
                        or cands)
                if not tier:
                    stats["unresolved"].append({"module": mod["name"], "file": path,
                                                "type": typ, "instance": inst})
                    continue
                strength = S.RECORDED if len(tier) == 1 else S.INFERRED
                for c in tier:
                    g.upsert_edge("MODULE_DEPENDS_ON_MODULE", src, mids[c], strength=strength,
                                  provenance=[prov],
                                  props={"instance": inst, "candidates": len(tier)})
                    stats["edges_recorded" if strength == S.RECORDED else "edges_inferred"] += 1
    stats["unresolved_count"] = len(stats["unresolved"])
    stats["unresolved"] = stats["unresolved"][:50]
    return stats
