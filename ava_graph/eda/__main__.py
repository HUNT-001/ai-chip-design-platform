"""python -m ava_graph.eda <command>

    tools                                       descriptors of every stage kind, with the versions found here
    executions CDIR --repo DIR                  normalized executions of a campaign (writes CDIR/executions.json)
    fusesoc-spec --repo DIR --core-root REL --vlnv VLNV --target T --tool verilator|icarus --work DIR
                 --template SPEC --out SPEC      resolve a FuseSoC core and write a campaign spec from it
    ingest CDIR --repo DIR --graph SNAP         campaign ingestion plus lifecycle and counterexample links
    trace --graph SNAP (--execution ID | --result ID)

Output is json.dumps on stdout; messages go to stderr.  Exit status: 0 done,
1 a check refused something (a result, a mapping), 2 usage or input error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ava_evidence import manifest as M

from ..store import GraphStore
from . import contract as C
from . import executions as X
from . import fusesoc as F
from . import graph as EG


def _out(obj) -> None:
    print(json.dumps(obj, indent=1, sort_keys=True, default=str))


def fusesoc_spec(repo: Path, core_root: str, vlnv: str, target: str, tool: str, work: Path,
                 template: dict) -> dict:
    """Resolve the core, then put the resolved top, sources and defines into every build stage
    of ``template`` whose kind matches ``tool``.  The resolution record goes in the spec's
    ``provenance`` so the campaign keeps what configured it."""
    rec, edam = F.resolve(repo, core_root, vlnv, target, tool, work)
    if edam is None:
        raise F.FuseSocError(f"fusesoc did not resolve the core: {(rec.get('execution') or {}).get('error') or 'exit ' + str((rec.get('execution') or {}).get('exit_status'))}")
    args = F.stage_args(F.load_edam(edam), edam.parent, repo)
    kind = {"verilator": "verilator_build", "icarus": "icarus_build"}[tool]
    spec = json.loads(json.dumps(template))
    hit = 0
    for s in spec["stages"]:
        if s["kind"] == kind:
            s["args"] = {**(s.get("args") or {}), "top": args["top"], "sources": args["sources"],
                         "defines": {**args["defines"], **((s.get("args") or {}).get("defines") or {})}}
            hit += 1
    if not hit:
        raise F.FuseSocError(f"the template has no {kind} stage")
    spec["design"]["sources"] = [p for p in args["sources"]]
    spec["provenance"] = {"configured_by": F.ADAPTER, "fusesoc_record": rec["execution_id"],
                          "fusesoc_record_digest": rec["record_digest"],
                          "edam_sha256": M.sha256_file(edam), "map": args["map"]}
    (Path(work) / "fusesoc_record.json").write_bytes(M.dumps(rec))
    return spec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ava_graph.eda")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tools")
    p = sub.add_parser("executions"); p.add_argument("cdir"); p.add_argument("--repo", required=True)
    p = sub.add_parser("fusesoc-spec")
    for k in ("--repo", "--core-root", "--vlnv", "--target", "--tool", "--work", "--template", "--out"):
        p.add_argument(k, required=True)
    p = sub.add_parser("ingest"); p.add_argument("cdir"); p.add_argument("--repo", required=True)
    p.add_argument("--graph", required=True)
    p = sub.add_parser("trace"); p.add_argument("--graph", required=True)
    g1 = p.add_mutually_exclusive_group(required=True)
    g1.add_argument("--execution"); g1.add_argument("--result")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "tools":
            _out({"descriptors": C.descriptors(),
                  "discovered": {k: C.discover(k) for k in sorted(d["kind"] for d in C.descriptors())},
                  "fusesoc": F.probe()})
            return 0
        if a.cmd == "executions":
            doc = X.campaign_executions(Path(a.cdir), Path(a.repo))
            X.write(Path(a.cdir), doc)
            _out({"campaign_id": doc["campaign_id"], "accepted": len(doc["executions"]),
                  "refused": doc["refused"],
                  "executions": [{k: n.get(k) for k in ("stage", "execution_id", "lifecycle", "result",
                                                       "error_class")} for n in doc["executions"]]})
            return 1 if doc["refused"] else 0
        if a.cmd == "fusesoc-spec":
            tmpl = json.loads(Path(a.template).read_text(encoding="utf-8"))
            spec = fusesoc_spec(Path(a.repo), a.core_root, a.vlnv, a.target, a.tool, Path(a.work), tmpl)
            Path(a.out).write_text(json.dumps(spec, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            _out(spec["provenance"])
            return 0
        if a.cmd == "ingest":
            gp = Path(a.graph)
            g = GraphStore.load(gp) if gp.exists() else GraphStore()
            res = X.ingest(g, Path(a.cdir), Path(a.repo))
            g.save(gp)
            _out(res)
            return 1 if res["refused"] else 0
        if a.cmd == "trace":
            g = GraphStore.load(Path(a.graph))
            res = EG.trace_execution(g, a.execution) if a.execution else EG.trace_failure(g, a.result)
            if res is None:
                print("not in the graph", file=sys.stderr)
                return 2
            _out(res)
            return 0
    except (F.FuseSocError, C.ContractError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
