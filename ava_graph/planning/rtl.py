"""A structural reader for (System)Verilog source: modules, ports, parameters,
instances, includes and the constructs a change can touch.

This is not an elaborator.  It strips comments and strings, then reads module
headers and bodies with regular expressions.  What it reports is what the text
says; anything it cannot read with confidence is listed in ``unparsed`` and the
caller must treat that file's impact as unknown, never as none.

Per module it keeps:

* ``ports`` and ``params``: name, direction/kind, the declared range text
* ``instances``: (module type, instance name) for every ``type [#(...)] name (``
  whose type is not a keyword
* ``constructs``: the kinds of logic in the body (sequential, case/FSM state,
  reset, arithmetic, memory arrays, assertions, generate)
* ``body_sha``: sha256 of the body with whitespace collapsed, so a
  whitespace-only edit does not count as a logic change
* ``header_sha`` / ``ports_sha`` / ``params_sha``: the interface, separately
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = "ava-rtl-structure/1.0"
RTL_SUFFIXES = (".sv", ".v", ".svh", ".vh")
HEADER_SUFFIXES = (".svh", ".vh")

KEYWORDS = frozenset("""
always always_comb always_ff always_latch assign assert assume cover property sequence begin end case casez
casex endcase default if else for foreach while repeat forever function endfunction task endtask initial
final generate endgenerate genvar localparam parameter input output inout logic wire reg bit int integer
signed unsigned module endmodule typedef enum struct packed union return import export interface endinterface
modport unique priority posedge negedge or and not xor fork join join_any join_none wait disable automatic
static const var string real time void program endprogram class endclass package endpackage bind
""".split())

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
_MODULE = re.compile(r"\bmodule\s+(?:automatic\s+|static\s+)?([A-Za-z_]\w*)(.*?)\bendmodule\b", re.S)
_INCLUDE = re.compile(r'`include\s+"([^"]+)"')
_PARAM_HDR = re.compile(r"#\s*\((.*?)\)\s*\(", re.S)
_PORT = re.compile(r"\b(input|output|inout)\b\s*(?:(?:logic|wire|reg|bit|var|signed|unsigned)\s+)*"
                   r"(\[[^\]]*\])?\s*([A-Za-z_]\w*)")
_PARAM = re.compile(r"\b(parameter|localparam)\b\s*(?:(?:bit|logic|int|integer|unsigned|signed|"
                    r"int\s+unsigned)\s+)*(\[[^\]]*\])?\s*([A-Za-z_]\w*)\s*=\s*([^,;)]+)")
_INST = re.compile(r"(?:^|[;\s])([A-Za-z_]\w*)(?:\s*(#\s*\((?:[^()]|\([^()]*\))*\))\s*|\s+)([A-Za-z_]\w*)\s*"
                   r"(\[[^\]]*\])?\s*\(", re.M)
_CONSTRUCTS = {
    "sequential": re.compile(r"\balways_ff\b|\balways\s*@\s*\(\s*(?:pos|neg)edge"),
    "combinational": re.compile(r"\balways_comb\b|\bassign\b|\balways\s*@\s*\(\s*\*\s*\)"),
    "case": re.compile(r"\bcase[zx]?\s*\("),
    "state_machine": re.compile(r"\b(?:state|st|fsm)_?(?:q|d|r|n|next|reg)?\b\s*(?:<=|=)|\benum\b"),
    "reset": re.compile(r"\b(?:rst|reset)\w*\b"),
    "arithmetic": re.compile(r"[^=!<>+\-]\s*[+\-*]\s*[^=+\-]|<<|>>>?|\$signed"),
    "memory": re.compile(r"\b(?:logic|reg|bit)\b[^;]*\]\s*[A-Za-z_]\w*\s*\[[^\]]+\]"),
    "assertion": re.compile(r"\bassert\b|\bassume\b|\bcover\b"),
    "generate": re.compile(r"\bgenerate\b|\bgenvar\b"),
    "handshake": re.compile(r"\b\w*(?:valid|ready|full|empty|push|pop)\w*\b"),
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def strip(text: str) -> str:
    """Comments removed (newlines kept, so line numbers survive); strings blanked."""
    def keep_lines(m: "re.Match[str]") -> str:
        return "\n" * m.group(0).count("\n")
    t = _COMMENT.sub(keep_lines, text)
    return _STRING.sub('""', t)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _split_header(rest: str) -> Tuple[str, str]:
    """(header, body): the header ends at the first ';' after the port list's closing ')'."""
    depth = 0
    for i, ch in enumerate(rest):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == ";" and depth == 0:
            return rest[:i], rest[i + 1:]
    return rest, ""


def parse_text(text: str, path: str = "") -> Dict[str, Any]:
    """Structure of one file.  ``ok`` is False when the text has no module and is not a header."""
    clean = strip(text)
    includes = sorted(set(_INCLUDE.findall(text)))
    modules: Dict[str, Dict[str, Any]] = {}
    problems: List[str] = []
    opens = len(re.findall(r"\bmodule\b", clean))
    ends = len(re.findall(r"\bendmodule\b", clean))
    if opens != ends:
        problems.append(f"{opens} 'module' vs {ends} 'endmodule'")
    for m in _MODULE.finditer(clean):
        name, rest = m.group(1), m.group(2)
        header, body = _split_header(rest)
        params = [{"kind": k, "range": (r or "").replace(" ", ""), "name": n, "default": _norm(d)}
                  for k, r, n, d in _PARAM.findall(header + ";" + body)]
        ports = [{"dir": d, "range": (r or "").replace(" ", ""), "name": n}
                 for d, r, n in _PORT.findall(header)]
        if not ports:   # non-ANSI style: directions in the body
            ports = [{"dir": d, "range": (r or "").replace(" ", ""), "name": n}
                     for d, r, n in _PORT.findall(body)]
        insts = []
        for t, prm, inst, _arr in _INST.findall(body):
            if t in KEYWORDS or inst in KEYWORDS or t == name:
                continue
            insts.append({"type": t, "name": inst, "params": _norm(prm) if prm else ""})
        constructs = sorted(k for k, rx in _CONSTRUCTS.items() if rx.search(body))
        macro_calls = sorted(set(re.findall(r"`([A-Za-z_]\w*)\s*\(", body)))
        line = clean[:m.start()].count("\n") + 1
        pub_params = [p for p in params if p["kind"] == "parameter"]
        modules[name] = {
            "name": name, "line": line, "ports": ports, "params": params, "instances": insts,
            "constructs": constructs, "macro_calls": macro_calls,
            "body_sha": sha(_norm(body)), "header_sha": sha(_norm(header)),
            "ports_sha": sha(repr([(p["dir"], p["range"], p["name"]) for p in ports])),
            "params_sha": sha(repr([(p["name"], p["range"], p["default"]) for p in pub_params])),
            "localparams_sha": sha(repr([(p["name"], p["default"]) for p in params if p["kind"] == "localparam"])),
            "body_norm": _norm(body),
        }
    is_header = path.endswith(HEADER_SUFFIXES)
    ok = bool(modules) or is_header
    if not ok:
        problems.append("no module definition found")
    return {"schema": SCHEMA, "path": path, "ok": ok and not problems, "header": is_header,
            "includes": includes, "modules": modules, "problems": problems,
            "macros": sorted(set(re.findall(r"`define\s+([A-Za-z_]\w*)", text))),
            "macro_uses": sorted(set(re.findall(r"`([A-Za-z_]\w*)", clean)) -
                                 {"include", "define", "ifdef", "ifndef", "else", "endif", "elsif", "timescale",
                                  "default_nettype", "undef", "resetall"}),
            "text_sha": sha(text), "norm_sha": sha(_norm(clean))}


def is_rtl(path: str) -> bool:
    return path.endswith(RTL_SUFFIXES)


def design_index(files: Dict[str, str]) -> Dict[str, Any]:
    """Index a set of {path: text}: module -> file, the instantiation graph, include users.

    ``depends``: module -> sorted module types it instantiates that are defined in the set.
    ``external``: instance types not defined in the set (library cells, missing files).
    ``ambiguous``: names defined in more than one file (a design and its copy): dependency
    edges to them are kept but marked ambiguous.
    """
    parsed = {p: parse_text(t, p) for p, t in sorted(files.items()) if is_rtl(p)}
    where: Dict[str, List[str]] = {}
    for p, s in parsed.items():
        for m in s["modules"]:
            where.setdefault(m, []).append(p)
    depends: Dict[str, List[str]] = {}
    external: Dict[str, List[str]] = {}
    for p, s in parsed.items():
        for m, info in s["modules"].items():
            ds = sorted({i["type"] for i in info["instances"] if i["type"] in where})
            ex = sorted({i["type"] for i in info["instances"] if i["type"] not in where})
            depends[m] = sorted(set(depends.get(m, [])) | set(ds))
            if ex:
                external[m] = ex
    users: Dict[str, List[str]] = {}
    base = {p.rsplit("/", 1)[-1]: p for p in parsed}
    for p, s in parsed.items():
        for inc in s["includes"]:
            tgt = base.get(inc.rsplit("/", 1)[-1])
            if tgt:
                users.setdefault(tgt, []).append(p)
    # a file that uses a macro a header defines depends on that header, even when the
    # header reaches it on the command line instead of through `include
    defs = {h: set(s["macros"]) for h, s in parsed.items() if s["header"]}
    for p, s in parsed.items():
        for h, ms in defs.items():
            if h != p and ms & set(s["macro_uses"]) and p not in users.get(h, []):
                users.setdefault(h, []).append(p)
    return {"files": parsed, "module_file": {m: ps[0] for m, ps in where.items()},
            "ambiguous": sorted(m for m, ps in where.items() if len(ps) > 1),
            "depends": depends, "external": external,
            "include_users": {k: sorted(v) for k, v in users.items()},
            # a module whose body calls a function-like macro may build instances the reader cannot see
            "opaque": {m: info["macro_calls"] for s in parsed.values() for m, info in s["modules"].items()
                       if info.get("macro_calls")},
            "unparsed": sorted(p for p, s in parsed.items() if not s["ok"])}


def parents_of(depends: Dict[str, List[str]]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for m, ds in depends.items():
        for d in ds:
            out.setdefault(d, []).append(m)
    return {k: sorted(v) for k, v in out.items()}


def module_lines(text: str, name: str) -> Optional[Tuple[int, int]]:
    """1-based (first, last) line of ``module name ... endmodule`` in ``text``, or None."""
    clean = strip(text)
    for m in _MODULE.finditer(clean):
        if m.group(1) == name:
            return clean[:m.start()].count("\n") + 1, clean[:m.end()].count("\n") + 1
    return None
