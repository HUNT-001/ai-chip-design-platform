"""Group failures that may share a cause, one rule per level, deterministic.

Each level is its own partition of the failures, so its errors can be
measured on its own.  A failure joins a group only through the fact named;
a failure that lacks the fact stays alone at that level.

    level            joins two failures when                       strength
    exact            same bug signature sha256(type|field|mnemonic)  derived
    normalized       same type and field, and the instruction's
                     unit (the annotated module, else the opcode
                     class from ``OPCODE_CLASS``) is the same       derived or inferred
    module           annotated to the same module                    inferred
    module_family    annotated modules where one instantiates the
                     other, directly                                 inferred
    conditions       same campaign, commit and tool versions         recorded (co-occurrence)

``exact`` is the identity Forge, ava-relate-graph and the graph all use.
The further levels trade precision for recall; ``evaluate`` measures both on
the labelled fixtures.  ``conditions`` groups failures that happened
together; it says nothing about cause and is there to show how much a
co-occurrence grouping over-merges.

No learned model is used.  On the history the graph holds today (a few
labelled failures) there is nothing to train or validate one on; the
deterministic levels are the baseline a model would have to beat.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .. import queries as Q
from .. import schema as S
from ..store import GraphStore

LEVELS = ("exact", "normalized", "module", "module_family", "conditions")

# RV32IM opcode classes, used only when a failure has no module annotation
OPCODE_CLASS = {
    **{m: "alu-arith" for m in "add sub addi lui auipc slt sltu slti sltiu".split()},
    **{m: "alu-logic" for m in "and or xor andi ori xori".split()},
    **{m: "alu-shift" for m in "sll srl sra slli srli srai".split()},
    **{m: "branch" for m in "beq bne blt bge bltu bgeu".split()},
    **{m: "jump" for m in "jal jalr".split()},
    **{m: "load" for m in "lb lh lw lbu lhu".split()},
    **{m: "store" for m in "sb sh sw".split()},
    **{m: "muldiv" for m in "mul mulh mulhsu mulhu div divu rem remu".split()},
    **{m: "csr" for m in "csrrw csrrs csrrc csrrwi csrrsi csrrci".split()},
    **{m: "system" for m in "ecall ebreak mret wfi fence".split()},
}


class _DSU:
    def __init__(self, items: Iterable[str]) -> None:
        self.p = {i: i for i in items}

    def find(self, x: str) -> str:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _info(g: GraphStore, fid: str) -> Dict[str, Any]:
    p = g.nodes[fid]["props"]
    x, _ = Q.execution_of_failure(g, fid)
    xp = g.nodes[x]["props"]
    cid, _, _ = Q.revision_of(g, x)
    mods = g.out(fid, "FAILURE_AFFECTS_MODULE")
    camp = g.out(x, "EXECUTION_IN_CAMPAIGN")
    cfg = g.out(x, "EXECUTION_USES_CONFIGURATION")
    test = g.out(x, "EXECUTION_RUNS_TEST")
    unit = (g.nodes[mods[0]]["props"]["name"] if len(mods) == 1
            else OPCODE_CLASS.get(p.get("mnemonic") or "", "other:" + str(p.get("mnemonic"))))
    return {"failure": fid, "signature": p.get("signature"), "type": p.get("type"),
            "field": p.get("field"), "mnemonic": p.get("mnemonic"), "unit": unit,
            "unit_from": "module annotation" if len(mods) == 1 else "opcode class",
            "modules": mods, "execution": xp.get("id"), "trust": xp.get("trust"),
            "test": g.nodes[test[0]]["props"]["id"] if test else None,
            "campaign": g.nodes[camp[0]]["props"]["id"] if camp else None,
            "commit": g.nodes[cid]["props"]["sha"] if cid else None,
            "config": cfg[0] if cfg else None,
            "tools": ",".join(sorted(f"{g.nodes[t]['props']['name']}={g.nodes[t]['props']['version']}"
                                     for t in g.out(x, "EXECUTION_USES_TOOL")))}


def _key(level: str, i: Dict[str, Any]) -> Optional[str]:
    if level == "exact":
        return i["signature"]
    if level == "normalized":
        return f"{i['type']}|{i['field']}|{i['unit']}"
    if level == "conditions":
        if not (i["campaign"] and i["commit"]):
            return None
        return f"{i['campaign']}|{i['commit'][:12]}|{i['tools']}"
    return None


def cluster(g: GraphStore, fids: Optional[Sequence[str]] = None, level: str = "normalized"
            ) -> Dict[str, Any]:
    """Partition ``fids`` (default: every failure) at one level."""
    if level not in LEVELS:
        raise Q.QueryError(f"level must be one of {LEVELS}")
    fids = sorted(set(fids if fids is not None else g.of_kind("Failure")))
    info = {f: _info(g, f) for f in fids}
    d = _DSU(fids)
    if level in ("exact", "normalized", "conditions"):
        by: Dict[str, List[str]] = {}
        for f in fids:
            k = _key(level, info[f])
            if k is not None:
                by.setdefault(k, []).append(f)
        for k, ms in by.items():
            for m in ms[1:]:
                d.union(ms[0], m)
    else:
        by_mod: Dict[str, List[str]] = {}
        for f in fids:
            for m in info[f]["modules"]:
                by_mod.setdefault(m, []).append(f)
        pairs = [(m, m) for m in by_mod]
        if level == "module_family":
            for m in by_mod:
                for e in g.out_edges(m, "MODULE_DEPENDS_ON_MODULE"):
                    if e["dst"] in by_mod:
                        pairs.append((m, e["dst"]))
        for a, b in pairs:
            ms = by_mod[a] + by_mod[b]
            for x in ms[1:]:
                d.union(ms[0], x)
    groups: Dict[str, List[str]] = {}
    for f in fids:
        groups.setdefault(d.find(f), []).append(f)
    rows = []
    for root, ms in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        rows.append(_describe(g, level, [info[m] for m in ms]))
    return {"query": "cluster_failures", "level": level, "failures": len(fids),
            "clusters": rows, "singletons": sum(1 for r in rows if r["size"] == 1),
            "strength": {"exact": S.DERIVED, "normalized": "derived or inferred",
                         "module": S.INFERRED, "module_family": S.INFERRED,
                         "conditions": S.RECORDED}[level],
            "note": "a cluster is a set of failures that share the level's fact; "
                    "it is a lead for triage, not a finding that they share a cause"}


def _describe(g: GraphStore, level: str, ms: List[Dict[str, Any]]) -> Dict[str, Any]:
    names = sorted({g.nodes[m]["props"]["name"] for i in ms for m in i["modules"]})
    shared = {"exact": ms[0]["signature"],
              "normalized": f"{ms[0]['type']}|{ms[0]['field']}|{ms[0]['unit']}",
              "module": names, "module_family": names,
              "conditions": f"{ms[0]['campaign']} @ {(ms[0]['commit'] or '')[:12]}"}[level]
    return {"size": len(ms), "shared": shared, "failures": [i["failure"] for i in ms],
            "executions": sorted({i["execution"] for i in ms}), "tests": sorted({i["test"] for i in ms}),
            "campaigns": sorted({i["campaign"] for i in ms if i["campaign"]}),
            "signatures": sorted({i["signature"] for i in ms}),
            "recurs_in_campaigns": len({i["campaign"] for i in ms if i["campaign"]}),
            "weak_evidence": sorted({i["execution"] for i in ms
                                     if i["trust"] not in ("VERIFIED", "SUPPORTED", "FAILED")}),
            "unit_from": sorted({i["unit_from"] for i in ms}) if level == "normalized" else None}


def pairwise_scores(pred: Dict[str, Any], truth: Dict[str, str]) -> Dict[str, Any]:
    """Pairwise precision, recall and F1 of one ``cluster`` result against labels
    (failure id -> true group), with the wrong pairs listed."""
    lab = {f: truth[f] for f in truth}
    group = {}
    for i, c in enumerate(pred["clusters"]):
        for f in c["failures"]:
            if f in lab:
                group[f] = i
    fs = sorted(group)
    tp = fp = fn = 0
    fps: List[Tuple[str, str]] = []
    fns: List[Tuple[str, str]] = []
    for a in range(len(fs)):
        for b in range(a + 1, len(fs)):
            x, y = fs[a], fs[b]
            same_p, same_t = group[x] == group[y], lab[x] == lab[y]
            if same_p and same_t:
                tp += 1
            elif same_p:
                fp += 1
                fps.append((x, y))
            elif same_t:
                fn += 1
                fns.append((x, y))
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return {"level": pred["level"], "pairs_true_positive": tp, "pairs_false_positive": fp,
            "pairs_false_negative": fn, "precision": round(p, 3), "recall": round(r, 3),
            "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "false_positive_pairs": fps, "false_negative_pairs": fns}


def related_failures(g: GraphStore, fid: str) -> Dict[str, Any]:
    """The other failures that share each level's fact with ``fid``."""
    Q._need(g, fid, "Failure")
    out = {}
    for level in LEVELS:
        res = cluster(g, None, level)
        for c in res["clusters"]:
            if fid in c["failures"]:
                others = [f for f in c["failures"] if f != fid]
                out[level] = {"failures": others, "shared": c["shared"], "strength": res["strength"],
                              "tests": c["tests"], "campaigns": c["campaigns"]}
    return out
