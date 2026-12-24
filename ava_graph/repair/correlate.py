"""Which triaged failures may share one defect, and how each one relates to earlier revisions.

    c = correlate(failures, history=[{"revision": sha, "results": [...]}, ...])   # oldest first

Pairwise relations (each pair gets exactly one, with the rule that decided it):

``EXACT_DUPLICATE``        same stage, RTL digest, configuration, seed, tools and failure signatures:
                           the same observation made twice (a rerun)
``STRONGLY_CORRELATED``    the same RTL bytes and a shared failing input: the same operation and
                           operands, a counterexample whose operation is one the simulation saw fail,
                           or the same file and line reported by the tools
``POTENTIALLY_RELATED``    both point at the design and share a declared module or an objective, but
                           no failing input; a shared module is a place to look, not a common cause
``UNRELATED``              different categories, or no declared module or objective in common
``INSUFFICIENT_EVIDENCE``  either failure is UNKNOWN or INCONCLUSIVE

Groups are the connected sets under EXACT_DUPLICATE and STRONGLY_CORRELATED
only.  Each group lists its members' failure ids; the triage records
themselves are never merged, edited or dropped.

Regression status per failure, from the results of the same stage at earlier
revisions (``history``):

``PRESENT_IN_BASELINE``    the same stage failed at the baseline with the same signatures
``REAPPEARED``             it failed earlier, passed after, and fails again
``CONFIRMED_REGRESSION``   the baseline passed on strong evidence, only the RTL bytes differ (same tools,
                           configuration and seed), and the failure was observed twice at the failing setup
``REGRESSION_CANDIDATE``   the baseline passed and the RTL differs, but the failure was seen once or
                           something else differs too: a temporal correlation, not a confirmed regression
``TOOLCHAIN_ASSOCIATED``   the RTL bytes are the same and the tool versions differ
``SEED_DEPENDENT``         the same RTL, tools and configuration passed with another seed
``INTERMITTENT``           the same setup, seed included, passed and failed
``VERIFICATION_INPUTS_CHANGED``  the same RTL bytes, but other files the test reads (testbench,
                           reference model, harness) changed since the passing baseline
``NO_BASELINE``            no earlier result of this stage
"""
from __future__ import annotations

from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = "ava-failure-correlation/1.0"
RELATIONS = ("EXACT_DUPLICATE", "STRONGLY_CORRELATED", "POTENTIALLY_RELATED", "UNRELATED", "INSUFFICIENT_EVIDENCE")
STRONG_TRUST = {"SUPPORTED", "VERIFIED", "FAILED"}


def _tools(f: Dict[str, Any]) -> Tuple:
    return tuple(sorted((t.get("name"), t.get("version")) for t in f.get("tools") or []))


def _inputs(f: Dict[str, Any]) -> set:
    return {(m["op"], m["a"], m["b"]) for m in (f.get("normalized_evidence") or {}).get("mismatches") or []}


def ops(f: Dict[str, Any]) -> set:
    ne = f.get("normalized_evidence") or {}
    out = {m["op"] for m in ne.get("mismatches") or []}
    cx = ne.get("counterexample") or {}
    if cx.get("op") is not None:
        v = str(cx["op"])
        try:
            out.add(int(v, 16) if len(v) == 8 else int(v))   # formal traces print 8 hex digits
        except ValueError:
            pass
    return out


def _locs(f: Dict[str, Any]) -> set:
    return {(x["path"], x["line"]) for x in (f.get("normalized_evidence") or {}).get("tool_locations") or []}


def _declared(f: Dict[str, Any]) -> set:
    return {m for m, b in (f.get("modules") or {}).items() if b != "inferred"}


def relation(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    def out(rel: str, why: str, strength: str) -> Dict[str, Any]:
        return {"a": a["failure_id"], "b": b["failure_id"], "relation": rel, "rule": why, "strength": strength}

    if {a["category"], b["category"]} & {"UNKNOWN", "INCONCLUSIVE"}:
        return out("INSUFFICIENT_EVIDENCE", f"categories {a['category']} / {b['category']}", "derived")
    same_rtl = bool(a.get("design_digest")) and a.get("design_digest") == b.get("design_digest")
    if (a["stage"] == b["stage"] and same_rtl and a.get("config_digest") == b.get("config_digest")
            and a.get("seed") == b.get("seed") and _tools(a) == _tools(b)
            and sorted(a.get("failure_signatures") or []) == sorted(b.get("failure_signatures") or [])
            and a.get("subcategory") == b.get("subcategory")):
        return out("EXACT_DUPLICATE", "same stage, RTL digest, configuration, seed, tools and signatures", "derived")
    if a["category"] != b["category"]:
        return out("UNRELATED", f"different categories {a['category']} / {b['category']}", "derived")
    if a["category"] == "INFRASTRUCTURE":
        shared = _locs(a) & _locs(b)
        if shared and a.get("subcategory") == b.get("subcategory"):
            return out("STRONGLY_CORRELATED", f"same tool-reported location {sorted(shared)[0]}", "derived")
        if a.get("subcategory") == b.get("subcategory") and a.get("error_class") == b.get("error_class"):
            return out("POTENTIALLY_RELATED", f"same error class {a.get('error_class')}", "inferred")
        return out("UNRELATED", "different infrastructure classes", "derived")
    if same_rtl:
        shared_in = _inputs(a) & _inputs(b)
        if shared_in:
            return out("STRONGLY_CORRELATED", f"same failing input on the same RTL: op/a/b {sorted(shared_in)[0]}",
                       "inferred")
        oa, ob = ops(a), ops(b)
        if oa and ob and (oa & ob) and (_declared(a) & _declared(b)):
            return out("STRONGLY_CORRELATED", f"failing operation(s) {sorted(oa & ob)} on module(s) "
                       f"{sorted(_declared(a) & _declared(b))}, same RTL bytes", "inferred")
        shared_loc = _locs(a) & _locs(b)
        if shared_loc:
            return out("STRONGLY_CORRELATED", f"same tool-reported location {sorted(shared_loc)[0]}", "derived")
    mods = _declared(a) & _declared(b)
    objs = set(a.get("objectives") or []) & set(b.get("objectives") or [])
    if mods or objs:
        return out("POTENTIALLY_RELATED", f"shared declared module(s) {sorted(mods)} / objective(s) {sorted(objs)}; "
                   "no shared failing input", "inferred")
    return out("UNRELATED", "no declared module, objective or failing input in common", "derived")


def _groups(ids: List[str], rels: List[Dict[str, Any]]) -> List[List[str]]:
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for r in rels:
        if r["relation"] in ("EXACT_DUPLICATE", "STRONGLY_CORRELATED"):
            parent[find(r["a"])] = find(r["b"])
    out: Dict[str, List[str]] = {}
    for i in ids:
        out.setdefault(find(i), []).append(i)
    return sorted((sorted(v) for v in out.values()), key=lambda g: g[0])


def _same(a: Dict[str, Any], b: Dict[str, Any], *keys: str) -> bool:
    return all(a.get(k) == b.get(k) for k in keys)


def regression(f: Dict[str, Any], history: List[Dict[str, Any]], duplicates: int) -> Dict[str, Any]:
    """``duplicates``: how many other failures are EXACT_DUPLICATE of this one (reproductions)."""
    seq = []
    for h in history or []:
        for r in h.get("results") or []:
            if r.get("stage") == f["stage"] and r.get("classification") in ("PASS", "FAIL"):
                seq.append({**r, "_rev": h.get("revision"), "_trust": ((h.get("voe") or {}).get(r.get("execution_id")) or {}).get("overall")})
    if not seq:
        return {"status": "NO_BASELINE", "detail": "no earlier verdict of this stage"}
    last = seq[-1]
    sigs = sorted(f.get("failure_signatures") or [])
    tools_eq = tuple(sorted((t.get("name"), t.get("version")) for t in last.get("tools") or [])) == _tools(f)
    rtl_eq = last.get("design_digest") == f.get("design_digest")
    cfg_eq = (last.get("config_sha256") or last.get("config_digest")) in (f.get("config_digest"), None)
    seed_eq = last.get("seed") == f.get("seed")
    diffs = [k for k, eq in (("rtl", rtl_eq), ("tools", tools_eq), ("config", cfg_eq), ("seed", seed_eq)) if not eq]
    base = {"baseline_revision": last.get("_rev"), "baseline_execution": last.get("execution_id"),
            "differences": diffs}
    if last["classification"] == "FAIL":
        earlier_pass = any(r["classification"] == "PASS" for r in seq[:-1])
        same = not sigs or sorted(last.get("failure_signatures") or []) == sigs
        return {**base, "status": "PRESENT_IN_BASELINE", "detail": "the stage already failed at the baseline"
                + ("" if same else " (with other failure signatures)")
                + ("; it passed at some earlier revision" if earlier_pass else "")}
    fails_before = [r for r in seq[:-1] if r["classification"] == "FAIL" and
                    (not sigs or set(r.get("failure_signatures") or []) & set(sigs))]
    if fails_before:
        return {**base, "status": "REAPPEARED", "detail": f"failed at {fails_before[-1].get('_rev', '')[:12]}, "
                "passed at the baseline, fails again"}
    if not rtl_eq and tools_eq and cfg_eq and seed_eq:
        strong = last.get("_trust") in STRONG_TRUST
        if strong and duplicates >= 1:
            return {**base, "status": "CONFIRMED_REGRESSION", "detail": "baseline pass on strong evidence, only "
                    "the RTL bytes differ, and the failure was observed again at the failing setup"}
        return {**base, "status": "REGRESSION_CANDIDATE", "detail": "only the RTL bytes differ from the passing "
                "baseline, but the failure has not been reproduced yet"
                + ("" if strong else f"; the baseline pass is not strong evidence (VOE {last.get('_trust')})")}
    fs, bs = f.get("source_hashes") or {}, last.get("source_hashes") or {}
    other_changed = sorted(p for p in set(fs) | set(bs) if fs.get(p) != bs.get(p)) if fs and bs else []
    if rtl_eq and other_changed:
        return {**base, "status": "VERIFICATION_INPUTS_CHANGED", "detail": "same RTL bytes; files the test reads "
                f"besides the RTL changed: {other_changed[:4]}", "changed_inputs": other_changed}
    if rtl_eq and not tools_eq:
        return {**base, "status": "TOOLCHAIN_ASSOCIATED", "detail": "same RTL bytes, different tool versions"}
    if rtl_eq and tools_eq and cfg_eq and not seed_eq:
        return {**base, "status": "SEED_DEPENDENT", "detail": "same RTL, tools and configuration passed with seed "
                f"{last.get('seed')}"}
    if rtl_eq and tools_eq and cfg_eq and seed_eq:
        return {**base, "status": "INTERMITTENT", "detail": "the identical setup passed before"}
    return {**base, "status": "REGRESSION_CANDIDATE", "detail": f"baseline passed; differences {diffs}: "
            "temporal correlation only"}


def correlate(failures: List[Dict[str, Any]], history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    rels = [relation(a, b) for a, b in combinations(failures, 2)]
    groups = _groups([f["failure_id"] for f in failures], rels)
    dup = {f["failure_id"]: 0 for f in failures}
    for r in rels:
        if r["relation"] == "EXACT_DUPLICATE":
            dup[r["a"]] += 1
            dup[r["b"]] += 1
    reg = {f["failure_id"]: regression(f, history or [], dup[f["failure_id"]]) for f in failures}
    by = {f["failure_id"]: f for f in failures}
    return {"schema": SCHEMA, "relations": rels, "regression": reg,
            "groups": [{"group_id": "G-" + g[0][2:], "members": g,
                        "categories": sorted({by[i]["category"] for i in g}),
                        "stages": sorted({by[i]["stage"] for i in g}),
                        "modules": sorted({m for i in g for m in _declared(by[i])})} for g in groups],
            "counts": {k: sum(1 for r in rels if r["relation"] == k) for k in RELATIONS}}
