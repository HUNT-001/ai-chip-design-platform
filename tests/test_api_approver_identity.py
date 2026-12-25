"""An API decision is made by the token's holder, not by whatever name the request types.

Every admin decision op (`patch_decision`, `campaign_decision`, `vplan_decision`,
`repair_decision`, `readiness_waiver`) took the deciding engineer from a free-text
field in the request (`engineer`, or `by`). The token only proved "some admin".
So one admin token could request a waiver as "Asha" and approve it as "Ravi"
(`tests/test_day18_readiness_realtools.py` does exactly that), and the waiver
log's separation of duties ("a waiver cannot be approved by the person who
requested it") compared two strings the same caller typed.

The rule held here:

* a token can name its holder in the tokens file: `{"<sha256>": {"role": "admin", "name": "Ravi"}}`.
  A plain role string still works for reading, but such a token cannot decide anything;
* every decision op takes the name from the token. A typed name that differs is refused,
  before anything is looked up or written. A typed name that matches is accepted, so
  existing clients keep working;
* every audit-log entry says whether its actor was authenticated: `auth.authenticated`
  is true, with the token id, for an API request, and false for anything else (a CLI
  or library call, where the name is only what was typed).

The first case is an invariant over every admin op whose name says it decides (found
by scanning `api.OPS`), so a new decision op is held to it the day it lands.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ava_graph import api
from ava_graph.store import GraphStore

ROOT = Path(__file__).resolve().parents[1]
TOKENS = {api.hash_token("asha-token"): {"role": "admin", "name": "Asha"},
          api.hash_token("ravi-token"): {"role": "admin", "name": "Ravi"},
          api.hash_token("anon-admin"): "admin",
          api.hash_token("reader"): "reader"}
DECISION_OPS = sorted(n for n, (role, fn, _) in api.OPS.items()
                      if role == "admin" and ("decision" in n or n.endswith("_waiver")))
NAME_FIELD = {"readiness_waiver": "by"}


def _svc(tmp_path):
    (tmp_path / "camps").mkdir(exist_ok=True)
    return api.GraphService(GraphStore(), TOKENS, rate_per_minute=10**6, campaign_root=tmp_path / "camps",
                            patch_root=tmp_path / "camps", repo=tmp_path)


def test_the_decision_ops_are_the_ones_this_test_knows():
    assert DECISION_OPS == ["campaign_decision", "patch_decision", "readiness_waiver", "repair_decision",
                            "vplan_decision"], DECISION_OPS


@pytest.mark.parametrize("op", DECISION_OPS)
def test_a_typed_name_that_is_not_the_token_holder_is_refused(op, tmp_path):
    field = NAME_FIELD.get(op, "engineer")
    r = _svc(tmp_path).handle("asha-token", {"op": op, "args": {field: "Mallory", "action": "approve"}})
    assert not r["ok"]
    assert r["error"]["code"] == "bad_request" and "token" in r["error"]["message"], r["error"]


@pytest.mark.parametrize("op", DECISION_OPS)
def test_a_token_that_names_nobody_cannot_decide(op, tmp_path):
    field = NAME_FIELD.get(op, "engineer")
    r = _svc(tmp_path).handle("anon-admin", {"op": op, "args": {field: "Ravi", "action": "approve"}})
    assert not r["ok"] and r["error"]["code"] == "forbidden", r["error"]


def _request(svc, token, **extra):
    return svc.handle(token, {"op": "readiness_waiver", "args": {
        "action": "request", "objectives": ["mc.alu.formal"], "justification": "j", "risk": "r",
        "evidence": ["note"], "policy_version": "1.0.0", "review_by": "2027-01-31", **extra}})


def test_separation_of_duties_rests_on_two_tokens_not_two_typed_names(tmp_path):
    svc = _svc(tmp_path)
    w = _request(svc, "asha-token")
    assert w["ok"], w
    wid = w["result"]["waiver_id"]
    # the requester's own token cannot approve, whatever name it types
    for by in (None, "Ravi"):
        args = {"action": "approve", "waiver_id": wid, **({"by": by} if by else {})}
        assert not svc.handle("asha-token", {"op": "readiness_waiver", "args": args})["ok"]
    ok = svc.handle("ravi-token", {"op": "readiness_waiver", "args": {"action": "approve", "waiver_id": wid}})
    assert ok["ok"] and ok["result"]["state"] == "APPROVED", ok
    entries = [json.loads(x) for x in (tmp_path / "camps" / "readiness" / "waivers.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert [(e["action"], e["actor"]) for e in entries] == [("request", "Asha"), ("approve", "Ravi")]
    for e in entries:
        assert e["auth"]["authenticated"] is True and e["auth"]["via"] == "api", e
        assert e["auth"]["token_id"] == api.hash_token({"Asha": "asha-token", "Ravi": "ravi-token"}[e["actor"]])[:12]


def test_a_matching_typed_name_is_accepted(tmp_path):
    assert _request(_svc(tmp_path), "asha-token", by="Asha")["ok"]


def test_a_cli_approval_is_labelled_unauthenticated(tmp_path):
    log = tmp_path / "waivers.jsonl"
    run = lambda *a: subprocess.run([sys.executable, "-m", "ava_graph.readiness", "waiver", *a, "--log", str(log)],  # noqa: E731
                                    capture_output=True, text=True, cwd=ROOT)
    r = run("request", "--by", "Asha", "--objectives", "mc.alu.formal", "--justification", "j", "--risk", "r",
            "--evidence", "note", "--policy-version", "1.0.0", "--review-by", "2027-01-31")
    assert r.returncode == 0, r.stderr
    wid = json.loads(r.stdout)["waiver_id"]
    assert run("approve", "--id", wid, "--by", "Ravi").returncode == 0
    for x in log.read_text(encoding="utf-8").splitlines():
        e = json.loads(x)
        assert e["auth"]["authenticated"] is False, e
        assert "typed" in e["auth"]["note"]


def test_tokens_file_entries_are_checked(tmp_path):
    with pytest.raises(ValueError):
        api.GraphService(GraphStore(), {api.hash_token("x"): {"role": "admin", "name": "no;way"}})
    with pytest.raises(ValueError):
        api.GraphService(GraphStore(), {api.hash_token("x"): {"role": "root", "name": "Ravi"}})
