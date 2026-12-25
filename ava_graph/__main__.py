"""python -m ava_graph <command> ...   (run from the repository root)

  build        build a graph from AVA records, this repository's RTL and git history
  update       add new records (and optionally new commits) to a saved graph
  query        ask one question (the same operations and checks as the service)
  audit        consistency and safety audit of a saved graph
  schema       print the schema (JSON, or Markdown with --markdown)
  serve        run the query service on 127.0.0.1 (tokens from a file)
  token-hash   print the sha256 of a token read from stdin, for the tokens file
  forge-body   write the exact body to POST to Forge for one execution (sends nothing)
  bench        graph-vs-SQL benchmark (see docs/graph/GRAPH_VS_SQL_BENCHMARK.md)
  explain      Markdown explanation of one execution or Forge signature (docs/intel/)
  scenario     build the labelled synthetic regression history (needs git) and save it
  workflow     Day 10: the 16-stage end-to-end workflow on a workspace project
  workspace    Day 10: the local read-only engineering workspace (web view)
  demo         Day 10: set up, tour or clean the reproducible demo workspace

Examples:
  python -m ava_graph build --records runs/ --ibex ../ibex --out graph.json
  python -m ava_graph query --graph graph.json investigate_regression \\
         --args '{"execution_id": "...", "index": 0}'
  python -m ava_graph audit --graph graph.json --records runs/
  python -m ava_graph forge-body --graph graph.json --execution <id> \\
         --report runs/<id>/bug_report.json --out body.json
  python -m ava_graph query --graph graph.json compare_campaigns --args '{"base":"n1","new":"n2"}'
  python -m ava_graph explain --graph graph.json --execution <id>

Exit: 0 success; 2 the audit found errors or the question was refused;
1 bad usage or unreadable input.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
from pathlib import Path
from typing import Any

from . import api, audit, forge, pipeline, schema as S
from .store import GraphStore


def _emit(obj: Any) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, sort_keys=True, default=str) + "\n")


def _markdown_schema() -> str:
    d = S.describe()
    out = [f"Schema `{d['schema']}`. Strengths: " + ", ".join(f"`{s}`" for s in d["strengths"]) + ".",
           "", "## Node kinds", "", "| Kind | Natural key | Meaning |", "|---|---|---|"]
    out += [f"| `{n['kind']}` | {', '.join(n['key'])} | {n['meaning']} |" for n in d["nodes"]]
    out += ["", "## Edge kinds", "", "| Kind | From | To | Strength | Meaning |", "|---|---|---|---|---|"]
    out += [f"| `{e['kind']}` | {e['src']} | {e['dst']} | {e['strength']} | {e['meaning']} |"
            for e in d["edges"]]
    return "\n".join(out) + "\n"


def cmd_build(a) -> int:
    out = pipeline.build([Path(p) for p in a.records], repo=a.repo, ibex=a.ibex,
                         git_range=a.git_range)
    out["graph"].save(Path(a.out))
    _emit(out["report"])
    return 0


def cmd_update(a) -> int:
    g = GraphStore.load(Path(a.graph))
    rep = pipeline.update(g, [Path(p) for p in a.records], repo=a.repo, git_range=a.git_range)
    g.flush_journal(Path(a.graph)) if not a.compact else g.save(Path(a.graph))
    _emit(rep)
    return 0


def cmd_query(a) -> int:
    try:
        raw = a.args
        if raw and raw.startswith("@"):                 # @file: easier than quoting JSON on Windows
            raw = Path(raw[1:]).read_text(encoding="utf-8")
        args = json.loads(raw) if raw else {}
    except ValueError:
        print("--args must be a JSON object", file=sys.stderr)
        return 1
    tok = secrets.token_hex(16)                 # a one-off local token; nothing is exposed
    svc = api.GraphService(GraphStore.load(Path(a.graph)), {api.hash_token(tok): "reader"},
                           rate_per_minute=10**6)
    res = svc.handle(tok, {"op": a.op, "args": args})
    _emit(res)
    return 0 if res["ok"] else 2


def cmd_audit(a) -> int:
    r = audit.audit(GraphStore.load(Path(a.graph)), [Path(p) for p in a.records] or None)
    _emit(r)
    return 0 if r["ok"] else 2


def cmd_schema(a) -> int:
    if a.markdown:
        sys.stdout.write(_markdown_schema())
    else:
        _emit(S.describe())
    return 0


def cmd_token_hash(a) -> int:
    tok = sys.stdin.readline().strip()
    if len(tok) < 16:
        print("use a token of at least 16 characters", file=sys.stderr)
        return 1
    print(api.hash_token(tok))
    return 0


def cmd_serve(a) -> int:
    from wsgiref.simple_server import make_server
    tokens = json.loads(Path(a.tokens).read_text(encoding="utf-8"))
    if a.host not in ("127.0.0.1", "localhost", "::1") and not a.allow_remote:
        print("refusing to listen beyond this machine without --allow-remote "
              "(wsgiref has no TLS; put a TLS proxy in front)", file=sys.stderr)
        return 1
    snap = Path(a.graph)
    svc = api.GraphService(GraphStore.load(snap), tokens, audit_log=Path(a.audit_log),
                           snapshot=snap, ingest_root=a.ingest_root, repo=a.repo,
                           repo_url=pipeline.REPO_URL, rate_per_minute=a.rate, patch_root=a.patch_root,
                           campaign_root=a.campaign_root,
                           campaign_catalog=(json.loads(Path(a.campaign_catalog).read_text(encoding="utf-8"))
                                             if a.campaign_catalog else None))
    print(f"serving {snap} on http://{a.host}:{a.port}/ (audit log {a.audit_log})", file=sys.stderr)
    make_server(a.host, a.port, api.wsgi_app(svc)).serve_forever()
    return 0


def cmd_forge_body(a) -> int:
    g = GraphStore.load(Path(a.graph))
    try:
        ev = forge.forge_event(g, a.execution)
        body = forge.forge_body(ev, Path(a.report).read_bytes())
    except forge.ForgeContractError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    Path(a.out).write_bytes(body)
    _emit({"run": ev["query"]["run"], "trust": ev["trust"], "ci": ev["ci"],
           "ci_note": ev["ci_note"], "report_sha256": ev["body_sha256"],
           "body": str(a.out), "body_bytes": len(body)})
    return 0


def cmd_bench(a) -> int:
    from .bench import run
    return run.main(a.rest)


def cmd_explain(a) -> int:
    from .intel import explain as E
    g = GraphStore.load(Path(a.graph))
    doc = E.explain_signature(g, a.signature) if a.signature else E.explain_execution(g, a.execution)
    if a.json:
        _emit(doc)
    else:
        sys.stdout.write(E.render_markdown(doc))
    return 0


def cmd_scenario(a) -> int:
    from .intel import scenarios as SC
    w = SC.build()
    try:
        w["graph"].save(Path(a.out))
        _emit({"saved": a.out, "stats": w["graph"].stats(),
               "commits": {k: v[:12] for k, v in w["commits"].items()},
               "note": "synthetic fixture history; see docs/intel/DAY_6_VALIDATION_REPORT.md"})
    finally:
        SC.cleanup(w)
    return 0


def cmd_debug(a) -> int:
    from .intel import debug as D
    g = GraphStore.load(Path(a.graph))
    fid = a.failure or g.find("Failure", execution=a.execution, index=0)
    if not fid:
        print("error: no failure for that execution", file=sys.stderr)
        return 1
    doc = D.debug_failure(g, fid)
    if a.json:
        _emit(doc)
    else:
        sys.stdout.write(D.render_markdown(doc))
    return 0


def cmd_patch(a) -> int:
    from .intel import patch as P
    try:
        return _patch(a)
    except P.PatchError as exc:  # a refused step is an answer, not a crash
        print(f"refused: {exc}", file=sys.stderr)
        return 2


def _patch(a) -> int:
    from .intel import debug as D, patch as P, patch_validation as PV
    if a.action == "propose":
        g = GraphStore.load(Path(a.graph))
        fid = a.failure or g.find("Failure", execution=a.execution, index=0)
        _emit(P.propose(g, D.debug_failure(g, fid), Path(a.repo), Path(a.out), actor=a.engineer or "system"))
    elif a.action == "decide":
        _emit({"state": P.transition(Path(a.dir), a.engineer, a.decision, {"via": "cli", "note": a.note})})
    elif a.action == "status":
        rec = P.load(Path(a.dir))
        _emit({"state": rec["state"], "audit_chain": P.verify_log(Path(a.dir) / "audit.jsonl"), "record": rec})
    elif a.action == "validate":
        g = GraphStore.load(Path(a.graph))
        # no runner for a real design in this command: it writes the local handoff and reports PATCH_NOT_TESTED
        _emit(PV.validate(Path(a.dir), Path(a.repo), g, None, None, handoff=PV.handoff_script))
    return 0


def cmd_campaign(a) -> int:
    from .campaign import planner as P, risk as RK, scheduler as S
    try:
        cat = json.loads(Path(a.catalog).read_text(encoding="utf-8")) if a.catalog else None
        cfg = json.loads(a.config_changes) if a.config_changes else None
        if a.action == "risk":
            g = GraphStore.load(Path(a.graph))
            _emit(RK.assess(g, files=a.files or None, commit=a.commit, modules=a.modules or None, config_changes=cfg))
        elif a.action == "plan":
            g = GraphStore.load(Path(a.graph))
            obj = {"kind": a.kind, "files": a.files or [], "config_changes": cfg or {}}
            for k in ("commit", "test", "module", "signature"):
                if getattr(a, k):
                    obj[k] = getattr(a, k)
            doc = P.plan(g, obj, catalog=cat, constraints={"budget_s": a.budget, "max_parallel": a.max_parallel},
                         source_revision=a.commit)
            if a.out:
                cdir = S.create(Path(a.out), doc)
                doc = {"campaign_dir": str(cdir), **doc}
            _emit(doc)
        elif a.action == "approve":
            _emit({"state": S.approve(Path(a.dir), a.engineer or "", allow_external=a.allow_external, note=a.note or "")})
        elif a.action == "cancel":
            _emit({"state": S.cancel(Path(a.dir), a.engineer or "", a.note or "")})
        elif a.action == "status":
            _emit(S.status(Path(a.dir)))
        elif a.action == "run":
            if a.runner != "fixture":
                print("refused: no runner for a real design is available in this environment; the plan lists the "
                      "tests and setups to run locally", file=sys.stderr)
                return 2
            from .campaign import bench as B
            _emit(S.run(Path(a.dir), B.make_runner(Path(a.dir) / "runs", Path(a.repo)), workers=a.max_parallel))
    except (P.PlanError, S.CampaignError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_ops(a) -> int:
    from . import ops
    from .campaign import scheduler as S
    if a.action == "reconcile":
        g = GraphStore.load(Path(a.graph))
        rep = ops.reconcile(Path(a.campaign_root), g, ingest=a.ingest)
        if a.ingest and rep["ingested"]:
            g.save(Path(a.graph))
        _emit(rep)
        return 0 if rep["consistent"] else 1
    if a.action == "backup":
        _emit(ops.backup(Path(a.out), snapshot=Path(a.graph) if a.graph else None,
                         campaign_root=Path(a.campaign_root) if a.campaign_root else None,
                         repo=Path(a.repo) if a.repo else None))
        return 0
    if a.action == "verify-backup":
        rep = ops.verify_package(Path(a.package))
        _emit(rep)
        return 0 if rep["ok"] else 1
    if a.action == "restore":
        _emit(ops.restore(Path(a.package), Path(a.out), a.engineer or "", allow_partial=a.allow_partial))
        return 0
    if a.action == "recover":
        try:
            _emit(S.recover(Path(a.dir), a.engineer or "", stale_after_s=a.stale_after))
        except S.CampaignError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 2
        return 0
    if a.action == "stuck":
        _emit(S.stuck(Path(a.campaign_root)))
        return 0
    return 2


def _wf_out(obj: Any) -> None:
    print(json.dumps(obj, indent=1, sort_keys=True, default=str))


def cmd_workflow(a) -> int:
    from . import workflow as W
    ws = Path(a.workspace)
    try:
        if a.action == "init-demo":
            _wf_out(W.init_demo(ws, seed=a.seed))
        elif a.action == "register":
            _wf_out(W.register(ws, a.project, Path(a.graph), name=a.name or "", data_kind=a.data_kind))
        elif a.action == "change":
            _wf_out(W.change(ws, a.project, a.scenario))
        elif a.action == "start":
            wf = W.start(ws, a.project, a.objective or "", budget_fraction=a.budget_fraction, inject=a.inject or [])
            _wf_out({"workflow_id": wf["workflow_id"], "stages": {s["stage"]: s["status"] for s in wf["stages"]}})
        elif a.action == "approve":
            W.approve(ws, a.project, a.by or "", what=a.what, note=a.note or "")
            _wf_out({"approved": a.what, "by": a.by})
        elif a.action == "run":
            wf = W.run(ws, a.project, until=a.until)
            _wf_out({s["stage"]: s["status"] + (f" ({s.get('reason') or (s.get('error') or {}).get('message')})"
                                                 if s["status"] not in ("completed", "not_started") else "")
                     for s in wf["stages"]})
        elif a.action == "reset":
            W.reset(ws, a.project, a.stage)
            _wf_out({"reset_from": a.stage})
        elif a.action == "accept":
            _wf_out(W.accept(ws, a.project, a.by or ""))
        elif a.action == "show":
            wf = W.load(ws, a.project)
            if a.stage:
                _wf_out(next(s for s in wf["stages"] if s["stage"] == a.stage))
            else:
                _wf_out(wf)
        elif a.action == "view":
            _wf_out(W.view_model(ws, a.project))
        elif a.action == "projects":
            _wf_out(W.projects(ws))
        return 0
    except W.WorkflowError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


def cmd_workspace(a) -> int:
    from wsgiref.simple_server import make_server
    from . import workspace as WS
    if a.host not in ("127.0.0.1", "localhost", "::1") and not a.allow_remote:
        print("refusing to listen beyond this machine without --allow-remote "
              "(wsgiref has no TLS; put a TLS proxy in front)", file=sys.stderr)
        return 1
    tokens = json.loads(Path(a.tokens).read_text(encoding="utf-8"))
    wsp = WS.Workspace(Path(a.workspace), tokens, audit_log=Path(a.audit_log) if a.audit_log else None)
    print(f"workspace {a.workspace} on http://{a.host}:{a.port}/", file=sys.stderr)
    make_server(a.host, a.port, WS.wsgi_app(wsp)).serve_forever()
    return 0


def cmd_demo(a) -> int:
    from . import demo10
    return demo10.main_cli(a)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ava_graph", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("build")
    p.add_argument("--records", nargs="*", default=[], help="directories holding execution_record.json files")
    p.add_argument("--repo", type=Path, default=None, help="this repository (default: the checkout)")
    p.add_argument("--ibex", type=Path, default=None, help="an Ibex clone, for its RTL and the annotation")
    p.add_argument("--git-range", default=None)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("update")
    p.add_argument("--graph", required=True)
    p.add_argument("--records", nargs="*", default=[])
    p.add_argument("--repo", type=Path, default=None)
    p.add_argument("--git-range", default=None)
    p.add_argument("--compact", action="store_true", help="rewrite the snapshot instead of appending")
    p.set_defaults(fn=cmd_update)

    p = sub.add_parser("query")
    p.add_argument("--graph", required=True)
    p.add_argument("op", choices=sorted(k for k, v in api.OPS.items() if v[0] == "reader"))
    p.add_argument("--args", default=None, help="JSON object of arguments, or @file holding one")
    p.set_defaults(fn=cmd_query)

    p = sub.add_parser("audit")
    p.add_argument("--graph", required=True)
    p.add_argument("--records", nargs="*", default=[])
    p.set_defaults(fn=cmd_audit)

    p = sub.add_parser("schema")
    p.add_argument("--markdown", action="store_true")
    p.set_defaults(fn=cmd_schema)

    p = sub.add_parser("token-hash")
    p.set_defaults(fn=cmd_token_hash)

    p = sub.add_parser("serve")
    p.add_argument("--graph", required=True)
    p.add_argument("--tokens", required=True, help='JSON file {"<sha256 of token>": "reader|ingester|admin"}, '
                   'or {"<sha256>": {"role": "admin", "name": "<holder>"}}; only a named token can make decisions')
    p.add_argument("--audit-log", required=True)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--allow-remote", action="store_true")
    p.add_argument("--ingest-root", type=Path, default=None)
    p.add_argument("--repo", type=Path, default=None)
    p.add_argument("--rate", type=int, default=120, help="requests per token per minute")
    p.add_argument("--patch-root", type=Path, default=None, help="directory of patch proposals (Day 7)")
    p.add_argument("--campaign-root", type=Path, default=None, help="directory of campaigns (Day 8)")
    p.add_argument("--campaign-catalog", default=None, help="test catalog JSON for plan_campaign (Day 8)")
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("forge-body", help="write the body to POST to Forge's ava-ingest webtrigger")
    p.add_argument("--graph", required=True)
    p.add_argument("--execution", required=True, help="execution id; also Forge's run id")
    p.add_argument("--report", required=True, help="the execution's sealed bug_report.json")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_forge_body)

    p = sub.add_parser("bench", help="arguments after `bench` go to ava_graph.bench.run")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_bench)

    p = sub.add_parser("explain", help="explain one execution (Forge run id) or one Forge signature")
    p.add_argument("--graph", required=True)
    grp = p.add_mutually_exclusive_group(required=True)
    grp.add_argument("--execution")
    grp.add_argument("--signature")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_explain)

    p = sub.add_parser("scenario", help="build and save the labelled synthetic history")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_scenario)

    p = sub.add_parser("debug", help="the Day 7 nine-step investigation of one failure")
    p.add_argument("--graph", required=True)
    g1 = p.add_mutually_exclusive_group(required=True)
    g1.add_argument("--failure")
    g1.add_argument("--execution")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_debug)

    p = sub.add_parser("patch", help="propose, decide on, inspect or hand off a patch (never pushes)")
    p.add_argument("action", choices=["propose", "decide", "status", "validate"])
    p.add_argument("--graph")
    p.add_argument("--failure")
    p.add_argument("--execution")
    p.add_argument("--repo")
    p.add_argument("--out")
    p.add_argument("--dir")
    p.add_argument("--decision", choices=["approve_validation", "accept", "reject"])
    p.add_argument("--engineer")
    p.add_argument("--note")
    p.set_defaults(fn=cmd_patch)

    p = sub.add_parser("ops", help="Day 9: reconcile records and graph, backup, verify, restore, recover")
    p.add_argument("action", choices=["reconcile", "backup", "verify-backup", "restore", "recover", "stuck"])
    p.add_argument("--graph")
    p.add_argument("--campaign-root")
    p.add_argument("--ingest", action="store_true", help="reconcile: ingest records the graph is missing")
    p.add_argument("--out")
    p.add_argument("--package")
    p.add_argument("--repo")
    p.add_argument("--dir", help="recover: the campaign directory")
    p.add_argument("--engineer")
    p.add_argument("--stale-after", type=float, default=None)
    p.add_argument("--allow-partial", action="store_true")
    p.set_defaults(fn=cmd_ops)

    p = sub.add_parser("campaign", help="Day 8: assess risk, plan, approve, run (fixture only) or inspect a campaign")
    p.add_argument("action", choices=["risk", "plan", "approve", "cancel", "status", "run"])
    p.add_argument("--graph")
    p.add_argument("--files", nargs="*")
    p.add_argument("--modules", nargs="*")
    p.add_argument("--commit")
    p.add_argument("--config-changes", help="JSON object {test: {key: value}}")
    p.add_argument("--kind", default="changed_module")
    p.add_argument("--test")
    p.add_argument("--module")
    p.add_argument("--signature")
    p.add_argument("--catalog", help="test catalog JSON (dependencies, resources, sign-off tests)")
    p.add_argument("--budget", type=float, default=None, help="time budget in seconds of measured cost")
    p.add_argument("--max-parallel", type=int, default=1)
    p.add_argument("--out", help="campaign root: store the plan there as a PLANNED campaign")
    p.add_argument("--dir", help="campaign directory")
    p.add_argument("--engineer")
    p.add_argument("--note")
    p.add_argument("--allow-external", action="store_true")
    p.add_argument("--runner", default="none", choices=["none", "fixture"])
    p.add_argument("--repo", help="tinysoc-c fixture repository (fixture runner only)")
    p.set_defaults(fn=cmd_campaign)

    p = sub.add_parser("workflow", help="Day 10: the end-to-end workflow on a workspace project")
    p.add_argument("action", choices=["init-demo", "register", "change", "start", "approve", "run", "reset",
                                      "accept", "show", "view", "projects"])
    p.add_argument("--workspace", required=True)
    p.add_argument("--project", default="tinysoc-c")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--graph", help="register: an existing graph snapshot")
    p.add_argument("--name")
    p.add_argument("--data-kind", default="project", choices=["project", "synthetic"])
    p.add_argument("--scenario", help="change: one of the controlled demo changes")
    p.add_argument("--objective")
    p.add_argument("--budget-fraction", type=float, default=None)
    p.add_argument("--inject", nargs="*", help="demo failure injection: tamper_record graph_unavailable "
                                               "runner_unavailable analysis_error")
    p.add_argument("--by", help="approve/accept: the engineer's name")
    p.add_argument("--what", default="campaign", choices=["campaign", "patch"])
    p.add_argument("--note")
    p.add_argument("--until")
    p.add_argument("--stage")
    p.set_defaults(fn=cmd_workflow)

    p = sub.add_parser("workspace", help="Day 10: the local read-only engineering workspace")
    p.add_argument("--workspace", required=True)
    p.add_argument("--tokens", required=True, help="JSON {sha256(token): role}, as for serve")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--audit-log", default=None)
    p.add_argument("--allow-remote", action="store_true")
    p.set_defaults(fn=cmd_workspace)

    p = sub.add_parser("demo", help="Day 10: set up, tour or clean the reproducible demo workspace")
    p.add_argument("action", choices=["setup", "tour", "clean"])
    p.add_argument("--workspace", required=True)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--ibex-graph", default=None, help="optional: register the Ibex sample graph as a second project")
    p.add_argument("--out", default=None, help="tour: write the observed outputs here")
    p.set_defaults(fn=cmd_demo)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
