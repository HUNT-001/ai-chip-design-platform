"""Day 10: the end-to-end workflow, the engineering workspace and the demo workspace.

Everything runs on the synthetic ``tinysoc-c`` design (``ava_graph/campaign/bench.py``):
the design, simulator and faults are synthetic; the runs are real processes with
sealed records.  Failure injection is a workflow option that edits a fixture run's
output or reports a component as missing; nothing malicious is executed.
"""
import io
import json
import shutil
from pathlib import Path

import pytest

from ava_graph import api
from ava_graph import workflow as W
from ava_graph import workspace as WS

PID = "tinysoc-c"
ENG = "engineer:test"


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    """One initialised demo project; tests copy it so they never share state."""
    ws = tmp_path_factory.mktemp("day10-base")
    W.init_demo(ws, seed=7, pid=PID)
    return ws


def clone(base: Path, tmp: Path, pid: str = PID) -> Path:
    ws = tmp / "ws"
    shutil.copytree(base, ws)
    pdir = ws / "projects" / PID
    proj = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
    proj["repo_path"] = str(pdir / "work" / "repo")
    (pdir / "project.json").write_text(json.dumps(proj), encoding="utf-8")
    if pid != PID:
        (ws / "projects" / PID).rename(ws / "projects" / pid)
        proj["project_id"] = pid
        proj["repo_path"] = str(ws / "projects" / pid / "work" / "repo")
        (ws / "projects" / pid / "project.json").write_text(json.dumps(proj), encoding="utf-8")
    return ws


def statuses(wf):
    return {s["stage"]: s["status"] for s in wf["stages"]}


def run_through(ws, objective="verify the change", inject=None, patch=True):
    W.start(ws, PID, objective, inject=inject or [])
    wf = W.run(ws, PID)
    if W._stage(wf, "approval")["status"] == "awaiting_approval":
        W.approve(ws, PID, ENG)
        wf = W.run(ws, PID)
    if patch and W._stage(wf, "patch_validate")["status"] == "awaiting_approval":
        W.approve(ws, PID, ENG, what="patch")
        wf = W.run(ws, PID)
    return wf


# --- the workflow ------------------------------------------------------------------------------

def test_every_stage_completes_on_a_controlled_regression(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    wf = run_through(ws)
    st = statuses(wf)
    assert set(st.values()) == {"completed"}, st
    reg = W._stage(wf, "regression")["summary"]
    assert [r["test"] for r in reg["regressions"]] == ["t-and"]
    assert reg["regressions"][0]["repo_files_changed"] == ["rtl/alu_and.sv"]
    rc = W._stage(wf, "root_cause")["summary"]["investigations"][0]
    assert rc["kind"] == "commit" and rc["files"] == ["rtl/alu_and.sv"]
    assert rc["tier"] != "confirmed"  # not reproduced in isolation: never called confirmed
    pv = W._stage(wf, "patch_validate")["summary"]
    assert pv["status"] == "VALIDATED_IN_AVAILABLE_ENVIRONMENT"
    assert pv["hardware_executed"] is False and pv["repository_refs_unchanged"] is True
    assert pv["new_failures"] == []
    assert {c["status"] for c in pv["comparisons"] if c["test"] == "t-and"} == {"fixed"}


def test_the_campaign_waits_for_a_named_engineer(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    W.start(ws, PID, "verify")
    wf = W.run(ws, PID)
    st = statuses(wf)
    assert st["approval"] == "awaiting_approval" and st["execute"] == "not_started"
    cdir = W.project_dir(ws, PID) / wf["data"]["campaign_dir"]
    assert list((cdir / "records").iterdir()) == []
    with pytest.raises(W.WorkflowError):
        W.approve(ws, PID, "   ")
    with pytest.raises(W.WorkflowError):  # nothing waits for a patch approval yet
        W.approve(ws, PID, ENG, what="patch")


def test_a_tampered_record_is_rejected_and_kept_out_of_the_graph(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    wf = run_through(ws, inject=["tamper_record"], patch=False)
    ev = W._stage(wf, "evidence")
    assert ev["status"] == "partial" and len(ev["summary"]["rejected"]) == 1
    assert ev["summary"]["trust_states"].get("INVALID") == 1
    g = W._stage(wf, "graph")["summary"]
    assert g["excluded_invalid"] == 1
    from ava_graph.store import GraphStore
    gs = GraphStore.load(W.project_dir(ws, PID) / "graph.json")
    assert gs.find("Execution", id=ev["summary"]["rejected"][0]) is None


def test_a_missing_runner_blocks_everything_after_it(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    wf = run_through(ws, inject=["runner_unavailable"])
    st = statuses(wf)
    assert st["execute"] == "unavailable"
    assert W._stage(wf, "execute")["error"]["error_class"] == "component_unavailable"
    for later in ("provenance", "evidence", "graph", "regression", "root_cause", "recommend",
                  "patch_propose", "patch_validate"):
        assert st[later] == "blocked", later
    assert st["workspace"] == "completed"  # the workspace still publishes the blockers


def test_an_analysis_failure_is_classified_and_does_not_fake_later_stages(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    wf = run_through(ws, inject=["analysis_error"])
    st = statuses(wf)
    assert st["regression"] == "failed"
    assert W._stage(wf, "regression")["error"]["error_class"] == "analysis_failure"
    assert st["root_cause"] == st["patch_propose"] == st["patch_validate"] == "blocked"
    assert st["recommend"] == "completed"  # it depends on the graph, not on regression


def test_an_unreadable_graph_fails_risk_as_component_unavailable(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    W.start(ws, PID, "verify", inject=["graph_unavailable"])
    wf = W.run(ws, PID)
    assert W._stage(wf, "risk")["status"] == "failed"
    assert W._stage(wf, "risk")["error"]["error_class"] == "component_unavailable"
    assert W._stage(wf, "plan")["status"] == "blocked"


def test_no_change_blocks_risk_with_a_reason(base, tmp_path):
    ws = clone(base, tmp_path)
    W.start(ws, PID, "verify")
    wf = W.run(ws, PID)
    assert W._stage(wf, "risk")["status"] == "blocked"
    assert "no change" in W._stage(wf, "risk")["reason"]


def test_a_missing_project_and_an_empty_objective_are_blockers(base, tmp_path):
    ws = clone(base, tmp_path)
    wf = W.start(ws, "no-such-project", "verify")
    assert wf["stages"][0]["status"] == "blocked"
    W.change(ws, PID, "alu_and")
    W.start(ws, PID, "")
    wf = W.run(ws, PID)
    assert W._stage(wf, "objective")["status"] == "blocked"
    assert W._stage(wf, "risk")["status"] == "blocked"


def test_a_registered_graph_without_a_repository_stops_at_revision(base, tmp_path):
    ws = clone(base, tmp_path)
    W.register(ws, "graph-only", W.project_dir(ws, PID) / "graph.json", name="graph only")
    W.start(ws, "graph-only", "look")
    wf = W.run(ws, "graph-only")
    st = statuses(wf)
    assert st["revision"] == "blocked" and "no repository" in W._stage(wf, "revision")["reason"]
    assert st["execute"] == "blocked"


def test_ground_truth_labels_are_never_read(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    shutil.rmtree(W.project_dir(ws, PID) / "labels")
    wf = run_through(ws, patch=False)
    assert statuses(wf)["regression"] == "completed"
    assert [r["test"] for r in W._stage(wf, "regression")["summary"]["regressions"]] == ["t-and"]
    src = Path(W.__file__).read_text(encoding="utf-8")
    reads = [ln for ln in src.splitlines() if "labels" in ln and ("_read_json" in ln or "read_text" in ln)]
    assert reads == [] or all("lab.exists()" in ln for ln in reads)


def test_two_workflows_on_the_same_change_get_separate_campaigns_and_reports(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "decode")
    W.start(ws, PID, "plan A")
    a = W.run(ws, PID, until="plan")
    W.start(ws, PID, "plan B", budget_fraction=0.3)
    b = W.run(ws, PID, until="plan")
    assert a["data"]["campaign_dir"] != b["data"]["campaign_dir"]
    budget = W._stage(b, "plan")["summary"]["budget"]
    assert budget["over_budget"] is True
    assert budget["if_cut_to_budget"]["would_leave_unrun"]  # named, not applied
    assert len(W._stage(b, "plan")["summary"]["selected"]) == len(W._stage(a, "plan")["summary"]["selected"])
    ids = [w["workflow_id"] for w in W.workflows(ws, PID)]
    assert set(ids) == {a["workflow_id"], b["workflow_id"]}
    va = W.view_model(ws, PID, workflow_id=a["workflow_id"])
    assert va["plan"]["campaign_id"] != W.view_model(ws, PID, workflow_id=b["workflow_id"])["plan"]["campaign_id"]


def test_reset_reruns_later_stages(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    wf = run_through(ws, inject=["analysis_error"], patch=False)
    assert W._stage(wf, "regression")["status"] == "failed"
    W.reset(ws, PID, "regression")  # also clears the injection
    wf = W.run(ws, PID)
    assert W._stage(wf, "regression")["status"] == "completed"
    assert W._stage(wf, "patch_validate")["status"] == "awaiting_approval"


def test_view_model_shows_missing_as_none_not_zero(base, tmp_path):
    ws = clone(base, tmp_path)
    v = W.view_model(ws, PID)
    assert v["workflow"] is None and v["campaign"] is None and v["patch"] is None
    for k in ("risk", "plan", "provenance", "evidence", "regressions", "recommendations", "investigations"):
        assert v[k] is None, k
    assert v["project"]["data_kind"] == "synthetic"
    with pytest.raises(W.WorkflowError):
        W.view_model(ws, PID, workflow_id="WF-../../etc")


def test_bad_project_ids_and_injections_are_refused(base, tmp_path):
    ws = clone(base, tmp_path)
    for bad in ("../x", "", "a/b", "x" * 70):
        with pytest.raises(W.WorkflowError):
            W.project_dir(ws, bad)
    with pytest.raises(W.WorkflowError):
        W.start(ws, PID, "x", inject=["rm -rf"])
    with pytest.raises(W.WorkflowError):
        W.change(ws, PID, "no-such-scenario")


def test_clean_refuses_a_directory_that_is_not_a_workspace(tmp_path):
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(W.WorkflowError):
        W.clean(tmp_path)
    (tmp_path / "projects").mkdir()
    with pytest.raises(W.WorkflowError):  # still holds keep.txt
        W.clean(tmp_path)
    assert (tmp_path / "keep.txt").exists()


def test_clean_removes_read_only_files_as_windows_requires(tmp_path, monkeypatch):
    """Windows refuses to delete a read-only file (git object files are read-only); clean must cope."""
    import os
    import stat
    ws = tmp_path / "w"
    obj = ws / "projects" / "p" / "work" / "repo" / ".git" / "objects" / "03"
    obj.mkdir(parents=True)
    f = obj / "fd2785"
    f.write_bytes(b"x")
    os.chmod(f, stat.S_IREAD)
    real_unlink = os.unlink

    def windows_unlink(path, *a, **kw):  # the Windows rule: no write bit, no delete
        st = os.stat(path, dir_fd=kw.get("dir_fd"), follow_symlinks=False)
        if not st.st_mode & stat.S_IWUSR:
            raise PermissionError(13, "Access is denied", str(path))
        return real_unlink(path, *a, **kw)
    monkeypatch.setattr(os, "unlink", windows_unlink)
    W.clean(ws)
    assert not ws.exists()


# --- the workspace (HTTP) ----------------------------------------------------------------------

TOKEN = "t" * 24


def call(app, method, path, body=None, token=TOKEN):
    raw = json.dumps(body).encode() if body is not None else b""
    env = {"REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(raw)),
           "wsgi.input": io.BytesIO(raw), "REMOTE_ADDR": "127.0.0.1"}
    if token:
        env["HTTP_AUTHORIZATION"] = "Bearer " + token
    out = {}

    def start(status, headers):
        out["status"], out["headers"] = int(status.split()[0]), dict(headers)
    data = b"".join(app(env, start))
    return out["status"], out["headers"], data


@pytest.fixture
def app(base, tmp_path):
    ws = clone(base, tmp_path)
    W.change(ws, PID, "alu_and")
    run_through(ws, patch=False)
    return WS.wsgi_app(WS.Workspace(ws, {api.hash_token(TOKEN): "reader"}))


def test_workspace_needs_a_token(app):
    code, _, data = call(app, "POST", "/api/workspace", {"op": "projects"}, token=None)
    assert code == 401 and json.loads(data)["error"]["code"] == "unauthorized"
    code, _, _ = call(app, "POST", "/api/workspace", {"op": "projects"}, token="wrong-token-wrong-token")
    assert code == 401


def test_workspace_graph_forwarding_authenticates_before_anything_else(app):
    for body in ({"project": PID, "op": "save"}, {"project": "nope", "op": "stats"}, {"op": "stats"}):
        code, _, data = call(app, "POST", "/api/graph", body, token=None)
        assert code == 401 and json.loads(data)["request_id"].startswith("req-")


def test_workspace_serves_the_view_from_backend_data(app):
    code, _, data = call(app, "POST", "/api/workspace", {"op": "view", "args": {"project": PID}})
    v = json.loads(data)["result"]
    assert code == 200 and v["project"]["data_kind"] == "synthetic"
    assert v["campaign"]["state"] == "COMPLETED" and v["regressions"][0]["test"] == "t-and"
    assert v["patch"]["state"] == "PROPOSED"
    code, _, data = call(app, "POST", "/api/workspace", {"op": "health"})
    assert json.loads(data)["result"]["status"] == "ok"


def test_workspace_refuses_bad_ids_writes_and_unknown_ops(app):
    for args in ({"project": "../../etc"}, {"project": 7}, {}):
        code, _, _ = call(app, "POST", "/api/workspace", {"op": "view", "args": args})
        assert code == 400
    code, _, _ = call(app, "POST", "/api/workspace", {"op": "view", "args": {"project": "nope"}})
    assert code == 404
    code, _, _ = call(app, "POST", "/api/workspace", {"op": "run"})
    assert code == 400
    for op in ("save", "campaign_decision", "patch_decision", "ingest_execution"):
        code, _, data = call(app, "POST", "/api/graph", {"project": PID, "op": op})
        assert code == 403, op
    code, _, data = call(app, "POST", "/api/graph", {"project": PID, "op": "stats"})
    assert code == 200 and json.loads(data)["ok"]


def test_workspace_static_files_carry_security_headers(app):
    code, headers, data = call(app, "GET", "/", token=None)
    assert code == 200 and b"AVA engineering workspace" in data
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["X-Frame-Options"] == "DENY"
    code, _, _ = call(app, "GET", "/../workflow.py", token=None)
    assert code == 404


def test_workspace_ui_never_writes_data_as_html():
    js = (Path(WS.__file__).parent / "web" / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js
    html = (Path(WS.__file__).parent / "web" / "index.html").read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html  # no external assets


def test_demo_setup_stores_only_a_token_hash(tmp_path, capsys):
    from ava_graph.__main__ import main
    assert main(["demo", "setup", "--workspace", str(tmp_path / "w"), "--seed", "7"]) == 0
    out = json.loads(capsys.readouterr().out)
    tokens = json.loads((tmp_path / "w" / "tokens.json").read_text(encoding="utf-8"))
    assert list(tokens.values()) == ["reader"]
    assert out["reader_token"] not in json.dumps(tokens)
    assert {p["project_id"] for p in out["projects"]} == {"tinysoc-c", "tinysoc-c-faults"}
    assert main(["demo", "clean", "--workspace", str(tmp_path / "w")]) == 0
    assert not (tmp_path / "w").exists()


# --- the CLI subcommands (python -m ava_graph workflow | workspace | demo) ---------------------

def test_cli_workflow_runs_stops_at_approval_and_refuses_bad_input(base, tmp_path, capsys):
    from ava_graph.__main__ import main
    ws = str(clone(base, tmp_path))
    assert main(["workflow", "projects", "--workspace", ws]) == 0
    assert json.loads(capsys.readouterr().out)[0]["project_id"] == PID
    assert main(["workflow", "change", "--workspace", ws, "--scenario", "alu_and"]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == ["rtl/alu_and.sv"]
    assert main(["workflow", "start", "--workspace", ws, "--objective", "cli"]) == 0
    capsys.readouterr()
    assert main(["workflow", "run", "--workspace", ws]) == 0
    assert json.loads(capsys.readouterr().out)["approval"].startswith("awaiting_approval")
    assert main(["workflow", "approve", "--workspace", ws, "--by", ENG]) == 0
    capsys.readouterr()
    assert main(["workflow", "run", "--workspace", ws, "--until", "evidence"]) == 0
    capsys.readouterr()
    assert main(["workflow", "show", "--workspace", ws, "--stage", "evidence"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "completed"
    assert main(["workflow", "approve", "--workspace", ws, "--what", "patch", "--by", ENG]) == 2  # nothing waits
    assert main(["workflow", "change", "--workspace", ws, "--scenario", "nope"]) == 2
    assert main(["workflow", "start", "--workspace", ws, "--project", "../x", "--objective", "x"]) == 2


def test_cli_workspace_refuses_to_listen_beyond_this_machine(tmp_path, capsys):
    from ava_graph.__main__ import main
    tokens = tmp_path / "t.json"
    tokens.write_text("{}", encoding="utf-8")
    assert main(["workspace", "--workspace", str(tmp_path), "--tokens", str(tokens), "--host", "0.0.0.0"]) == 1
    assert "allow-remote" in capsys.readouterr().err


def test_cli_demo_clean_refuses_a_non_workspace(tmp_path, capsys):
    from ava_graph.__main__ import main
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    assert main(["demo", "clean", "--workspace", str(tmp_path)]) == 2
    assert (tmp_path / "keep.txt").exists()
