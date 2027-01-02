"""#161: a verifier that observed nothing is never a pass.

Before this, nothing handed the simulators' commit logs to the extended
pipeline, every trace verifier reported `status: skipped, pass: true`, and
ava_patched read each report through `r.get("pass", True)`.  A run in which no
AGENT_H verifier saw a single record finished `completed`, exit 0, with
confidence 0.8 HIGH.
"""
import ast
import asyncio
import json
import logging
import re
import sys
import types
from pathlib import Path

import pytest

import ava_patched
from ava_patched import (
    AVA, NO_VERIFIER_OBSERVED, VERDICT_KEY, VERIFIERS_KEY, SpikeISS,
    VERIFIER_NOT_APPLICABLE, VERIFIER_NOT_RUN, VERIFIER_RAN,
    classify_verifier_report, exit_code_for_status, observed_pass,
    unobserved_labels, verdict_from_reports, violation_labels,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from log_ending import ended  # noqa: E402


# ── the outcome of one report ──────────────────────────────────────────────

@pytest.mark.parametrize("report,expected", [
    ({"pass": True}, True),
    ({"pass": True, "status": "completed"}, True),
    ({"pass": False}, False),
    ({"pass": False, "status": "skipped"}, False),      # a finding stands
    ({"pass": True, "status": "skipped"}, None),        # the #161 case
    ({"pass": True, "status": "SKIPPED"}, None),
    ({"status": "completed"}, None),                    # no verdict given
    ({}, None),
    ({"pass": "yes"}, None),
    ({"pass": 1}, None),
    (None, None),
    ("pass", None),
])
def test_observed_pass(report, expected):
    assert observed_pass(report) is expected


def test_no_pass_by_default_reads_remain():
    src = (ROOT / "ava_patched.py").read_text(encoding="utf-8")
    assert len(re.findall(r'\.get\(\s*"pass"\s*,\s*True\s*\)', src)) == 0


def test_every_report_entry_takes_its_pass_from_observed_pass():
    """Each `"pass":` in a reports entry is observed_pass(...) or a literal.

    Pins all 42 sites at once: a new verifier block that goes back to a
    default-True read fails here, naming its line.
    """
    tree = ast.parse((ROOT / "ava_patched.py").read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if not (isinstance(key, ast.Constant) and key.value == "pass"):
                continue
            if isinstance(value, ast.Constant) and isinstance(value.value, bool):
                continue
            if (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
                    and value.func.id == "observed_pass"):
                continue
            bad.append(value.lineno)
    assert bad == []


# ── the fold ───────────────────────────────────────────────────────────────

def test_unobserved_entry_makes_the_run_incomplete_not_failed():
    reports = {"csr": {"violations": 0, "pass": None}}
    assert violation_labels(reports) == []
    assert unobserved_labels(reports) == ["not_run:csr"]
    assert verdict_from_reports(reports) == ava_patched.STATUS_INCOMPLETE


def test_a_finding_outranks_an_unobserved_entry():
    reports = {"csr": {"pass": None}, "fp": {"pass": False}}
    assert verdict_from_reports(reports) == ava_patched.STATUS_FAILED


def test_observed_clean_entries_complete():
    assert verdict_from_reports({"csr": {"pass": True}}) == ava_patched.STATUS_COMPLETED


def test_ledger_not_run_makes_the_run_incomplete():
    reports = {"csr": {"pass": True},
               VERIFIERS_KEY: {"rvc_report": {"state": VERIFIER_NOT_RUN,
                                              "reason": "no rtl_commit_log"}}}
    assert verdict_from_reports(reports) == ava_patched.STATUS_INCOMPLETE


def test_not_applicable_does_not_change_the_verdict():
    reports = {"csr": {"pass": True},
               VERIFIERS_KEY: {"vaes_report": {"state": VERIFIER_NOT_APPLICABLE,
                                               "reason": "no vaes_trace"}}}
    assert verdict_from_reports(reports) == ava_patched.STATUS_COMPLETED


@pytest.mark.parametrize("key", ["dashboard", "testbench_gen", "verification_twin"])
def test_output_entries_are_not_gating(key):
    assert key not in ava_patched.gating_report_items({key: {"pass": True}})


# ── the ledger classification ──────────────────────────────────────────────

DECLARED = {"rtl_commit_log": "rtl_commit.jsonl", "iss_commit_log": "iss_commit.jsonl",
            "cdc_report": "cdc_report.json", "vaes_trace": None}


@pytest.mark.parametrize("report,state", [
    ({"pass": True}, VERIFIER_RAN),
    ({"pass": False, "status": "completed"}, VERIFIER_RAN),
    ({"status": "skipped", "reason": "no rtl_commit_log", "pass": True}, VERIFIER_NOT_RUN),
    ({"status": "skipped", "reason": "no vaes_trace", "pass": True}, VERIFIER_NOT_APPLICABLE),
    ({"status": "skipped", "reason": "no cdc_trace", "pass": True}, VERIFIER_NOT_APPLICABLE),
    ({"status": "skipped", "reason": "no AES instructions", "pass": True},
     VERIFIER_NOT_APPLICABLE),
    ({"status": "skipped", "pass": True}, VERIFIER_NOT_APPLICABLE),
])
def test_classify_verifier_report(report, state):
    assert classify_verifier_report(report, DECLARED)[0] == state


# ── end to end, simulators stubbed, everything after them real ─────────────

# Twenty instructions, then the program's `j .` (#283).
_LOG = ended([{"pc": f"0x{0x80000000 + 4 * i:08x}", "instr": "0x00000013", "regs": {}}
              for i in range(20)])
_RTL = "module riscv_core(input wire clk, input wire rst); reg [31:0] fetch_pc; endmodule\n"


async def _rtl(self, tb, sm):
    return {"cycles": 1000, "instructions": 20, "commit_log": [dict(e) for e in _LOG],
            "state_snapshots": [], "seed": 1,
            "coverage_data": {"lines_hit": 196, "total_lines": 200,
                              "branches_hit": 94, "total_branches": 100},
            "performance": {"ipc": 0.9, "branch_predictions": 100, "branch_correct": 95}}


async def _iss(self, sm, st, tb):
    return {"instructions": 20, "commit_log": [dict(e) for e in _LOG], "seed": 1}


def _run(tmp_path):
    logging.disable(logging.CRITICAL)
    try:
        return asyncio.run(AVA(enable_llm=False, timeout=30, target_coverage=90.0,
                               run_base_dir=str(tmp_path), enable_database=False)
                           .generate_suite(rtl_spec=_RTL, microarch="in_order",
                                           seed=42, save_results=False))
    finally:
        logging.disable(logging.NOTSET)


@pytest.fixture
def stubbed_sims(monkeypatch):
    monkeypatch.setattr(SpikeISS, "_simulate_rtl", _rtl)
    monkeypatch.setattr(SpikeISS, "_simulate_iss", _iss)


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_commit_logs_reach_the_verifiers(tmp_path, stubbed_sims):
    res = _run(tmp_path)
    run_dir = Path(res["metadata"]["run_dir"])
    rtl = run_dir / "rtl_commit.jsonl"
    iss = run_dir / "iss_commit.jsonl"
    assert rtl.exists() and iss.exists()
    assert len(rtl.read_text(encoding="utf-8").splitlines()) == len(_LOG)

    er = res["extended_reports"]
    observed = {k for k, v in ava_patched.gating_report_items(er).items()
                if v.get("pass") is not None}
    assert {"csr", "contracts", "intent", "pipeline"} <= observed
    ledger = er[VERIFIERS_KEY]
    assert ledger["csr_report"]["state"] == VERIFIER_RAN
    assert ledger["vaes_report"] == {"state": VERIFIER_NOT_APPLICABLE,
                                     "reason": "no vaes_trace"}
    manifest = _load(run_dir / "run_manifest.json")
    assert manifest["verifiers"] == ledger

    # The contract DSL fix is what keeps this green (#161 ordering note).
    assert er["contracts"] == {"violations": 0, "pass": True}
    assert res["status"] == ava_patched.STATUS_COMPLETED


def test_the_commit_logs_stay_out_of_the_result_summary(tmp_path, stubbed_sims):
    res = _run(tmp_path)
    assert "commit_logs" not in res["initial_results"]


def test_a_skipped_report_is_not_evidence_for_the_confidence_score(tmp_path, stubbed_sims):
    res = _run(tmp_path)
    run_dir = Path(res["metadata"]["run_dir"])
    assert _load(run_dir / "cdc_report.json")["status"] == "skipped"
    conf = _load(run_dir / "confidence_report.json")
    by_name = {s["name"]: s for s in conf["sources"]}
    for name in ("cdc_clean", "formal_depth", "equiv_verified"):
        assert by_name[name]["active"] is False, by_name[name]
        assert by_name[name]["detail"].startswith("skipped:")
    # Three sources over 41% of the weight are not enough for a good band.
    assert conf["band"] == "INSUFFICIENT_EVIDENCE"


class _SkippingVerifier:
    SKIP = {"status": "skipped", "reason": "no input", "pass": True,
            "total_violations": 0, "metrics": {}, "band": "CLEAN"}

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: dict(self.SKIP)


class _SkippingModule(types.ModuleType):
    def __getattr__(self, name):
        if name == "run_from_manifest":
            return lambda *a, **k: 0
        return _SkippingVerifier


def test_a_run_where_every_verifier_skipped_is_incomplete(tmp_path, stubbed_sims,
                                                          monkeypatch):
    patched = []
    for name, val in list(vars(ava_patched).items()):
        if (name.startswith("_") and isinstance(val, types.ModuleType)
                and val.__name__.startswith("AGENT_H.")
                and re.search(r"verifier|contract|intent|temporal", val.__name__)):
            monkeypatch.setattr(ava_patched, name, _SkippingModule(name))
            patched.append(name)
    assert len(patched) >= 10

    res = _run(tmp_path)
    er = res["extended_reports"]
    gating = ava_patched.gating_report_items(er)
    assert gating and all(v["pass"] is None for v in gating.values()), gating
    assert NO_VERIFIER_OBSERVED in er[VERDICT_KEY]["incomplete"]
    assert res["status"] == ava_patched.STATUS_INCOMPLETE
    assert exit_code_for_status(res["status"]) == 3
