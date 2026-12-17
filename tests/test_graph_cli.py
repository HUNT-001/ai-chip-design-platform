"""python -m ava_graph: the commands run and return the documented exit codes."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ava_graph import __main__ as cli  # noqa: E402
from ava_graph.bench import generator  # noqa: E402


def test_schema_markdown_lists_every_kind(capsys):
    from ava_graph import schema as S
    assert cli.main(["schema", "--markdown"]) == 0
    out = capsys.readouterr().out
    for k in list(S.NODE_KINDS) + list(S.EDGE_KINDS):
        assert f"`{k}`" in out
    assert out.isascii()  # tests/test_cli_encoding_invariant.py EXCLUDED relies on this


def test_query_and_audit_on_a_saved_graph(tmp_path, capsys):
    snap = tmp_path / "g.json"
    g = generator.make(40, seed=1)
    g.save(snap)
    f = sorted(g.of_kind("Failure"))[0]
    assert cli.main(["query", "--graph", str(snap), "trace_failure",
                     "--args", json.dumps({"failure": f})]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert cli.main(["query", "--graph", str(snap), "trace_failure",
                     "--args", json.dumps({"failure": "bad"})]) == 2
    capsys.readouterr()
    args_file = tmp_path / "args.json"
    args_file.write_bytes(json.dumps({"failure": f}).encode())
    assert cli.main(["query", "--graph", str(snap), "trace_failure", "--args", f"@{args_file}"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert cli.main(["audit", "--graph", str(snap)]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["ok"] and out.isascii()


def test_serve_refuses_a_public_address_without_the_flag(tmp_path):
    tokens = tmp_path / "t.json"
    tokens.write_text("{}", encoding="utf-8")
    assert cli.main(["serve", "--graph", str(tmp_path / "g.json"), "--tokens", str(tokens),
                     "--audit-log", str(tmp_path / "a.log"), "--host", "0.0.0.0"]) == 1
