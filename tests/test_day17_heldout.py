"""Day 17: repair evidence that does not lean on the passing baseline, a held-out fault set, public bugs.

- Restore candidates are labelled as baseline-derived, and restore (candidates and
  region-revert experiments) can be switched off, so a run can be scored without it.
- ``repair.mutate`` makes held-out faults whose fix the single-edit catalogue cannot write.
- ``repair.csvtb`` turns a recorded I/O table into a self-checking Icarus testbench
  (used for the public RTL-Repair / CirFix benchmarks); skipped without iverilog and yosys.
- ``repair.equiv`` asks yosys whether a patched module equals the reference (scorer only);
  skipped without yosys.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ava_graph.repair import experiments as XP  # noqa: E402
from ava_graph.repair import localize as LO  # noqa: E402
from ava_graph.repair import repair as RP  # noqa: E402

from tests.test_day16_repair import CAT, FILES, MODEL, _s01, frepo  # noqa: E402,F401

ALU = "phase15/rtl/mc_alu.sv"
RTL = sorted(p for p in FILES if p.startswith("phase15/rtl/") and p.endswith(".sv"))
HAVE_YOSYS = shutil.which("yosys") is not None
HAVE_IVERILOG = shutil.which("iverilog") is not None and shutil.which("vvp") is not None


# ── restore is labelled, and can be switched off ─────────────────────────────

def test_restore_candidate_says_it_comes_from_the_baseline(frepo, tmp_path):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    out = RP.generate(req, r, tmp_path / "c", files)
    rec = RP.load(Path(out["candidates"][0]))
    assert rec["strategy"] == "RESTORE_REGION"
    assert rec["basis"] == "baseline_restore"
    assert "direct test of the answer" in rec["basis_note"]
    assert out["restore"] == "allowed"


def test_restore_can_be_switched_off_so_only_catalogue_edits_are_made(frepo, tmp_path):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    req = RP.request(rep, {f["failure_id"]: f for f in fs}, locs, files, frev, hk, CAT, MODEL)
    out = RP.generate(req, r, tmp_path / "c", files, allow_restore=False)
    assert out["restore"] == "disabled"
    assert out["candidates"]
    recs = [RP.load(Path(d)) for d in out["candidates"]]
    assert {x["strategy"] for x in recs} == {"SINGLE_EDIT"}
    assert {x["basis"] for x in recs} == {"catalogue_edit"}


def test_experiment_planner_without_restore_proposes_no_region_revert(frepo):
    r, brev, frev, files, hk, fs, locs, rep = _s01(frepo)
    ctx = {"catalog": CAT, "revision": frev, "hunks": hk, "files": files, "ran": ["t_alu_sim"]}
    assert "REVERT_REGION" in {p["type"] for p in XP.propose(rep, {f["failure_id"]: f for f in fs}, ctx)}
    props = XP.propose(rep, {f["failure_id"]: f for f in fs}, dict(ctx, allow_revert=False))
    assert "REVERT_REGION" not in {p["type"] for p in props}
    assert "RERUN_IDENTICAL" in {p["type"] for p in props}


# ── held-out mutation operators ──────────────────────────────────────────────

def test_heldout_mutants_are_deterministic_and_one_statement_each():
    from ava_graph.repair import mutate as MU
    a = MU.mutants(FILES, RTL)
    b = MU.mutants(FILES, RTL)
    assert a == b and len(a) >= 30
    assert {m["operator"] for m in a} <= set(MU.OPERATORS)
    assert len({m["operator"] for m in a}) >= 6
    for m in a:
        old, new = FILES[m["path"]].splitlines(), m["text"].splitlines()
        changed = [i for i in range(min(len(old), len(new))) if old[i] != new[i]]
        assert m["text"] != FILES[m["path"]]
        assert len(old) - len(new) in (0, 1)                    # a deleted statement removes one line
        assert len(changed) <= 2 or len(old) != len(new)


def test_heldout_fixes_are_out_of_the_catalogues_reach():
    """The point of the set: no single catalogue edit anywhere in the mutated module restores the original."""
    from ava_graph.repair import mutate as MU
    for m in MU.mutants(FILES, RTL):
        assert not MU.catalogue_reaches(m, FILES[m["path"]]), m["mutant_id"]


def test_catalogue_reach_check_does_catch_an_in_catalogue_fault():
    from ava_graph.repair import mutate as MU
    text = FILES[ALU]
    bad = text.replace("y_o = a_i - b_i;", "y_o = a_i + b_i;")
    m = {"mutant_id": "probe", "path": ALU, "module": "mc_alu", "text": bad, "line": bad.splitlines().index(
        "      `MC_OP_SUB:  y_o = a_i + b_i;") + 1}
    assert MU.catalogue_reaches(m, text)


# ── CSV trace testbench (public benchmarks) ──────────────────────────────────

COUNTER = """module ctr(input clk, input rst, input en, output reg [3:0] q);
  always @(posedge clk) begin
    if (rst) q <= 4'd0;
    else if (en) q <= q + 4'd1;
  end
endmodule
"""


@pytest.mark.skipif(not (HAVE_YOSYS and HAVE_IVERILOG), reason="needs yosys and iverilog")
def test_csv_testbench_passes_the_reference_and_fails_the_bug(tmp_path):
    from ava_graph.repair import csvtb as CT
    (tmp_path / "ctr.v").write_text(COUNTER, encoding="utf-8")
    rows = ["rst, en, q", "1, 0, x", "0, 1, 0", "0, 1, 1", "0, 1, 2", "0, 0, 3", "0, 1, 3", "0, 1, 4"]
    (tmp_path / "tb.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    ports = CT.ports([tmp_path / "ctr.v"], "ctr")
    assert ("in", "clk", 1) in ports and ("out", "q", 4) in ports
    tb = CT.testbench((tmp_path / "tb.csv").read_text(encoding="utf-8"), "ctr", ports, "tb_ctr_csv")
    (tmp_path / "tb.v").write_text(tb, encoding="utf-8")
    assert CT.run(tmp_path, ["ctr.v", "tb.v"], "tb_ctr_csv")["result"] == "PASS"
    (tmp_path / "ctr.v").write_text(COUNTER.replace("q + 4'd1", "q + 4'd2"), encoding="utf-8")
    out = CT.run(tmp_path, ["ctr.v", "tb.v"], "tb_ctr_csv")
    assert out["result"] == "FAIL" and out["fails"] >= 1


# ── equivalence against the reference (scorer only) ──────────────────────────

@pytest.mark.skipif(not HAVE_YOSYS, reason="needs yosys")
def test_equivalence_tells_an_equal_patch_from_a_plausible_wrong_one():
    from ava_graph.repair import equiv as EQ
    hdr = {"phase15/rtl/mc_defs.svh": FILES["phase15/rtl/mc_defs.svh"]}
    gold = FILES[ALU]
    same = gold.replace("y_o = a_i ^ b_i;", "y_o = b_i ^ a_i;")
    wrong = gold.replace("y_o = a_i - b_i;", "y_o = b_i - a_i;")
    assert EQ.check({ALU: gold}, {ALU: same}, "mc_alu", hdr)["verdict"] == "EQUIVALENT"
    assert EQ.check({ALU: gold}, {ALU: wrong}, "mc_alu", hdr)["verdict"] == "NOT_EQUIVALENT"


@pytest.mark.skipif(not HAVE_YOSYS, reason="needs yosys")
def test_equivalence_handles_a_sequential_module():
    from ava_graph.repair import equiv as EQ
    p = "phase15/rtl/mc_fifo.sv"
    gold = FILES[p]
    assert EQ.check({p: gold}, {p: gold}, "mc_fifo", {})["verdict"] == "EQUIVALENT"
    bad = gold.replace("if (pop) rptr <= rptr + 1'b1;", "if (push) rptr <= rptr + 1'b1;")
    assert EQ.check({p: gold}, {p: bad}, "mc_fifo", {})["verdict"] == "NOT_EQUIVALENT"


def test_regions_cover_every_mutated_line():
    """A mutant the localiser cannot name a region for would be unfair to the engine; the generator skips those."""
    from ava_graph.repair import mutate as MU
    for m in MU.mutants(FILES, RTL):
        regs = LO.regions(m["text"], m["path"], m["module"])
        ln = min(m["line"], len(m["text"].splitlines()))
        assert any(r["first_line"] <= ln <= r["last_line"] for r in regs), m["mutant_id"]


def test_mutant_manifest_entry_is_json_and_hashes_its_text():
    from ava_graph.repair import mutate as MU
    m = MU.mutants(FILES, RTL)[0]
    e = MU.manifest_entry(m, FILES[m["path"]])
    json.dumps(e)
    assert e["mutant_sha256"] == LO.sha(m["text"]) and e["diff"].startswith("diff --git")


# ── lint judges what the patch adds, not what the design already had ─────────

def test_lint_only_rejects_errors_the_patch_introduced():
    from ava_graph.repair import validate as VA
    base = ["%Error-NEEDTIMINGOPT: pub/fsm/fsm_full.v:81:14: Use --timing or --no-timing",
            "%Error-NEEDTIMINGOPT: pub/fsm/fsm_full.v:82:14: Use --timing or --no-timing"]
    shifted = ["%Error-NEEDTIMINGOPT: pub/fsm/fsm_full.v:82:14: Use --timing or --no-timing",
               "%Error-NEEDTIMINGOPT: pub/fsm/fsm_full.v:83:14: Use --timing or --no-timing"]
    assert VA.new_lint_errors(shifted, base) == []
    extra = shifted + ["%Error: pub/fsm/fsm_full.v:40:3: syntax error, unexpected ';'"]
    assert VA.new_lint_errors(extra, base) == [extra[-1]]
    assert VA.new_lint_errors(base + base[:1], base) == [base[0]]        # one more of the same kind is new
