"""Held-out RTL faults: mutation operators the single-edit catalogue cannot undo (Day 17).

    ms = mutants(files, paths)               # every held-out mutant of the given RTL files, fixed order
    catalogue_reaches(m, original)           # True if one catalogue edit anywhere in the module restores it
    manifest_entry(m, original)              # JSON record with the diff and the mutant's sha256

Day 16's faults and its repair catalogue (``repair.single_edits``) were written by
the same hand and share classes (operator swaps, ``$signed``, slice and constant
moves).  These operators are chosen from the other side of that line: each
changes the structure of a statement rather than one token of it.

``operand_swap``       ``x - y`` -> ``y - x`` (also ``<<``, ``>>``)
``negation_drop``      ``!x`` / ``~x`` -> ``x``
``negation_add``       ``if (x ...)`` -> ``if (!x ...)``
``term_drop``          ``a && b`` -> ``a`` or ``b`` (also ``||``)
``signal_substitute``  a right-hand-side signal replaced by another declared with the same width
``port_swap``          two same-width actual signals of one instance swapped
``ternary_swap``       ``c ? x : y`` -> ``c ? y : x``
``statement_delete``   one non-reset clocked assignment removed
``case_body_swap``     the bodies of two adjacent single-line case items exchanged
``concat_swap``        ``{a, b}`` -> ``{b, a}``
``enum_compare``       ``== STATE`` compared against another state of the same enum

``mutants`` drops a mutant the catalogue can undo with one edit anywhere in its
module (``catalogue_reaches``), a mutant that only changes whitespace, and one
whose line no localiser region covers.  Which mutants are killed by the tests,
and which are sampled, is the evaluation script's business
(``scripts/day17_heldout.py``), not this module's.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..planning import rtl as R
from . import localize as LO
from . import repair as RP

OPERATORS = ("operand_swap", "negation_drop", "negation_add", "term_drop", "signal_substitute", "port_swap",
             "ternary_swap", "statement_delete", "case_body_swap", "concat_swap", "enum_compare")

KEYWORDS = {"if", "else", "begin", "end", "case", "unique", "endcase", "default", "assign", "always_ff",
            "always_comb", "always", "posedge", "negedge", "or", "and", "logic", "wire", "reg", "int", "for",
            "module", "endmodule", "input", "output", "parameter", "localparam", "typedef", "enum"}
DECL = re.compile(r"^\s*(?:input|output|inout)?\s*(?:logic|wire|reg)\s*(\[[^\]]+\])?\s*([A-Za-z_]\w*(?:\s*,\s*"
                  r"[A-Za-z_]\w*)*)\s*[;,)]?")
OPERAND = r"[A-Za-z_][\w]*(?:\[[^\]]+\])?|\d+'[bdh][0-9a-fA-F_]+"
SKIP = re.compile(r"^\s*(module|endmodule|input|output|inout|logic|wire|reg|localparam|parameter|typedef|"
                  r"state_t|//|\)|\();?")


def _module(text: str) -> Optional[str]:
    m = re.search(r"\bmodule\s+([A-Za-z_]\w*)", R.strip(text))
    return m.group(1) if m else None


def _widths(text: str) -> Dict[str, str]:
    """name -> declared range text ('' for one bit); arrays are left out."""
    out: Dict[str, str] = {}
    for ln in R.strip(text).splitlines():
        m = DECL.match(ln)
        if not m:
            continue
        rest = ln[m.end(2):]
        if re.match(r"\s*\[", rest):
            continue                        # unpacked array
        for name in re.split(r"\s*,\s*", m.group(2)):
            out[name] = re.sub(r"\s+", "", m.group(1) or "")
    return out


def _enum_states(text: str) -> List[str]:
    return RP._enum_states(text)


def _body_lines(text: str, module: str) -> List[int]:
    span = R.module_lines(text, module)
    if not span:
        return []
    clean = R.strip(text).splitlines()
    out, in_ports = [], True
    for ln in range(span[0], span[1] + 1):
        s = clean[ln - 1]
        if in_ports:
            if re.search(r"\)\s*;", s):
                in_ports = False
            continue
        if not s.strip() or SKIP.match(s):
            continue
        out.append(ln)
    return out


def _reset_lines(text: str, module: str) -> set:
    lines = set()
    for r in LO.regions(text, "x.sv", module):
        span = r.get("reset_span")
        if span:
            lines.update(range(span[0], span[1] + 1))
    return lines


def _line_mutants(src: str, code: str, op_ctx: Dict[str, Any]) -> Iterable[Tuple[str, str, str]]:
    """(operator, new_line, why) for one source line; positions come from the comment-free ``code``."""
    a, b = RP._rhs_span(code)
    seg = code[a:b]
    widths, states = op_ctx["widths"], op_ctx["states"]
    lhs = re.match(r"\s*(?:assign\s+)?(?:if\s*\([^)]*\)\s*)?([A-Za-z_]\w*)", code)
    lhs_name = lhs.group(1) if lhs else None
    for m in re.finditer(rf"({OPERAND})\s*(-|<<|>>)(?![>=])\s*({OPERAND})", seg):
        x, opr, y = m.group(1), m.group(2), m.group(3)
        if x != y:
            new = src[:a + m.start()] + f"{y} {opr} {x}" + src[a + m.end():]
            yield "operand_swap", new, f"'{x} {opr} {y}' -> '{y} {opr} {x}'"
    for m in re.finditer(r"([!~])(?!=)\s*(?=[A-Za-z_(])", seg):
        yield "negation_drop", src[:a + m.start()] + src[a + m.end():], f"drop '{m.group(1)}'"
    m = re.search(r"\bif\s*\(", code)
    if m:
        close = _match(code, m.end() - 1)
        if close is not None:
            inner = src[m.end():close]
            yield "negation_add", src[:m.end()] + f"!({inner})" + src[close:], "negate the whole condition"
    term = rf"(?<![=!<>+\-&|^~\w\]'])\s*(!?(?:{OPERAND}))\s*(&&|\|\|)\s*(!?(?:{OPERAND}))(?!\s*[=!<>+\-&|^\w\[])"
    for m in re.finditer(term, seg):
        before = seg[:m.start(1)].rstrip()
        if before and before[-1] in "=!<>+-&|^~?:":
            continue                        # the left operand is part of a comparison or arithmetic
        s1, e3 = a + m.start(1), a + m.end(3)
        yield "term_drop", src[:s1] + m.group(1) + src[e3:], f"drop '{m.group(2)} {m.group(3)}'"
        yield "term_drop", src[:s1] + m.group(3) + src[e3:], f"drop '{m.group(1)} {m.group(2)}'"
    for m in re.finditer(r"(?<![\w`'.])([A-Za-z_]\w*)\b(?!\s*\()", "" if re.search(r"\balways", code) else seg):
        name = m.group(1)
        if name in KEYWORDS or name not in widths or name == lhs_name:
            continue
        for other in sorted(widths):
            if other != name and other != lhs_name and widths[other] == widths[name]:
                yield ("signal_substitute", src[:a + m.start(1)] + other + src[a + m.end(1):],
                       f"'{name}' -> '{other}'")
    conns = list(re.finditer(r"\.(\w+)\(\s*([A-Za-z_]\w*)\s*\)", code))
    for i in range(len(conns)):
        for j in range(i + 1, len(conns)):
            x, y = conns[i].group(2), conns[j].group(2)
            if x != y and x in widths and y in widths and widths[x] == widths[y]:
                s = list(src)
                (p, q), (r_, t) = conns[i].span(2), conns[j].span(2)
                new = "".join(s[:p]) + y + "".join(s[q:r_]) + x + "".join(s[t:])
                yield "port_swap", new, f"swap .{conns[i].group(1)}({x}) and .{conns[j].group(1)}({y})"
    q = seg.find("?")
    if q >= 0 and seg.count("?") == 1:
        c = _top_colon(seg, q + 1)
        end = seg.rfind(";")
        if c is not None and end > c:
            x, y = seg[q + 1:c].strip(), seg[c + 1:end].strip()
            if x and y and x != y:
                new = src[:a + q + 1] + f" {y} :" + f" {x}" + src[a + end:]
                yield "ternary_swap", new, "swap the two results of '?:'"
    for m in re.finditer(r"\{\s*([^{},]+?)\s*,\s*([^{},]+?)\s*\}", seg):
        if m.group(1) != m.group(2):
            new = src[:a + m.start(1)] + m.group(2) + src[a + m.end(1):a + m.start(2)] + m.group(1) + \
                src[a + m.end(2):]
            yield "concat_swap", new, f"'{{{m.group(1)}, {m.group(2)}}}' -> '{{{m.group(2)}, {m.group(1)}}}'"
    for m in re.finditer(r"(==|!=)\s*([A-Z][A-Z0-9_]*)\b", code):
        if m.group(2) in states:
            for s2 in states:
                if s2 != m.group(2):
                    yield ("enum_compare", src[:m.start(2)] + s2 + src[m.end(2):],
                           f"compare against {s2} instead of {m.group(2)}")


def _match(code: str, i: int) -> Optional[int]:
    """Index of the bracket that closes the one at ``i``."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = []
    for j in range(i, len(code)):
        ch = code[j]
        if ch in pairs:
            stack.append(pairs[ch])
        elif stack and ch == stack[-1]:
            stack.pop()
            if not stack:
                return j
    return None


def _top_colon(seg: str, start: int) -> Optional[int]:
    depth = 0
    for j in range(start, len(seg)):
        ch = seg[j]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ":" and depth == 0:
            return j
    return None


def _mutants_of(text: str, path: str) -> List[Dict[str, Any]]:
    module = _module(text)
    if not module:
        return []
    lines = text.splitlines(True)
    clean = R.strip(text).splitlines()
    ctx = {"widths": _widths(text), "states": _enum_states(text)}
    resets = _reset_lines(text, module)
    raw: List[Tuple[str, int, str, str]] = []           # operator, line, new text, why
    body = _body_lines(text, module)
    for ln in body:
        src, code = lines[ln - 1], clean[ln - 1]
        for op, new_line, why in _line_mutants(src, code, ctx):
            if new_line != src:
                raw.append((op, ln, "".join(lines[:ln - 1] + [new_line] + lines[ln:]), why))
        st = code.strip()
        if ln not in resets and re.match(r"^(if\s*\([^;]*\)\s*)?[A-Za-z_][\w\[\]]*\s*<=[^;]*;$", st):
            raw.append(("statement_delete", ln, "".join(lines[:ln - 1] + lines[ln:]), f"delete '{st}'"))
    item = re.compile(r"^(\s*)([^:\s][^:]*?:\s*)(\S.*;)\s*$")
    for ln in body:
        nx = ln + 1
        if nx not in body:
            continue
        m1, m2 = item.match(clean[ln - 1]), item.match(clean[nx - 1])
        if not (m1 and m2) or "default" in (m1.group(2) + m2.group(2)) or "?" in clean[ln - 1] + clean[nx - 1]:
            continue
        if re.search(r"\b(if|else|for|assign)\b", m1.group(2) + m2.group(2)):
            continue
        b1, b2 = m1.group(3), m2.group(3)
        if b1 == b2:
            continue
        new = list(lines)
        new[ln - 1] = lines[ln - 1].replace(b1, b2, 1)
        new[nx - 1] = lines[nx - 1].replace(b2, b1, 1)
        raw.append(("case_body_swap", ln, "".join(new), f"swap the bodies of '{m1.group(2).strip()}' and "
                                                         f"'{m2.group(2).strip()}'"))
    out, seen = [], set()
    for op, ln, new, why in raw:
        if new in seen or R._norm(R.strip(new)) == R._norm(R.strip(text)):
            continue
        seen.add(new)
        m = {"mutant_id": "H-" + hashlib.sha256(f"{path}\0{op}\0{ln}\0{new}".encode()).hexdigest()[:10],
             "operator": op, "path": path, "module": module, "line": ln, "why": why,
             "before": lines[ln - 1].rstrip("\n"),
             "after": (new.splitlines()[ln - 1] if op != "statement_delete" else ""), "text": new}
        if catalogue_reaches(m, text) or not _covered(m):
            continue
        out.append(m)
    return out


def _covered(m: Dict[str, Any]) -> bool:
    regs = LO.regions(m["text"], m["path"], m["module"])
    ln = min(m["line"], len(m["text"].splitlines()))
    return any(r["first_line"] <= ln <= r["last_line"] for r in regs)


def catalogue_reaches(m: Dict[str, Any], original: str) -> bool:
    """True when some single catalogue edit, at any region of the mutated module, gives back ``original``."""
    text = m["text"]
    regs = LO.regions(text, m["path"], m["module"])
    states = RP._enum_states(text)
    unreset = sorted({s for r in regs for s in (r.get("unreset") or [])})
    span = R.module_lines(text, m["module"])
    if span:
        regs = regs + [{"region_id": "module", "path": m["path"], "module": m["module"], "kind": "module",
                        "first_line": span[0], "last_line": span[1]}]
    for r in regs:
        if any(e["text"] == original for e in RP.single_edits(r, text, states, unreset)):
            return True
    return False


def mutants(files: Dict[str, str], paths: Sequence[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in sorted(paths):
        if p.endswith(R.HEADER_SUFFIXES):
            continue
        out.extend(_mutants_of(files[p], p))
    out.sort(key=lambda m: (m["path"], m["line"], m["operator"], m["text"]))
    return out


def manifest_entry(m: Dict[str, Any], original: str) -> Dict[str, Any]:
    return {k: m[k] for k in ("mutant_id", "operator", "path", "module", "line", "why", "before", "after")} | {
        "diff": RP.unified(m["path"], original, m["text"]), "mutant_sha256": LO.sha(m["text"]),
        "original_sha256": LO.sha(original)}
