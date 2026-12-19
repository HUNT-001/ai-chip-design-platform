"""An in-memory property graph with adjacency indexes, persisted as JSON.

Writes are idempotent upserts keyed by the schema's stable ids, so ingesting
the same record twice changes nothing, and a new record touches only the
nodes and edges it names (no rebuild).  Every write is checked against the
schema: an unknown kind, a wrong direction, an edge to a node that does not
exist or an edge without provenance is refused.

Persistence is a snapshot (``save``) plus an append-only journal of the
writes made since (``flush_journal``); ``load`` replays both.  Both files are
plain JSON with sorted keys, so two stores built from the same inputs in the
same order serialise to the same bytes.
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Set, Tuple

from . import schema as S

MAX_STR = 4096
MAX_LIST = 256
PROP_KEY = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


class GraphError(ValueError):
    """A write the store refused."""


def clean_value(v: Any, where: str) -> Any:
    """Properties are JSON scalars or short lists of scalars.  Untrusted text is
    kept as data, capped in length, never interpreted."""
    if v is None or isinstance(v, (bool, int, float)):
        if isinstance(v, float) and v != v:          # NaN does not round-trip
            raise GraphError(f"{where}: NaN")
        return v
    if isinstance(v, str):
        return v if len(v) <= MAX_STR else v[:MAX_STR] + "...[truncated]"
    if isinstance(v, (list, tuple)):
        if len(v) > MAX_LIST:
            v = list(v)[:MAX_LIST]
        return [clean_value(x, where) for x in v if not isinstance(x, (list, tuple, dict))]
    raise GraphError(f"{where}: unsupported property type {type(v).__name__}")


def clean_props(props: Dict[str, Any], where: str) -> Dict[str, Any]:
    out = {}
    for k, v in props.items():
        if not isinstance(k, str) or not PROP_KEY.match(k):
            raise GraphError(f"{where}: bad property name {k!r}")
        out[k] = clean_value(v, f"{where}.{k}")
    return out


class GraphStore:
    def __init__(self) -> None:
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: Dict[str, Dict[str, Any]] = {}
        self._out: Dict[str, Dict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        self._in: Dict[str, Dict[str, Set[str]]] = defaultdict(lambda: defaultdict(set))
        self._by_kind: Dict[str, Set[str]] = defaultdict(set)
        self._journal: List[Dict[str, Any]] = []
        self.revision = 0                 # bumps on every write that changed something
        self.load_warnings: List[str] = []  # what load() had to skip (a torn journal tail)

    # ── writes ──────────────────────────────────────────────────────────
    def upsert_node(self, kind: str, key: Dict[str, Any], props: Optional[Dict[str, Any]] = None
                    ) -> Tuple[str, bool]:
        """Create or update a node; returns (id, changed)."""
        all_props = dict(props or {})
        all_props.update(key)
        S.check_node(kind, all_props)
        nid = S.node_id(kind, key)
        all_props = clean_props(all_props, nid)
        cur = self.nodes.get(nid)
        if cur is None:
            self.nodes[nid] = {"kind": kind, "props": all_props}
            self._by_kind[kind].add(nid)
            changed = True
        else:
            for k in S.NODE_KINDS[kind].key:
                if cur["props"].get(k) != all_props.get(k):      # pragma: no cover - hash collision
                    raise GraphError(f"{nid}: key property {k} differs from the stored node")
            merged = dict(cur["props"])
            merged.update(all_props)
            changed = merged != cur["props"]
            cur["props"] = merged
        if changed:
            self.revision += 1
            self._journal.append({"op": "node", "kind": kind, "key": key, "props": props or {}})
        return nid, changed

    def upsert_edge(self, kind: str, src: str, dst: str, *, strength: str,
                    provenance: Iterable[str], props: Optional[Dict[str, Any]] = None
                    ) -> Tuple[str, bool]:
        prov = sorted(set(provenance))
        S.check_edge(kind, src, dst, strength, prov)
        for end in (src, dst):
            if end not in self.nodes:
                raise GraphError(f"{kind}: endpoint {end} does not exist")
        eid = S.edge_id(kind, src, dst)
        p = clean_props(dict(props or {}), eid)
        cur = self.edges.get(eid)
        if cur is None:
            self.edges[eid] = {"kind": kind, "src": src, "dst": dst, "strength": strength,
                               "provenance": prov, "props": p}
            self._out[src][kind].add(eid)
            self._in[dst][kind].add(eid)
            changed = True
        else:
            new_prov = sorted(set(cur["provenance"]) | set(prov))
            # the edge is as strong as its strongest source
            new_strength = min((cur["strength"], strength), key=lambda s: S._RANK[s])
            merged = dict(cur["props"])
            merged.update(p)
            changed = (new_prov != cur["provenance"] or new_strength != cur["strength"]
                       or merged != cur["props"])
            cur.update(provenance=new_prov, strength=new_strength, props=merged)
        if changed:
            self.revision += 1
            self._journal.append({"op": "edge", "kind": kind, "src": src, "dst": dst,
                                  "strength": strength, "provenance": prov, "props": props or {}})
        return eid, changed

    def remove_edges_from(self, src: str, kind: str, provenance_prefix: str) -> int:
        """Drop the provenance ``provenance_prefix*`` from ``src``'s ``kind`` edges,
        and the edges left with none.  Used when a source is re-read (a file's
        new text replaces its old module list).  Returns edges removed."""
        removed = 0
        for eid in list(self._out.get(src, {}).get(kind, ())):
            e = self.edges[eid]
            keep = [p for p in e["provenance"] if not p.startswith(provenance_prefix)]
            if keep == e["provenance"]:
                continue
            if keep:
                e["provenance"] = keep
            else:
                self._drop_edge(eid)
                removed += 1
            self.revision += 1
            self._journal.append({"op": "unlink", "src": src, "kind": kind,
                                  "prefix": provenance_prefix})
        return removed

    def _drop_edge(self, eid: str) -> None:
        e = self.edges.pop(eid)
        self._out[e["src"]][e["kind"]].discard(eid)
        self._in[e["dst"]][e["kind"]].discard(eid)

    # ── reads ───────────────────────────────────────────────────────────
    def node(self, nid: str) -> Optional[Dict[str, Any]]:
        return self.nodes.get(nid)

    def find(self, kind: str, **key: Any) -> Optional[str]:
        nid = S.node_id(kind, key)
        return nid if nid in self.nodes else None

    def of_kind(self, kind: str) -> Set[str]:
        return self._by_kind.get(kind, set())

    def out_edges(self, nid: str, kind: Optional[str] = None) -> Iterator[Dict[str, Any]]:
        kinds = self._out.get(nid, {})
        for k in ([kind] if kind else sorted(kinds)):
            for eid in sorted(kinds.get(k, ())):
                yield self.edges[eid]

    def in_edges(self, nid: str, kind: Optional[str] = None) -> Iterator[Dict[str, Any]]:
        kinds = self._in.get(nid, {})
        for k in ([kind] if kind else sorted(kinds)):
            for eid in sorted(kinds.get(k, ())):
                yield self.edges[eid]

    def out(self, nid: str, kind: str) -> List[str]:
        return sorted(self.edges[e]["dst"] for e in self._out.get(nid, {}).get(kind, ()))

    def inn(self, nid: str, kind: str) -> List[str]:
        return sorted(self.edges[e]["src"] for e in self._in.get(nid, {}).get(kind, ()))

    def edge(self, kind: str, src: str, dst: str) -> Optional[Dict[str, Any]]:
        return self.edges.get(S.edge_id(kind, src, dst))

    def stats(self) -> Dict[str, Any]:
        nk: Dict[str, int] = defaultdict(int)
        for n in self.nodes.values():
            nk[n["kind"]] += 1
        ek: Dict[str, int] = defaultdict(int)
        for e in self.edges.values():
            ek[e["kind"]] += 1
        return {"nodes": len(self.nodes), "edges": len(self.edges),
                "node_kinds": dict(sorted(nk.items())), "edge_kinds": dict(sorted(ek.items()))}

    # ── persistence ─────────────────────────────────────────────────────
    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": S.SCHEMA_VERSION,
            "nodes": [{"id": k, **self.nodes[k]} for k in sorted(self.nodes)],
            "edges": [{"id": k, **self.edges[k]} for k in sorted(self.edges)],
        }

    def save(self, path: Path) -> None:
        """Write a snapshot and start a fresh journal next to it."""
        path = Path(path)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        jp = journal_path(path)
        if jp.exists():
            jp.unlink()
        self._journal = []

    def flush_journal(self, path: Path) -> int:
        """Append the writes made since the last save or flush; returns how many."""
        if not self._journal:
            return 0
        with open(journal_path(Path(path)), "a", encoding="utf-8", newline="\n") as fh:
            for op in self._journal:
                fh.write(json.dumps(op, sort_keys=True, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        n = len(self._journal)
        self._journal = []
        return n

    @classmethod
    def from_dict(cls, doc: Dict[str, Any], where: str = "snapshot") -> "GraphStore":
        """Rebuild a graph from ``to_dict`` output, re-checking every node and edge."""
        g = cls()
        if doc.get("schema") != S.SCHEMA_VERSION:
            raise GraphError(f"{where}: schema {doc.get('schema')!r}, expected {S.SCHEMA_VERSION}")
        for n in doc["nodes"]:
            if n.get("kind") not in S.NODE_KINDS:
                raise GraphError(f"{where}: unknown node kind {n.get('kind')!r}")
            key = {k: n["props"].get(k) for k in S.NODE_KINDS[n["kind"]].key}
            nid, _ = g.upsert_node(n["kind"], key, n["props"])
            if nid != n["id"]:
                raise GraphError(f"{where}: node {n['id']} does not match its key")
        for e in doc["edges"]:
            eid, _ = g.upsert_edge(e["kind"], e["src"], e["dst"], strength=e["strength"],
                                   provenance=e["provenance"], props=e.get("props"))
            if e.get("id") not in (None, eid):
                raise GraphError(f"{where}: edge {e['id']} does not match its ends")
        g._journal = []
        return g

    @classmethod
    def load(cls, path: Path) -> "GraphStore":
        path = Path(path)
        if path.exists():
            g = cls.from_dict(json.loads(path.read_text(encoding="utf-8")), str(path))
        else:
            g = cls()
        jp = journal_path(path)
        warnings: List[str] = []
        if jp.exists():
            text = jp.read_text(encoding="utf-8")
            lines = text.split("\n")
            for i, line in enumerate(lines):
                if not line.strip():
                    continue
                try:
                    op = json.loads(line)
                except ValueError:
                    if i == len(lines) - 1:  # no newline after it: a crash during the last append
                        warnings.append(f"{jp.name}: torn last entry ({len(line)} bytes) skipped; "
                                        f"re-ingest or reconcile to restore it")
                        break
                    raise GraphError(f"{jp.name}: entry {i + 1} is not valid JSON; the journal is "
                                     f"damaged, not just cut short")
                g.apply(op)
        g._journal = []
        g.load_warnings = warnings
        return g

    def apply(self, op: Dict[str, Any]) -> None:
        if op["op"] == "node":
            self.upsert_node(op["kind"], op["key"], op.get("props"))
        elif op["op"] == "edge":
            self.upsert_edge(op["kind"], op["src"], op["dst"], strength=op["strength"],
                             provenance=op["provenance"], props=op.get("props"))
        elif op["op"] == "unlink":
            self.remove_edges_from(op["src"], op["kind"], op["prefix"])
        else:
            raise GraphError(f"unknown journal op {op.get('op')!r}")


def journal_path(snapshot: Path) -> Path:
    return snapshot.with_name(snapshot.name + ".journal")
