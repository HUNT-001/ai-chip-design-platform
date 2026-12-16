"""The same verification data as conventional relational tables in SQLite.

This is the SQL side of the graph-vs-SQL benchmark.  It is a normal
normalised design, not a graph stored in SQL: one table per entity, a
foreign-key column where a relationship is many-to-one (a failure belongs to
one execution, an execution runs one test at one commit), and a link table
where it is many-to-many (commit parents, commit-file changes, module
instances, evidence use).  Every lookup and join column is indexed.

``load`` reads a ``GraphStore`` (the logical dataset both sides share) and
writes these rows; it reads nothing the graph does not hold, so both sides
answer from the same facts.
"""
from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..store import GraphStore

DDL = """
CREATE TABLE commits   (id TEXT PRIMARY KEY, sha TEXT NOT NULL UNIQUE, committed_utc TEXT);
CREATE TABLE commit_parent (child TEXT NOT NULL, parent TEXT NOT NULL, PRIMARY KEY (child, parent));
CREATE TABLE files     (id TEXT PRIMARY KEY, repo TEXT NOT NULL, path TEXT NOT NULL);
CREATE TABLE commit_file (commit_id TEXT NOT NULL, file TEXT NOT NULL, status TEXT,
                          PRIMARY KEY (commit_id, file));
CREATE TABLE modules   (id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL, file TEXT);
CREATE TABLE module_dep (src TEXT NOT NULL, dst TEXT NOT NULL, strength TEXT NOT NULL,
                         PRIMARY KEY (src, dst));
CREATE TABLE tests     (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE executions (id TEXT PRIMARY KEY, eid TEXT NOT NULL UNIQUE, test TEXT, config TEXT,
                         commit_id TEXT, outcome TEXT, trust TEXT);
CREATE TABLE evidence  (id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE);
CREATE TABLE exec_evidence (exec TEXT NOT NULL, evidence TEXT NOT NULL, direction TEXT NOT NULL,
                            role TEXT, path TEXT, PRIMARY KEY (exec, evidence, direction));
CREATE TABLE evidence_file (evidence TEXT NOT NULL, file TEXT NOT NULL, PRIMARY KEY (evidence, file));
CREATE TABLE failures  (id TEXT PRIMARY KEY, execution TEXT NOT NULL, idx INTEGER NOT NULL,
                        exec TEXT NOT NULL, signature TEXT);
CREATE TABLE failure_module (failure TEXT NOT NULL, module TEXT NOT NULL, PRIMARY KEY (failure, module));
"""

INDEXES = """
CREATE INDEX ix_cp_parent ON commit_parent(parent);
CREATE INDEX ix_cf_file ON commit_file(file);
CREATE INDEX ix_mod_file ON modules(file);
CREATE INDEX ix_mod_name ON modules(name);
CREATE INDEX ix_md_dst ON module_dep(dst);
CREATE INDEX ix_x_test ON executions(test, config);
CREATE INDEX ix_x_commit ON executions(commit_id);
CREATE INDEX ix_xe_evidence ON exec_evidence(evidence);
CREATE INDEX ix_ef_file ON evidence_file(file);
CREATE INDEX ix_f_exec ON failures(exec);
CREATE INDEX ix_f_sig ON failures(signature);
CREATE INDEX ix_f_key ON failures(execution, idx);
CREATE INDEX ix_fm_module ON failure_module(module);
"""


def rows(g: GraphStore) -> Dict[str, List[Tuple]]:
    """The graph's facts as relational rows (what both sides of the benchmark hold)."""
    P = lambda nid: g.nodes[nid]["props"]  # noqa: E731
    one = lambda nid, kind: (g.out(nid, kind) or [None])[0]  # noqa: E731
    out: Dict[str, List[Tuple]] = {k: [] for k in (
        "commits", "commit_parent", "files", "commit_file", "modules", "module_dep", "tests",
        "executions", "evidence", "exec_evidence", "evidence_file", "failures", "failure_module")}
    for c in g.of_kind("Commit"):
        out["commits"].append((c, P(c)["sha"], P(c).get("committed_utc")))
        out["commit_parent"] += [(c, p) for p in g.out(c, "COMMIT_CHILD_OF")]
        out["commit_file"] += [(c, e["dst"], e["props"].get("status"))
                               for e in g.out_edges(c, "COMMIT_MODIFIES_FILE")]
    for f in g.of_kind("SourceFile"):
        out["files"].append((f, P(f)["repo"], P(f)["path"]))
    for m in g.of_kind("Module"):
        out["modules"].append((m, P(m)["name"], P(m)["path"],
                               (g.inn(m, "FILE_CONTAINS_MODULE") or [None])[0]))
        out["module_dep"] += [(m, e["dst"], e["strength"])
                              for e in g.out_edges(m, "MODULE_DEPENDS_ON_MODULE")]
    for t in g.of_kind("Test"):
        out["tests"].append((t, P(t)["id"]))
    for x in g.of_kind("Execution"):
        rv = one(x, "EXECUTION_AT_REVISION")
        out["executions"].append((x, P(x)["id"], one(x, "EXECUTION_RUNS_TEST"),
                                  one(x, "EXECUTION_USES_CONFIGURATION"),
                                  one(rv, "REVISION_OF_COMMIT") if rv else None,
                                  P(x).get("outcome"), P(x).get("trust")))
        for kind, d in (("EXECUTION_READS_EVIDENCE", "reads"), ("EXECUTION_PRODUCES_EVIDENCE", "produces")):
            out["exec_evidence"] += [(x, e["dst"], d, e["props"].get("role"), e["props"].get("path"))
                                     for e in g.out_edges(x, kind)]
    for ev in g.of_kind("Evidence"):
        out["evidence"].append((ev, P(ev)["sha256"]))
        out["evidence_file"] += [(ev, f) for f in g.out(ev, "EVIDENCE_COPY_OF_FILE")]
    for f in g.of_kind("Failure"):
        out["failures"].append((f, P(f)["execution"], P(f)["index"],
                                one(f, "FAILURE_OCCURS_IN_EXECUTION"), P(f).get("signature")))
        out["failure_module"] += [(f, m) for m in g.out(f, "FAILURE_AFFECTS_MODULE")]
    return out


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = OFF")
    return conn


def load(conn: sqlite3.Connection, data: Dict[str, List[Tuple]]) -> None:
    conn.executescript(DDL)
    with conn:
        for table, rs in data.items():
            if rs:
                ph = ",".join("?" * len(rs[0]))
                conn.executemany(f"INSERT OR IGNORE INTO {table} VALUES ({ph})", rs)
    conn.executescript(INDEXES)
    conn.execute("ANALYZE")


# ── the six benchmark questions ─────────────────────────────────────────
def b1_lookup(conn, signature: str) -> List[Tuple[str, int]]:
    return [tuple(r) for r in conn.execute(
        "SELECT execution, idx FROM failures WHERE signature = ? ORDER BY execution, idx",
        (signature,))]


def b2_failure_to_rtl(conn, execution: str, idx: int) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT f.id, c.id, c.sha FROM failures f JOIN executions x ON x.id = f.exec "
        "LEFT JOIN commits c ON c.id = x.commit_id WHERE f.execution = ? AND f.idx = ?",
        (execution, idx)).fetchone()
    if not row:
        return {}
    fid, cid, sha = row
    changed = [tuple(r) for r in conn.execute(
        "SELECT DISTINCT m.path, m.name FROM commit_file cf JOIN modules m ON m.file = cf.file "
        "WHERE cf.commit_id = ? ORDER BY 1, 2", (cid,))]
    annotated = [tuple(r) for r in conn.execute(
        "SELECT m.path, m.name FROM failure_module fm JOIN modules m ON m.id = fm.module "
        "WHERE fm.failure = ? ORDER BY 1, 2", (fid,))]
    return {"commit": sha, "changed_modules": changed, "annotated": annotated}


def b3_correlate(conn, keys: Sequence[Tuple[str, int]], depth: int = 3) -> List[Tuple[str, str, int]]:
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS q_keys (execution TEXT, idx INTEGER)")
    conn.execute("DELETE FROM q_keys")
    conn.executemany("INSERT INTO q_keys VALUES (?, ?)", list(keys))
    sql = """
    WITH RECURSIVE up(f, m, d) AS (
        SELECT fm.failure, fm.module, 0 FROM q_keys k
          JOIN failures f ON f.execution = k.execution AND f.idx = k.idx
          JOIN failure_module fm ON fm.failure = f.id
        UNION
        SELECT up.f, md.src, up.d + 1 FROM up JOIN module_dep md ON md.dst = up.m WHERE up.d < ?
    )
    SELECT m.path, m.name, COUNT(DISTINCT up.f) AS n FROM up JOIN modules m ON m.id = up.m
    GROUP BY up.m HAVING n >= 2 ORDER BY m.path, m.name"""
    return [tuple(r) for r in conn.execute(sql, (depth,))]


def b4_commit_impact(conn, sha: str, depth: int = 3) -> Dict[str, Any]:
    cid = conn.execute("SELECT id FROM commits WHERE sha = ?", (sha,)).fetchone()
    if not cid:
        return {}
    sql_mods = """
    WITH RECURSIVE up(m, d) AS (
        SELECT m.id, 0 FROM commit_file cf JOIN modules m ON m.file = cf.file WHERE cf.commit_id = ?
        UNION
        SELECT md.src, up.d + 1 FROM up JOIN module_dep md ON md.dst = up.m WHERE up.d < ?
    )
    SELECT DISTINCT m FROM up"""
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS q_mods (m TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM q_mods")
    conn.execute(f"INSERT INTO q_mods {sql_mods}", (cid[0], depth))
    mods = [tuple(r) for r in conn.execute(
        "SELECT m.path, m.name FROM q_mods q JOIN modules m ON m.id = q.m ORDER BY 1, 2")]
    failed = [r[0] for r in conn.execute(
        "SELECT DISTINCT t.name FROM q_mods q JOIN failure_module fm ON fm.module = q.m "
        "JOIN failures f ON f.id = fm.failure JOIN executions x ON x.id = f.exec "
        "JOIN tests t ON t.id = x.test ORDER BY 1")]
    read = [r[0] for r in conn.execute(
        "SELECT DISTINCT t.name FROM commit_file cf JOIN evidence_file ef ON ef.file = cf.file "
        "JOIN exec_evidence xe ON xe.evidence = ef.evidence AND xe.direction = 'reads' "
        "JOIN executions x ON x.id = xe.exec JOIN tests t ON t.id = x.test "
        "WHERE cf.commit_id = ? ORDER BY 1", (cid[0],))]
    return {"modules": mods, "tests_failed": failed, "tests_read": read}


_ANC = """
WITH RECURSIVE anc(c) AS (SELECT ? UNION SELECT cp.parent FROM anc JOIN commit_parent cp ON cp.child = anc.c)
"""


def b5_regression(conn, execution: str, idx: int) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT x.id, x.test, x.config, x.commit_id FROM failures f JOIN executions x ON x.id = f.exec "
        "WHERE f.execution = ? AND f.idx = ?", (execution, idx)).fetchone()
    if not row or not row[3]:
        return {}
    xf, test, cfg, cf = row
    base = conn.execute(
        _ANC + "SELECT x.eid, x.commit_id FROM executions x JOIN anc ON anc.c = x.commit_id "
               "JOIN commits c ON c.id = x.commit_id "
               "WHERE x.test = ? AND x.config IS ? AND x.outcome != 'fail' AND x.commit_id != ? "
               "ORDER BY c.committed_utc DESC, x.eid DESC LIMIT 1", (cf, test, cfg, cf)).fetchone()
    if not base:
        return {"baseline": None, "commits": []}
    sql = """
    WITH RECURSIVE af(c) AS (SELECT ? UNION SELECT cp.parent FROM af JOIN commit_parent cp ON cp.child = af.c),
                   ab(c) AS (SELECT ? UNION SELECT cp.parent FROM ab JOIN commit_parent cp ON cp.child = ab.c)
    SELECT DISTINCT c.sha FROM af JOIN commits c ON c.id = af.c
      JOIN commit_file cf ON cf.commit_id = af.c
      JOIN evidence_file ef ON ef.file = cf.file
      JOIN exec_evidence xe ON xe.evidence = ef.evidence AND xe.exec = ?
           AND xe.direction = 'reads' AND xe.role = 'source'
    WHERE af.c NOT IN (SELECT c FROM ab) ORDER BY 1"""
    shas = [r[0] for r in conn.execute(sql, (cf, base[1], xf))]
    return {"baseline": base[0], "commits": shas}


def b6_evidence_trace(conn, eid: str) -> Dict[str, Any]:
    x = conn.execute("SELECT id FROM executions WHERE eid = ?", (eid,)).fetchone()
    if not x:
        return {}
    n = conn.execute("SELECT COUNT(DISTINCT evidence) FROM exec_evidence WHERE exec = ?",
                     (x[0],)).fetchone()[0]
    others = conn.execute(
        "SELECT DISTINCT o.eid, t.name FROM exec_evidence a JOIN exec_evidence b ON b.evidence = a.evidence "
        "JOIN executions o ON o.id = b.exec LEFT JOIN tests t ON t.id = o.test "
        "WHERE a.exec = ? AND b.exec != ?", (x[0], x[0])).fetchall()
    return {"evidence": n, "executions": sorted({r[0] for r in others}),
            "tests": sorted({r[1] for r in others if r[1] is not None})}


QUERIES = {"b1_lookup": b1_lookup, "b2_failure_to_rtl": b2_failure_to_rtl,
           "b3_correlate": b3_correlate, "b4_commit_impact": b4_commit_impact,
           "b5_regression": b5_regression, "b6_evidence_trace": b6_evidence_trace}


def storage_bytes(conn: sqlite3.Connection, path: str) -> int:
    """Write the in-memory database to ``path`` and return its size."""
    import os
    dst = sqlite3.connect(path)
    conn.backup(dst)
    dst.close()
    return os.path.getsize(path)
