"""Day 17 public-bug evaluation: the RTL-Repair benchmark set (CirFix and FPGA-debugging bugs), on real tools.

    git clone https://github.com/ekiwi/rtl-repair <dir>          # pinned: PINNED below
    python scripts/day17_public.py survey --bench <dir> --work /tmp/d17pub --out docs/day17/public
    python scripts/day17_public.py run --mode history|norestore|blind --bench <dir> --work /tmp/d17pub \
        --out docs/day17/public

The benchmark code is not copied into this repository: the script reads a
checkout at the pinned commit and builds scratch git repositories from it.

Sources.  ``benchmarks/cirfix``: defects in small designs and OpenCores
projects that the CirFix authors wrote (Ahmad et al., ASPLOS'22), so they are
another author's faults, not this project's.  ``benchmarks/fpga-debugging``:
bugs collected from open-source FPGA projects by Ma et al. (ASPLOS'22),
reduced by the RTL-Repair authors (Laeufer et al., ASPLOS'24); these are real
bugs from public projects.

``survey`` (before any engine run): for every (project, bug) with an I/O-table
testbench, generate a self-checking Icarus testbench (``repair.csvtb``) and
keep the bug only if the original design passes and the buggy one fails.
Excluded bugs are listed with the reason.  ``cases.json`` is written and
committed before ``run``.

``run`` builds one scratch repository per project (original sources, the
generated testbench, a one-test catalogue) with a branch per bug, and runs
the same three modes as ``day17_heldout.py``.  Each validated candidate is
checked against the original module with ``repair.equiv``.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import day17_heldout as H  # noqa: E402
from ava_graph.repair import csvtb as CT  # noqa: E402
from ava_graph.repair import localize as LO  # noqa: E402
from ava_graph.repair import mutate as MU  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

PINNED = "846e58473d61111af5b8d626e2246be920567c39"
SETS = ("cirfix", "fpga-debugging")
SKIP = {"zipcpu-spi-c1-c3-d9": "522k-row trace; beyond the generator's 5,000-row limit",
        "opencores": "a folder of larger OpenCores projects (none with an I/O table at the top level)"}


def projects(bench: Path):
    for s in SETS:
        for d in sorted((bench / "benchmarks" / s).iterdir()):
            if d.is_dir() and (d / "project.toml").exists():
                yield s, d


def _tables(proj: dict, bug: str):
    for tb in proj.get("testbenches") or []:
        if "table" in tb and (not tb.get("bugs") or bug in tb["bugs"]):
            yield tb


def survey(bench: Path, work: Path, out: Path) -> int:
    head = subprocess.run(["git", "-C", str(bench), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != PINNED:
        raise SystemExit(f"{bench} is at {head}, not the pinned {PINNED}")
    rows = []
    for s, d in projects(bench):
        name = d.name
        if name in SKIP:
            rows.append({"set": s, "project": name, "bug": "*", "included": False, "reason": SKIP[name]})
            continue
        proj = tomllib.loads((d / "project.toml").read_text(encoding="utf-8"))
        p = proj["project"]
        srcs, top = p["sources"], p["toplevel"]
        for bug in proj.get("bugs") or []:
            row = {"set": s, "project": name, "bug": bug["name"], "top": top, "sources": srcs,
                   "original": bug.get("original"), "buggy": bug["buggy"], "included": False}
            tbs = list(_tables(proj, bug["name"]))
            if not bug.get("original") or bug["original"] not in srcs:
                row["reason"] = "the bug names no original source file of the design"
                rows.append(row)
                continue
            if not tbs:
                row["reason"] = "no I/O-table testbench for this bug"
                rows.append(row)
                continue
            tbx = tbs[0]
            row["table"] = tbx["table"]
            scratch = work / "survey" / f"{name}-{bug['name']}"
            if scratch.exists():
                shutil.rmtree(scratch)
            shutil.copytree(d, scratch)
            try:
                ps = CT.ports([scratch / x for x in srcs], top, include=scratch)
                tb = CT.testbench((scratch / tbx["table"]).read_text(encoding="utf-8"), top, ps, f"tb_{top}_csv")
            except Exception as exc:  # noqa: BLE001
                row["reason"] = f"testbench generation failed: {type(exc).__name__}: {str(exc)[:200]}"
                rows.append(row)
                continue
            (scratch / "tb_csv.v").write_text(tb, encoding="utf-8")
            orig = CT.run(scratch, [*srcs, "tb_csv.v"], f"tb_{top}_csv")
            shutil.copy(scratch / bug["buggy"], scratch / bug["original"])
            bad = CT.run(scratch, [*srcs, "tb_csv.v"], f"tb_{top}_csv")
            row.update(original_result=orig["result"], buggy_result=bad["result"],
                       buggy_fails=bad.get("fails"), checks=orig.get("checks"))
            if orig["result"] != "PASS":
                row["reason"] = f"the original design does not pass the generated testbench ({orig['result']})"
            elif bad["result"] != "FAIL":
                row["reason"] = f"the bug is not caught by the trace ({bad['result']})"
            else:
                o_text = (d / bug["original"]).read_text(encoding="utf-8", errors="replace")
                b_text = (d / bug["buggy"]).read_text(encoding="utf-8", errors="replace")
                mod = MU._module(o_text)
                row.update(included=True, changed_lines=_changed(o_text, b_text), module=mod)
                try:
                    row["catalogue_reaches_fix"] = MU.catalogue_reaches(
                        {"mutant_id": "pub", "path": bug["original"], "module": mod, "text": b_text}, o_text)
                except Exception as exc:  # noqa: BLE001
                    row["catalogue_reaches_fix"] = f"not checked: {type(exc).__name__}"
            rows.append(row)
            H.say(f"{name}/{bug['name']}: {'IN' if row['included'] else 'out'} {row.get('reason', '')}", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    body = {"schema": "ava-public-cases/1.0", "benchmark": "https://github.com/ekiwi/rtl-repair", "commit": PINNED,
            "rows": rows, "included": sum(1 for r in rows if r["included"]),
            "tools": {n: T.probe(n).get("version") for n in ("iverilog", "yosys", "verilator")}}
    (out / "cases.json").write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    H.say(f"included {body['included']} of {len(rows)}", flush=True)
    return 0


def _changed(a: str, b: str) -> int:
    import difflib
    return sum(1 for ln in difflib.unified_diff(a.splitlines(), b.splitlines(), n=0)
               if ln[:1] in "+-" and not ln.startswith(("+++", "---")))


def project_repo(bench: Path, work: Path, s: str, name: str, cases: list) -> Path:
    repo = work / "repos" / name
    if (repo / ".git").is_dir():
        return repo
    d = bench / "benchmarks" / s / name
    c0 = cases[0]
    rel = f"pub/{name}/"
    shutil.copytree(d, repo / rel, ignore=shutil.ignore_patterns("*.btor", "*.smt2", "*.ys", "*.toml", "*.csv",
                                                                   "*.orig", "*.txt"))
    shutil.copytree(ROOT / "ava_graph/vcampaign/drivers", repo / "ava_graph/vcampaign/drivers",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # Some benchmark files have no final newline; the engine refuses to diff those (Day 18 backlog: it raises
    # instead of declining).  Give every Verilog source one, in the scratch copy only: it changes no behaviour.
    for f in (repo / rel).rglob("*"):
        if f.suffix in (".v", ".sv", ".vh", ".svh"):
            b = f.read_bytes()
            if b and not b.endswith(b"\n"):
                f.write_bytes(b + b"\n")
    for c in cases:                       # buggy variants are not part of the baseline tree
        bp = repo / rel / c["buggy"]
        if bp.exists() and c["buggy"] not in c["sources"]:
            bp.unlink()
    ps = CT.ports([d / x for x in c0["sources"]], c0["top"], include=d)
    tb = CT.testbench((d / c0["table"]).read_text(encoding="utf-8"), c0["top"], ps, f"tb_{c0['top']}_csv")
    (repo / rel / "tb_csv.v").write_text(tb, encoding="utf-8")
    srcs = [rel + x for x in c0["sources"]]
    obj = "pub." + re.sub(r"[^a-z0-9.-]", "-", name.lower()) + ".trace"
    cat = {"schema": "ava-vplan-catalog/1.0",
           "design": {"name": name, "top": c0["top"], "roots": [rel], "sources": srcs, "params": {}},
           "objectives": [{"id": obj, "category": "functional_correctness", "criticality": "high",
                           "claim": "outputs equal the recorded trace at every checked cycle", "modules": [c0["top"]],
                           "needs": "any_strength"}],
           "tests": [{"id": "t_trace", "kind": "simulation", "tools": ["iverilog"], "dut_top": c0["top"],
                      "tags": ["unit"], "independence_group": "tb_trace",
                      "stages": [{"id": "trace-iv-build", "kind": "icarus_build",
                                  "args": {"top": f"tb_{c0['top']}_csv", "sources": srcs + [rel + "tb_csv.v"]},
                                  "timeout_s": 300, "why": "compile the trace testbench with Icarus"},
                                 {"id": "trace-iv-run", "kind": "icarus_run", "requires": ["trace-iv-build"],
                                  "check": obj, "objectives": [obj], "timeout_s": 300,
                                  "why": "replay the recorded inputs, compare every recorded output"}],
                      "exercises": [{"module": c0["top"]}], "verifies": [{"objective": obj}], "cost_hint_s": 2}],
           "policy": {"always_run": ["t_trace"], "required_objectives": [obj], "release_gate": [],
                      "class_rules": {}, "unknown_impact": "full_regression",
                      "critical_objective_rule": "one strongest verifying test per independence group"},
           "limits": {"workers": 1, "cpu": 1, "retries_on_error": 0}}
    (repo / rel / "catalog.json").write_text(json.dumps(cat, indent=1) + "\n", encoding="utf-8")
    (repo / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    H.sh(["git", "init", "-q", "-b", "base"], cwd=repo)
    H.sh(["git", "add", "-A"], cwd=repo)
    H.sh(["git", "commit", "-qm", "original design"], cwd=repo)
    for c in cases:
        br = c["bug"]
        H.sh(["git", "checkout", "-q", "-b", br, "base"], cwd=repo)
        bb = (d / c["buggy"]).read_bytes()
        (repo / rel / c["original"]).write_bytes(bb if bb.endswith(b"\n") else bb + b"\n")
        H.sh(["git", "commit", "-qam", f"{br} change"], cwd=repo)
        H.sh(["git", "checkout", "-q", "--orphan", br + "-blind"], cwd=repo)
        H.sh(["git", "commit", "-qm", f"{br} initial import"], cwd=repo)
        H.sh(["git", "checkout", "-q", "base"], cwd=repo)
    return repo


def _nl(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def campaign(repo: Path, catalog: str, branch: str, root: Path, name: str) -> dict:
    old = H.CATALOG
    H.CATALOG = catalog
    try:
        return H.campaign(repo, branch, root, name)
    finally:
        H.CATALOG = old


def run(mode: str, bench: Path, work: Path, out: Path, only=None, force=False) -> int:
    cases = [r for r in json.loads((out / "cases.json").read_text(encoding="utf-8"))["rows"] if r["included"]]
    cfg = H.MODES[mode]
    rdir = out / mode
    rdir.mkdir(parents=True, exist_ok=True)
    by = {}
    for c in cases:
        by.setdefault((c["set"], c["project"]), []).append(c)
    for (s, name), cs in by.items():
        if only and not any(f"{name}__{c['bug']}" in only for c in cs):
            continue
        repo = project_repo(bench, work, s, name, cs)
        catalog = f"pub/{name}/catalog.json"
        bfile = work / f"base-{name}.json"
        if bfile.exists():
            base = json.loads(bfile.read_text(encoding="utf-8"))
        else:
            base = campaign(repo, catalog, "base", work / "base" / name, f"{name}-base")
            bfile.write_text(json.dumps(base, indent=1), encoding="utf-8")
        for c in cs:
            cid = f"{name}__{c['bug']}"
            if only and cid not in only:
                continue
            f = rdir / f"{cid}.json"
            if f.exists() and not force:
                continue
            branch = c["bug"] if cfg["baseline"] else c["bug"] + "-blind"
            root = work / mode / cid
            if root.exists():
                shutil.rmtree(root)
            root.mkdir(parents=True)
            H.say(f"[{mode}] {cid}", flush=True)
            t0 = time.monotonic()
            rel = f"pub/{name}/"
            ref = {rel + c["original"]: _nl((bench / "benchmarks" / s / name / c["original"]).read_text(encoding="utf-8"))}
            bug = {rel + c["original"]: _nl((bench / "benchmarks" / s / name / c["buggy"]).read_text(encoding="utf-8"))}
            try:
                fault = campaign(repo, catalog, branch, root, f"{cid}-{mode}")
                if base["tests"].get("t_trace") != "pass":
                    raise RuntimeError(f"baseline run did not pass: {base['tests']}")
                truth = [(h["path"], h["new_start"], h["new_start"] + max(h["new_len"], 1) - 1, h)
                         for h in LO.hunks(repo, "base", c["bug"])]
                res = H.run_case(repo, catalog, branch, base["cdir"] if cfg["baseline"] else None, cfg["restore"],
                                 root, truth, fault, bug, ref, {}, lift=cfg.get("lift", False))
            except Exception as exc:  # noqa: BLE001
                import traceback
                res = {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-3000:],
                       "outcome": "ERROR"}
            res.update(case=cid, set=s, mode=mode, total_s=round(time.monotonic() - t0, 1),
                       catalogue_reaches_fix=c.get("catalogue_reaches_fix"))
            f.write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
            H.say(f"  -> {res['outcome']} {(res.get('localisation') or {}).get('rank')}", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("survey", "run"))
    ap.add_argument("--bench", required=True)
    ap.add_argument("--mode", choices=sorted(H.MODES), default="history")
    ap.add_argument("--work", default="/tmp/d17pub")
    ap.add_argument("--out", default=str(ROOT / "docs/day17/public"))
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "survey":
        return survey(Path(a.bench), Path(a.work), Path(a.out))
    return run(a.mode, Path(a.bench), Path(a.work), Path(a.out), set(a.only.split(",")) if a.only else None, a.force)


if __name__ == "__main__":
    sys.exit(main())
