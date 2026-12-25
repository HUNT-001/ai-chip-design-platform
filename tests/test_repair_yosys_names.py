"""File names and module names never become Yosys commands.

`repair/equiv.py` and `repair/csvtb.py` build a Yosys script by pasting file names
and the top module's name into a `yosys -p` string. Yosys splits that string on
`;`, so a name holding `;` runs whatever follows it. With real Yosys,

    EQ.check({"h.vh; tee -q -o INJECTED.txt log x; read_verilog -sv h.vh": m}, ..., "m", {"h.vh": ""})

writes `INJECTED.txt` into the caller's working directory (the repository root,
when `scripts/day17_*.py` run). The names come from public benchmark repositories
(`scripts/day17_public.py`) and from mutation cases.

A name is refused before Yosys starts when it is not one plain token: a path of
word characters, `.`, `/`, `\\`, `:`, `+`, `-`, or a top module that is not a
plain Verilog identifier. `subprocess.run` is replaced, so these tests need no
Yosys, and each one also asserts that Yosys never started. A refusal is not
enough on its own if the command ran first.
"""

import types

import pytest

from ava_graph.repair import csvtb as CT
from ava_graph.repair import equiv as EQ

M = "module m(input a, output y); assign y = a; endmodule\n"
BAD_FILES = ["h.vh; tee -q -o INJECTED.txt log x; read_verilog -sv h.vh", "a b.v", "a.v#", 'a".v', "a\n.v"]
BAD_TOPS = ["m; tee -q -o INJECTED.txt log x", "m n", "m#", "1m", ""]


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_run(cmd, *a, **k):
        seen.append(cmd)
        return types.SimpleNamespace(returncode=1, stdout="", stderr="")

    monkeypatch.setattr(EQ.subprocess, "run", fake_run)
    monkeypatch.setattr(CT.subprocess, "run", fake_run)
    return seen


@pytest.mark.parametrize("name", BAD_FILES)
def test_equiv_refuses_a_file_name_that_is_not_one_token(calls, name):
    with pytest.raises(ValueError):
        EQ.check({name: M}, {name: M}, "m", {})
    assert calls == [], "yosys started before the name was refused"


@pytest.mark.parametrize("name", BAD_FILES)
def test_equiv_refuses_such_a_name_among_the_shared_headers(calls, name):
    with pytest.raises(ValueError):
        EQ.check({"m.v": M}, {"m.v": M}, "m", {name: "// h\n"})
    assert calls == []


@pytest.mark.parametrize("top", BAD_TOPS)
def test_equiv_refuses_a_top_that_is_not_an_identifier(calls, top):
    with pytest.raises(ValueError):
        EQ.check({"m.v": M}, {"m.v": M}, top, {})
    assert calls == []


@pytest.mark.parametrize("name", BAD_FILES)
def test_csvtb_ports_refuses_a_source_path_that_is_not_one_token(calls, tmp_path, name):
    with pytest.raises(ValueError):
        CT.ports([tmp_path / name], "m")
    assert calls == []


@pytest.mark.parametrize("top", BAD_TOPS)
def test_csvtb_ports_refuses_a_top_that_is_not_an_identifier(calls, tmp_path, top):
    with pytest.raises(ValueError):
        CT.ports([tmp_path / "m.v"], top)
    assert calls == []


def test_csvtb_ports_refuses_an_include_dir_that_is_not_one_token(calls, tmp_path):
    with pytest.raises(ValueError):
        CT.ports([tmp_path / "m.v"], "m", include=tmp_path / "x; tee -o y log z")
    assert calls == []


def test_control_plain_names_do_reach_yosys(calls, tmp_path):
    """Without this, refusing everything would pass the tests above."""
    assert EQ.check({"rtl/m.v": M}, {"rtl/m.v": M}, "m", {"defs.vh": "// h\n"})["verdict"] == "UNKNOWN"
    assert calls and calls[0][0] == "yosys"
    with pytest.raises(Exception):       # the fake yosys writes no JSON; what matters is that it ran
        CT.ports([tmp_path / "rtl" / "m_v2+x.sv"], "m_top$1", include=tmp_path)
    assert calls[-1][0] == "yosys" and len(calls) == 3
