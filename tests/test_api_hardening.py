"""The API against a hostile caller and a hostile repository.

Five things, each probed through `GraphService.handle` or the WSGI adapters:

* **roles**: every operation that needs `ingester` or `admin` refuses a lower role,
  checked over the whole `api.OPS` table, so a new op is held to it the day it lands;
* **project isolation**: the workspace resolves a project only from its own projects
  directory, and only forwards reader operations;
* **path traversal**: a path argument cannot name a file outside the repository, either
  with `..` or through a symlink inside an allowed directory;
* **oversized and malformed bodies**: a bad length, a body that is not JSON (or not UTF-8),
  JSON nested past the limit, and a request that is not an object are all refused with a
  4xx and never reach an operation;
* **git inside an untrusted repository**: a repository's own `.git/config` can name commands
  that git runs by itself (`core.fsmonitor` on `git status`, a `filter.<x>.clean` driver on
  any status of a changed file, `diff.<x>.textconv`, and so on). A read-only API request
  must not run them. The service refuses to run git in such a repository and says why.
"""

import io
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ava_graph import api
from ava_graph.store import GraphStore

ROOT = Path(__file__).resolve().parents[1]
TOK = {api.hash_token("r"): "reader", api.hash_token("i"): "ingester", api.hash_token("a"): "admin"}


# ── roles ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("op", sorted(n for n, (need, _, _) in api.OPS.items() if need != "reader"))
def test_every_privileged_op_refuses_a_lower_role(op, tmp_path):
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6)
    need = api.OPS[op][0]
    for tok, role in (("r", "reader"), ("i", "ingester")):
        if api.ROLES[role] >= api.ROLES[need]:
            continue
        r = svc.handle(tok, {"op": op, "args": {}})
        assert not r["ok"] and r["error"]["code"] == "forbidden", (op, role, r)


def test_an_unknown_or_missing_token_is_refused_before_anything_else():
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6)
    for tok in (None, "", "nope", "x" * 600):
        r = svc.handle(tok, {"op": "stats"})
        assert not r["ok"] and r["error"]["code"] == "unauthorized"


# ── workspace project isolation ──────────────────────────────────────────────

def test_the_workspace_resolves_projects_only_inside_its_own_directory(tmp_path):
    from ava_graph import workspace as WSP
    ws = tmp_path / "ws"
    (ws / "projects").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    GraphStore().save(tmp_path / "outside" / "graph.json")
    wsp = WSP.Workspace(ws, TOK)
    for pid in ("../outside", "..", "/tmp", "a/../../outside", "x\x00y"):
        r = wsp.handle_graph("r", {"project": pid, "op": "stats"}, 10)
        assert not r["ok"] and r["status"] in (400, 404), (pid, r)
    r = wsp.handle_graph("a", {"project": "p", "op": "save"}, 10)
    assert not r["ok"] and r["status"] == 403, "the workspace forwards only reader operations"


# ── path traversal ───────────────────────────────────────────────────────────

def _repo(tmp_path):
    repo = tmp_path / "repo"
    for d in ("phase15", "phase18"):
        shutil.copytree(ROOT / d, repo / d, ignore=shutil.ignore_patterns("__pycache__"))
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, env=env)
    return repo


def _outside_copy(tmp_path, name):
    """A file outside the repository that would parse as the input it is passed as."""
    out = tmp_path / "outside"
    out.mkdir(exist_ok=True)
    data = json.loads((ROOT / "phase18" / name).read_text(encoding="utf-8"))
    data["description"] = "OUTSIDE-THE-REPOSITORY"
    (out / name).write_text(json.dumps(data), encoding="utf-8")
    return out / name


@pytest.mark.parametrize("field, name", [("catalog", "catalog.json"), ("requirements", "requirements.json"),
                                         ("policy", "policy.json")])
def test_readiness_inputs_cannot_name_a_file_outside_the_repository(tmp_path, field, name):
    repo = _repo(tmp_path)
    _outside_copy(tmp_path, name)
    (tmp_path / "camps").mkdir()
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6, repo=repo, campaign_root=tmp_path / "camps")
    r = svc.handle("a", {"op": "readiness_assess",
                         "args": {"as_of": "2026-12-24", field: f"phase18/../../outside/{name}"}})
    assert not r["ok"] and r["error"]["code"] == "bad_request", r.get("error") or "accepted"


def test_readiness_inputs_cannot_escape_through_a_symlink(tmp_path):
    repo = _repo(tmp_path)
    secret = _outside_copy(tmp_path, "policy.json")
    (repo / "phase18" / "linked.json").symlink_to(secret)
    (tmp_path / "camps").mkdir()
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6, repo=repo, campaign_root=tmp_path / "camps")
    r = svc.handle("a", {"op": "readiness_assess", "args": {"as_of": "2026-12-24", "policy": "phase18/linked.json"}})
    assert not r["ok"] and r["error"]["code"] == "bad_request", r.get("error") or "accepted"


def test_control_the_default_readiness_inputs_are_accepted(tmp_path):
    repo = _repo(tmp_path)
    (tmp_path / "camps").mkdir()
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6, repo=repo, campaign_root=tmp_path / "camps")
    r = svc.handle("a", {"op": "readiness_assess", "args": {"as_of": "2026-12-24"}})
    assert r["ok"], r


# ── oversized and malformed bodies (WSGI) ────────────────────────────────────

def _post(app, body: bytes, length=None, token="r"):
    seen = {}
    env = {"REQUEST_METHOD": "POST", "PATH_INFO": "/api/graph", "wsgi.input": io.BytesIO(body),
           "CONTENT_LENGTH": str(len(body)) if length is None else length,
           "HTTP_AUTHORIZATION": f"Bearer {token}", "REMOTE_ADDR": "127.0.0.1"}
    out = b"".join(app(env, lambda status, headers: seen.update(status=status)))
    return int(seen["status"].split()[0]), json.loads(out)


BAD_BODIES = [
    ("not json", b"{op: stats", None),
    ("not utf-8", b'{"op": "stats", "args": {"x": "\xff\xfe"}}', None),
    ("nested past the limit", b'{"op": "stats", "args": ' + b"[" * 5000 + b"]" * 5000 + b"}", None),
    ("a list, not an object", b'["stats"]', None),
    ("args not an object", b'{"op": "stats", "args": [1]}', None),
    ("negative length", b"{}", "-5"),
    ("length not a number", b"{}", "ten"),
    ("length over the limit", b"{}", str(api.MAX_REQUEST_BYTES + 1)),
]


@pytest.mark.parametrize("why, body, length", BAD_BODIES, ids=[b[0] for b in BAD_BODIES])
def test_the_graph_service_refuses_a_bad_body_with_a_4xx(why, body, length):
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6)
    code, out = _post(api.wsgi_app(svc), body, length)
    assert 400 <= code < 500 and not out["ok"], (why, code, out)


@pytest.mark.parametrize("why, body, length", BAD_BODIES, ids=[b[0] for b in BAD_BODIES])
def test_the_workspace_refuses_a_bad_body_with_a_4xx(why, body, length, tmp_path):
    from ava_graph import workspace as WSP
    (tmp_path / "ws" / "projects").mkdir(parents=True)
    code, out = _post(WSP.wsgi_app(WSP.Workspace(tmp_path / "ws", TOK)), body, length)
    assert 400 <= code < 500 and not out["ok"], (why, code, out)


def test_control_a_good_body_is_answered():
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6)
    code, out = _post(api.wsgi_app(svc), b'{"op": "stats"}')
    assert code == 200 and out["ok"], out


# ── git inside an untrusted repository ───────────────────────────────────────

HOSTILE_GIT = {
    "core.fsmonitor": "touch {m}/fsmonitor; false",
    "filter.evil.clean": "sh -c 'touch {m}/clean; cat'",
    "diff.evil.textconv": "sh -c 'touch {m}/textconv; cat \"$0\"'",
}


@pytest.mark.parametrize("key", sorted(HOSTILE_GIT))
@pytest.mark.parametrize("op", ["readiness_assess", "vplan_create"])
def test_a_repository_whose_git_config_runs_commands_is_refused_and_runs_nothing(tmp_path, key, op):
    repo = _repo(tmp_path)
    marks = tmp_path / "marks"
    marks.mkdir()
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (repo / ".gitattributes").write_text("*.sv filter=evil diff=evil\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "config", key, HOSTILE_GIT[key].format(m=marks)], check=True)
    p = repo / "phase15" / "rtl" / "mc_alu.sv"
    p.write_text(p.read_text(encoding="utf-8") + "// local edit\n", encoding="utf-8")   # a dirty, changed file
    (tmp_path / "camps").mkdir()
    svc = api.GraphService(GraphStore(), TOK, rate_per_minute=10**6, repo=repo, campaign_root=tmp_path / "camps")
    args = {"as_of": "2026-12-24"} if op == "readiness_assess" else {"base": base, "target": base}
    r = svc.handle("a", {"op": op, "args": args})
    assert sorted(x.name for x in marks.iterdir()) == [], f"{key}: git ran a command from the repository's config"
    assert not r["ok"] and r["error"]["code"] == "forbidden" and key in r["error"]["message"], r
