"""SYNTHETIC verification graphs for the graph-vs-SQL benchmark.

Nothing here is a measurement or a record of a real run.  The generator makes
schema-valid graphs whose *shape* follows the real sample (a commit history
with merges, HDL files with module hierarchies, tests run at many commits,
shared inputs, failures with repeating signatures), at sizes the real data
does not reach yet.  Every node it makes carries ``synthetic: true`` and the
repository is ``synthetic://ava-graph-bench``, so a synthetic graph can never
be mistaken for, or merged into, a real one.

The same seed always gives the same graph.
"""
from __future__ import annotations

import hashlib
import json
import random
from typing import Any, Dict, List

from .. import schema as S
from ..store import GraphStore

REPO = "synthetic://ava-graph-bench"
SYN = {"synthetic": True}


def _h(*parts: Any) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


def sizes_for(n_exec: int) -> Dict[str, int]:
    return {"executions": n_exec, "commits": max(60, n_exec // 4), "hdl_files": max(40, n_exec // 25),
            "other_files": max(40, n_exec // 25), "tests": max(20, n_exec // 20),
            "configs_per_test": 2, "signatures": max(10, n_exec // 40)}


def make(n_exec: int, seed: int = 4) -> GraphStore:
    rnd = random.Random(seed)
    n = sizes_for(n_exec)
    g = GraphStore()
    rid, _ = g.upsert_node("Repository", {"url": REPO}, SYN)

    # files and modules: each HDL file defines one or two modules; a module
    # instantiates up to three modules defined in earlier files (a DAG)
    files, py_files, modules = [], [], []
    for i in range(n["hdl_files"]):
        path = f"rtl/blk{i // 10}/m{i}.sv"
        fid, _ = g.upsert_node("SourceFile", {"repo": REPO, "path": path}, {**SYN, "hdl": True})
        g.upsert_edge("FILE_IN_REPOSITORY", fid, rid, strength=S.RECORDED, provenance=[f"file:{path}"])
        files.append(fid)
        for j in range(1 + (i % 2)):
            mid, _ = g.upsert_node("Module", {"repo": REPO, "path": path, "name": f"m{i}_{j}"}, SYN)
            g.upsert_edge("FILE_CONTAINS_MODULE", fid, mid, strength=S.RECORDED,
                          provenance=[f"file:{path}@{_h(path)}"])
            for dst in rnd.sample(modules, min(len(modules), rnd.randint(0, 3))):
                g.upsert_edge("MODULE_DEPENDS_ON_MODULE", mid, dst, strength=S.RECORDED,
                              provenance=[f"file:{path}@{_h(path)}"])
            modules.append(mid)
    for i in range(n["other_files"]):
        path = f"tools/t{i}.py"
        fid, _ = g.upsert_node("SourceFile", {"repo": REPO, "path": path}, SYN)
        g.upsert_edge("FILE_IN_REPOSITORY", fid, rid, strength=S.RECORDED, provenance=[f"file:{path}"])
        py_files.append(fid)
    all_files = files + py_files

    # commits: a chain with a merge every tenth commit
    commits: List[str] = []
    version: Dict[str, int] = {f: 0 for f in py_files}          # content version of each tool file
    versions_at: List[Dict[str, int]] = []
    for i in range(n["commits"]):
        sha = _h("commit", seed, i)[:40]
        cid, _ = g.upsert_node("Commit", {"sha": sha},
                               {**SYN, "committed_at": f"synthetic-{i:06d}", "committed_utc": f"synthetic-{i:06d}",
                                "subject": f"synthetic commit {i}"})
        g.upsert_edge("COMMIT_IN_REPOSITORY", cid, rid, strength=S.RECORDED, provenance=[f"git:{sha}"])
        if commits:
            g.upsert_edge("COMMIT_CHILD_OF", cid, commits[-1], strength=S.RECORDED, provenance=[f"git:{sha}"])
            if i % 10 == 0 and i >= 6:
                g.upsert_edge("COMMIT_CHILD_OF", cid, commits[-6], strength=S.RECORDED,
                              provenance=[f"git:{sha}"])
        for f in rnd.sample(all_files, rnd.randint(1, 5)):
            g.upsert_edge("COMMIT_MODIFIES_FILE", cid, f, strength=S.RECORDED,
                          provenance=[f"git:{sha}"], props={"status": "M"})
            if f in version:
                version[f] += 1
        commits.append(cid)
        versions_at.append(dict(version))

    # tests, configurations, executions
    camp, _ = g.upsert_node("Campaign", {"id": "synthetic"}, SYN)
    tests, cfgs = [], {}
    for t in range(n["tests"]):
        tid, _ = g.upsert_node("Test", {"id": f"syn:t{t}"}, SYN)
        g.upsert_edge("CAMPAIGN_CONTAINS_TEST", camp, tid, strength=S.RECORDED, provenance=["derived:synthetic"])
        tests.append(tid)
        cfgs[tid] = []
        for c in range(n["configs_per_test"]):
            cfg = json.dumps({"test": t, "variant": c}, sort_keys=True)
            kid, _ = g.upsert_node("Configuration", {"sha256": _h(cfg)}, {**SYN, "config": cfg})
            cfgs[tid].append(kid)
    tool_of_test = {t: rnd.choice(py_files) for t in tests}
    sig_ids = []
    for s_ in range(n["signatures"]):
        bid, _ = g.upsert_node("Bug", {"signature": _h("sig", s_)[:12]}, SYN)
        sig_ids.append(bid)
    hdl_modules = modules

    for x in range(n_exec):
        eid = f"syn-{seed}-{x:07d}"
        digest = _h("rec", eid)
        prov = [f"record:{eid}@{digest}"]
        ci = min(len(commits) - 1, int(len(commits) * (rnd.random() ** 0.5)))
        cid = commits[ci]
        tid = rnd.choice(tests)
        kid = rnd.choice(cfgs[tid])
        failed = rnd.random() < 0.3
        xid, _ = g.upsert_node("Execution", {"id": eid},
                               {**SYN, "outcome": "fail" if failed else "pass", "record_digest": digest,
                                "trust": "FAILED" if failed else "SUPPORTED"})
        sha = g.nodes[cid]["props"]["sha"]
        rv, _ = g.upsert_node("Revision", {"repo": REPO, "commit": sha, "dirty": False}, SYN)
        g.upsert_edge("REVISION_OF_COMMIT", rv, cid, strength=S.RECORDED, provenance=prov)
        g.upsert_edge("EXECUTION_AT_REVISION", xid, rv, strength=S.RECORDED, provenance=prov)
        g.upsert_edge("EXECUTION_RUNS_TEST", xid, tid, strength=S.RECORDED, provenance=prov)
        g.upsert_edge("EXECUTION_IN_CAMPAIGN", xid, camp, strength=S.RECORDED, provenance=prov)
        g.upsert_edge("EXECUTION_USES_CONFIGURATION", xid, kid, strength=S.RECORDED, provenance=prov)
        # two inputs shared by every run of the test and configuration
        for k in range(2):
            ev, _ = g.upsert_node("Evidence", {"sha256": _h("in", kid, k)}, SYN)
            g.upsert_edge("EXECUTION_READS_EVIDENCE", xid, ev, strength=S.RECORDED, provenance=prov,
                          props={"role": "input", "path": f"in{k}.bin"})
        # the tool source the test runs, at its version for this commit
        tf = tool_of_test[tid]
        path = g.nodes[tf]["props"]["path"]
        ev, new = g.upsert_node("Evidence", {"sha256": _h("src", tf, versions_at[ci][tf])}, SYN)
        g.upsert_edge("EXECUTION_READS_EVIDENCE", xid, ev, strength=S.RECORDED, provenance=prov,
                      props={"role": "source", "path": f"_src/{path}"})
        g.upsert_edge("EVIDENCE_COPY_OF_FILE", ev, tf, strength=S.DERIVED, provenance=[f"git:{sha}"])
        out, _ = g.upsert_node("Evidence", {"sha256": _h("out", eid)}, SYN)
        g.upsert_edge("EXECUTION_PRODUCES_EVIDENCE", xid, out, strength=S.RECORDED, provenance=prov,
                      props={"role": "output", "path": "result.json"})
        # the assessment the record's trust comes from, as ingestion makes it
        asid, _ = g.upsert_node("Assessment", {"execution": eid, "record_digest": digest},
                                {**SYN, "overall": "FAILED" if failed else "SUPPORTED"})
        dprov = [f"derived:ava_evidence.trust.assess@{digest}"]
        g.upsert_edge("ASSESSMENT_OF_EXECUTION", asid, xid, strength=S.DERIVED, provenance=dprov)
        for e in (out, ev):
            g.upsert_edge("EVIDENCE_SUPPORTS_ASSESSMENT", e, asid, strength=S.DERIVED, provenance=dprov)
        if failed:
            for k in range(rnd.randint(1, 3)):
                bid = rnd.choice(sig_ids)
                fid, _ = g.upsert_node("Failure", {"execution": eid, "index": k},
                                       {**SYN, "signature": g.nodes[bid]["props"]["signature"],
                                        "type": "REGMISMATCH"})
                g.upsert_edge("FAILURE_OCCURS_IN_EXECUTION", fid, xid, strength=S.RECORDED, provenance=prov)
                g.upsert_edge("FAILURE_REPORTED_IN_EVIDENCE", fid, out, strength=S.RECORDED, provenance=prov)
                g.upsert_edge("BUG_ASSOCIATED_WITH_FAILURE", bid, fid, strength=S.DERIVED, provenance=prov)
                g.upsert_edge("COMMIT_PRECEDES_FAILURE", cid, fid, strength=S.RECORDED, provenance=prov)
                if rnd.random() < 0.6:
                    g.upsert_edge("FAILURE_AFFECTS_MODULE", fid, rnd.choice(hdl_modules),
                                  strength=S.INFERRED, provenance=["annotation:synthetic@1"])
    g._journal = []
    return g
