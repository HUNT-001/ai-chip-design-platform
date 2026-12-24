"""Day 17 held-out evaluation: faults the repair catalogue cannot undo, scored with and without the baseline.

    python scripts/day17_heldout.py freeze --work /tmp/d17 --out docs/day17/heldout
    python scripts/day17_heldout.py run --mode history|norestore|blind --work /tmp/d17 --out docs/day17/heldout

``freeze`` (run once, before any engine run):
  1. ``repair.mutate.mutants`` lists every held-out mutant of ``phase15/rtl``
     (eleven structural operators; none can be undone by one catalogue edit).
     Mutants that repeat a Day 16 fault line are dropped.
  2. The list is shuffled with ``random.Random(SEED)``.  Walking it in that
     order, each mutant is built and the full phase15 regression is run on
     real tools; a mutant is selected if it compiles, no stage hits its
     timeout (capped at TIMEOUT_CAP in the scratch catalogue; Day 16 triage files a
     timeout under infrastructure, so hangs are counted, not scored) and at least
     one test fails, up to ``PER_OPERATOR`` per operator and ``PER_FILE`` per file,
     until ``N`` are selected.  Survivors and build failures are recorded too.
  3. ``manifest.json`` (mutants, diffs, hashes, the walk, the engine commit)
     is written.  It is committed before ``run``; no rule or threshold of the
     engine changes after that commit.

``run`` scores the engine on the frozen set in one of three modes:
  ``history``    Day 16 as it was: passing baseline given, region-revert experiments and
                 restore candidates allowed (restore is labelled ``baseline_restore``)
  ``norestore``  baseline given for localisation only; no revert experiment, no restore candidate
  ``blind``      no baseline at all: the mutant is the first commit of its own history
  ``lifted``     a probe, not an engine mode: norestore, with every RTL_REGION top hypothesis raised to
                 strongly_supported by the harness, so the single-edit catalogue is tried where the engine
                 would abstain; it measures the search, not the diagnosis

The scorer alone reads the mutation (localisation truth) and, for every
validated candidate, asks ``repair.equiv`` whether the patched module equals
the original: EQUIVALENT is a correct fix, NOT_EQUIVALENT a plausible but
wrong one.  The engine never sees either.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import day16_eval as D16  # noqa: E402
from ava_graph.planning import engine as E  # noqa: E402
from ava_graph.repair import equiv as EQ  # noqa: E402
from ava_graph.repair import localize as LO  # noqa: E402
from ava_graph.repair import mutate as MU  # noqa: E402
from ava_graph.repair import repair as RP  # noqa: E402
from ava_graph.repair import service as SV  # noqa: E402
from ava_graph.vcampaign import tools as T  # noqa: E402

SEED = 17
N = 12
PER_OPERATOR = 2
PER_FILE = 4
TIMEOUT_CAP = 120          # seconds per stage in the scratch catalogue (the slowest stage takes about 20 s)
CATALOG = D16.CATALOG
ENGINEER = "Pavan (Day 17 evaluation)"
RTL = "phase15/rtl/"
MODES = {"history": {"baseline": True, "restore": True},
         "norestore": {"baseline": True, "restore": False},
         "blind": {"baseline": False, "restore": True},
         # a probe, not an engine mode: as norestore, but the harness raises each RTL_REGION top hypothesis to
         # strongly_supported before repair, so the catalogue is tried even where the engine would abstain
         "lifted": {"baseline": True, "restore": False, "lift": True}}


def say(*parts, **kw) -> None:
    """print(), with anything outside ASCII escaped, so a console encoding can never fail a run."""
    kw.pop("flush", None)
    print(" ".join(str(x) for x in parts).encode("ascii", "backslashreplace").decode("ascii"), flush=True)


def sh(cmd, cwd=None, check=True):
    return D16.sh(cmd, cwd=cwd, env=D16.GIT_ENV, check=check)


def rtl_files(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted((root / RTL).iterdir()) if p.is_file()}


def campaign(repo: Path, branch: str, root: Path, name: str) -> dict:
    """D16.campaign plus each test's stage classifications (to tell a build failure from a failing test)."""
    wt = root / f"wt-{name}"
    if wt.exists():
        sh(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, check=False)
    sh(["git", "worktree", "add", "-q", "--detach", str(wt), branch], cwd=repo)
    try:
        cat = json.loads((wt / CATALOG).read_text(encoding="utf-8"))
        tests = [t["id"] for t in cat["tests"]]
        builds = {s["id"] for t in cat["tests"] for s in t["stages"] if s["kind"].endswith("_build")}
        ex = E.day14_executor(root / "campaigns", wt, ENGINEER)
        t0 = time.monotonic()
        out = ex(E.vspec_for(tests, cat, name, []), name)
        res = E.test_outcomes(cat, tests, out["analysis"])
        broken = sorted(s for r in res.values() for s, c in r["stages"].items() if s in builds and c != "PASS")
        hung = sorted(s for r in res.values() for s, c in r["stages"].items() if c == "TIMEOUT")
        return {"cdir": str(out["cdir"]), "campaign_id": out["campaign_id"], "wall_s": round(time.monotonic() - t0, 2),
                "tests": {t: r["outcome"] for t, r in res.items()}, "build_not_passed": broken, "timed_out": hung}
    finally:
        sh(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, check=False)


def base_repo(work: Path) -> Path:
    repo = work / "evalrepo"
    if (repo / ".git").is_dir():
        return repo
    for src in ("phase15", "ava_graph/vcampaign/drivers"):
        shutil.copytree(ROOT / src, repo / src, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    cat = json.loads((repo / CATALOG).read_text(encoding="utf-8"))
    for t in cat["tests"]:                     # a hanging mutant costs the stage timeout; cap it (scratch copy only)
        for s in t["stages"]:
            s["timeout_s"] = min(int(s.get("timeout_s") or TIMEOUT_CAP), TIMEOUT_CAP)
    (repo / CATALOG).write_text(json.dumps(cat, indent=1) + "\n", encoding="utf-8")
    (repo / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    sh(["git", "init", "-q", "-b", "base"], cwd=repo)
    sh(["git", "add", "-A"], cwd=repo)
    sh(["git", "commit", "-qm", "baseline"], cwd=repo)
    return repo


def add_branches(repo: Path, m: dict) -> None:
    """``<id>``: the mutant committed on top of the baseline; ``<id>-blind``: the mutant as a first import."""
    have = sh(["git", "branch", "--list", m["mutant_id"]], cwd=repo).stdout.strip()
    if have:
        return
    sh(["git", "checkout", "-q", "-b", m["mutant_id"], "base"], cwd=repo)
    (repo / m["path"]).write_text(m["text"], encoding="utf-8")
    sh(["git", "commit", "-qam", f"{m['mutant_id']} change"], cwd=repo)
    sh(["git", "checkout", "-q", "--orphan", m["mutant_id"] + "-blind"], cwd=repo)
    sh(["git", "commit", "-qm", f"{m['mutant_id']} initial import"], cwd=repo)
    sh(["git", "checkout", "-q", "base"], cwd=repo)


def day16_fault_lines() -> set:
    return {(e[0], e[2].strip()) for s in D16.SCENARIOS for e in s.get("edits") or []}


def freeze(work: Path, out: Path) -> int:
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    repo = base_repo(work)
    files = rtl_files(repo)
    pool = MU.mutants(files, sorted(files))
    seen16 = day16_fault_lines()
    # a Day 16 edit that deletes a line has an empty new side: compare whole stripped lines, never substrings
    pool = [m for m in pool if (m["path"], m["after"].strip()) not in {x for x in seen16 if x[1]}]
    order = list(pool)
    random.Random(SEED).shuffle(order)
    base = campaign(repo, "base", work, "base-full")
    if any(v != "pass" for v in base["tests"].values()):
        raise SystemExit(f"baseline does not pass: {base['tests']}")
    (work / "base_run.json").write_text(json.dumps(base, indent=1), encoding="utf-8")
    walk, chosen, per_op, per_file, cache = [], [], {}, {}, {}
    for m in order:
        if len(chosen) >= N:
            break
        if per_op.get(m["operator"], 0) >= PER_OPERATOR or per_file.get(m["path"], 0) >= PER_FILE:
            continue
        add_branches(repo, m)
        run = campaign(repo, m["mutant_id"], work, m["mutant_id"] + "-full")
        cache[m["mutant_id"]] = run
        failing = sorted(t for t, o in run["tests"].items() if o != "pass")
        status = ("build_failed" if run["build_not_passed"] else "timed_out" if run["timed_out"]
                  else "killed" if failing else "survived")
        walk.append({"mutant_id": m["mutant_id"], "operator": m["operator"], "status": status, "failing": failing,
                     "wall_s": run["wall_s"]})
        say(f"{m['mutant_id']} {m['operator']:<18} {status} {failing}", flush=True)
        if status == "killed":
            chosen.append(m)
            per_op[m["operator"]] = per_op.get(m["operator"], 0) + 1
            per_file[m["path"]] = per_file.get(m["path"], 0) + 1
    (work / "fault_runs.json").write_text(json.dumps(cache, indent=1), encoding="utf-8")
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    man = {"schema": "ava-heldout-manifest/1.0", "seed": SEED, "n": N, "per_operator": PER_OPERATOR,
           "per_file": PER_FILE, "engine_commit": head, "pool_size": len(pool),
           "pool_by_operator": {op: sum(1 for m in pool if m["operator"] == op) for op in MU.OPERATORS},
           "baseline_tests": base["tests"], "walk": walk,
           "selected": [dict(MU.manifest_entry(m, files[m["path"]]), failing=next(w["failing"] for w in walk
                                                                                  if w["mutant_id"] == m["mutant_id"]))
                        for m in chosen],
           "tools": {n: T.probe(n).get("version") for n in ("verilator", "iverilog", "yosys", "z3", "cocotb-config")},
           "rule": "selected before any engine run; the engine is not changed after this manifest is committed"}
    body = json.dumps(man, indent=1, sort_keys=True) + "\n"
    (out / "manifest.json").write_text(body, encoding="utf-8")
    say(f"selected {len(chosen)} of {len(walk)} walked; manifest sha256 {LO.sha(body)}", flush=True)
    return 0


# --- scoring -------------------------------------------------------------------------------------------

def apply_diff(text: str, path: str, diff: str) -> str:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / path
        p.parent.mkdir(parents=True)
        p.write_text(text, encoding="utf-8")
        (Path(d) / "c.diff").write_text(diff, encoding="utf-8")
        subprocess.run(["git", "apply", "c.diff"], cwd=d, check=True, capture_output=True)
        return p.read_text(encoding="utf-8")


def judge_candidates(case: Path, repairs: list, buggy: dict, reference: dict, headers: dict) -> list:
    """For every validated candidate: strategy, basis, and whether it equals the reference module."""
    rows = []
    for r in repairs:
        for c in r.get("candidates") or []:
            if c.get("validation") != "PATCH_VALIDATED_FOR_REVIEW":
                continue
            d = case / "candidates" / c["candidate"]
            rec = json.loads((d / "candidate.json").read_text(encoding="utf-8"))
            diff = (d / "patch.diff").read_text(encoding="utf-8")
            row = {"candidate": c["candidate"], "strategy": rec["strategy"], "basis": rec.get("basis"),
                   "edit": rec.get("edit"), "changed_files": rec["changed_files"]}
            if len(rec["changed_files"]) == 1 and rec["changed_files"][0] in reference:
                p = rec["changed_files"][0]
                patched = apply_diff(buggy[p], p, diff)
                mod = MU._module(reference[p])
                row["equivalence"] = EQ.check({p: reference[p]}, {p: patched}, mod, headers)
                row["identical_to_reference"] = patched == reference[p]
            rows.append(row)
    return rows


def lift_gate(case: Path) -> list:
    """Probe only: mark every RTL_REGION top hypothesis strongly_supported in the case's rootcause.json."""
    f = case / "rootcause.json"
    rc = json.loads(f.read_text(encoding="utf-8"))
    lifted = []
    for g in rc["groups"]:
        top = next((h for h in g.get("hypotheses") or [] if h["hypothesis_id"] == g.get("top")), None)
        if top and top["kind"] == "RTL_REGION" and top["tier"] not in RP.REPAIRABLE_TIERS:
            lifted.append({"group_id": g["group_id"], "tier_was": top["tier"]})
            top["tier"] = "strongly_supported"
    f.write_text(json.dumps(rc, indent=1, sort_keys=True), encoding="utf-8")
    return lifted


def run_case(repo: Path, catalog: str, branch: str, baseline_cdir, restore: bool, root: Path, truth: list,
             fault: dict, buggy: dict, reference: dict, headers: dict, lift: bool = False) -> dict:
    out = {"branch": branch, "failing_tests": sorted(t for t, o in fault["tests"].items() if o != "pass"),
           "ground_truth_full_regression": fault["tests"]}
    t1 = time.monotonic()
    case = SV.diagnose(repo, catalog, Path(fault["cdir"]), root / "cases",
                       baseline_cdir=Path(baseline_cdir) if baseline_cdir else None)
    out["diagnose_s"] = round(time.monotonic() - t1, 2)
    tri = json.loads((case / "triage.json").read_text(encoding="utf-8"))
    out["triage"] = sorted({f["category"] for f in tri["failures"]})
    t2 = time.monotonic()
    xr = SV.run_experiments(case, repo, ENGINEER, budget_s=240, allow_revert=restore)
    out["experiments_s"] = round(time.monotonic() - t2, 2)
    out["experiments"] = [{"type": e["type"], "summary": e.get("summary")} for e in xr["experiments"]]
    rs = json.loads((case / "rootcause.json").read_text(encoding="utf-8"))["groups"]
    out["diagnoses"] = [{"group_id": r["group_id"], "status": r["status"], "members": len(r["members"]),
                         "top": next(({"kind": h["kind"], "key": h["key"], "tier": h["tier"]}
                                      for h in r["hypotheses"] if h["hypothesis_id"] == r.get("top")), None)}
                        for r in rs]
    design = [r for r in rs if r.get("hypotheses")]
    if design and truth:
        out["localisation"] = D16.score_localisation(max(design, key=lambda r: len(r["members"])), truth, set())
    if lift:
        out["lifted_by_harness"] = lift_gate(case)
        rs = json.loads((case / "rootcause.json").read_text(encoding="utf-8"))["groups"]
    t3 = time.monotonic()
    repairs = []
    for r in rs:
        if r["status"] == "NOT_APPLICABLE":
            repairs.append({"group_id": r["group_id"], "generation": "NOT_APPLICABLE"})
            continue
        repairs.append(SV.repair_group(case, r["group_id"], repo, ENGINEER, approved_by=ENGINEER, max_validations=1,
                                       full_regression=True, allow_restore=restore))
    out["repair_s"] = round(time.monotonic() - t3, 2)
    out["repairs"] = [{k: v for k, v in rr.items() if k != "engine"} for rr in repairs]
    out["validated"] = judge_candidates(case, repairs, buggy, reference, headers)
    out["outcome"] = outcome(out)
    out["case"] = str(case)
    return out


def outcome(o: dict) -> str:
    v = o.get("validated") or []
    if not v:
        gens = {r.get("generation") for r in o.get("repairs") or []}
        if "CANDIDATES_GENERATED" in gens:
            return "NO_VALIDATED_PATCH"
        return "ABSTAINED" if gens & {"INSUFFICIENT_EVIDENCE_FOR_REPAIR", "NO_RTL_REPAIR", "NOT_APPLICABLE"} \
            else "NO_CANDIDATE"
    eq = [("EQUIVALENT" if x.get("identical_to_reference") else (x.get("equivalence") or {}).get("verdict"))
          for x in v]
    basis = v[0].get("basis")
    if "EQUIVALENT" in eq:
        return "CORRECT_FIX_FROM_BASELINE" if basis == "baseline_restore" else "CORRECT_FIX_WRITTEN"
    if "NOT_EQUIVALENT" in eq:
        return "PLAUSIBLE_BUT_WRONG"
    return "VALIDATED_EQUIVALENCE_UNKNOWN"


def run(mode: str, work: Path, out: Path, only=None, force=False) -> int:
    man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    repo = base_repo(work)
    files = rtl_files(repo)
    base = json.loads((work / "base_run.json").read_text(encoding="utf-8"))
    cfile = work / "fault_runs.json"
    cache = json.loads(cfile.read_text(encoding="utf-8")) if cfile.exists() else {}
    cfg = MODES[mode]
    rdir = out / mode
    rdir.mkdir(parents=True, exist_ok=True)
    headers = {p: t for p, t in files.items() if p.endswith(".svh")}
    for e in man["selected"]:
        mid = e["mutant_id"]
        if only and mid not in only:
            continue
        f = rdir / f"{mid}.json"
        if f.exists() and not force:
            continue
        m = next(x for x in MU.mutants(files, sorted(files)) if x["mutant_id"] == mid)
        if LO.sha(m["text"]) != e["mutant_sha256"]:
            raise SystemExit(f"{mid}: mutant text differs from the manifest")
        add_branches(repo, m)
        branch = mid if cfg["baseline"] else mid + "-blind"
        root = work / mode / mid
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
        key = branch
        fault = cache.get(key) if key in cache and (Path(cache[key]["cdir"]) / "analysis.json").exists() else None
        if fault is None:
            fault = campaign(repo, branch, root, f"{mid}-{mode}-full")
            cache[key] = fault
            cfile.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        truth = [(h["path"], h["new_start"], h["new_start"] + max(h["new_len"], 1) - 1, h)
                 for h in LO.hunks(repo, "base", mid)]
        say(f"[{mode}] {mid} {e['operator']}: {e['why']}", flush=True)
        t0 = time.monotonic()
        try:
            res = run_case(repo, CATALOG, branch, base["cdir"] if cfg["baseline"] else None, cfg["restore"], root,
                           truth, fault, {m["path"]: m["text"]}, {m["path"]: files[m["path"]]}, headers,
                           lift=cfg.get("lift", False))
        except Exception as exc:  # noqa: BLE001 - a crash is a result too
            import traceback
            res = {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-3000:],
                   "outcome": "ERROR"}
        res.update(mutant_id=mid, operator=e["operator"], why=e["why"], mode=mode, total_s=round(time.monotonic() - t0, 1))
        f.write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
        say(f"  -> {res['outcome']} {(res.get('localisation') or {}).get('rank')}", flush=True)
    return 0


def summary(out: Path) -> dict:
    """Counts per mode from the result files in ``out/<mode>/`` (held-out or public: same record shape)."""
    res = {}
    for mode in MODES:
        rows = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((out / mode).glob("*.json"))]
        if not rows:
            continue
        for r in rows:
            if r.get("outcome") != "ERROR":
                r["outcome"] = outcome(r)         # identical text counts as equal even where yosys gave no proof
        loc = [r.get("localisation") or {} for r in rows]
        val = [v for r in rows for v in r.get("validated") or []]
        tiers = {}
        for r in rows:
            for d in r.get("diagnoses") or []:
                tiers[d["status"]] = tiers.get(d["status"], 0) + 1
        res[mode] = {"cases": len(rows),
                     "outcomes": {k: sum(1 for r in rows if r.get("outcome") == k) for k in sorted(
                         {r.get("outcome") for r in rows})},
                     "localisation_top1": sum(1 for x in loc if x.get("top1")),
                     "localisation_top3": sum(1 for x in loc if x.get("top3")),
                     "no_rtl_hypothesis": sum(1 for x in loc if not x.get("candidates")),
                     "diagnosis_status": tiers,
                     "validated_candidates": len(val),
                     "validated_by_basis": {b: sum(1 for v in val if v.get("basis") == b) for b in sorted(
                         {v.get("basis") for v in val})},
                     "validated_equivalence": {e: sum(1 for v in val if (v.get("equivalence") or {}).get("verdict") == e)
                                               for e in sorted({(v.get("equivalence") or {}).get("verdict") for v in val})},
                     "errors": [r.get("mutant_id") or r.get("case") for r in rows if r.get("outcome") == "ERROR"],
                     "seconds": round(sum(r.get("total_s") or 0 for r in rows), 1)}
    (out / "summary.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("freeze", "run", "summary"))
    ap.add_argument("--mode", choices=sorted(MODES), default="history")
    ap.add_argument("--work", default="/tmp/d17")
    ap.add_argument("--out", default=str(ROOT / "docs/day17/heldout"))
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if a.action == "freeze":
        return freeze(Path(a.work), Path(a.out))
    if a.action == "summary":
        say(json.dumps(summary(Path(a.out)), sort_keys=True))
        return 0
    return run(a.mode, Path(a.work), Path(a.out), set(a.only.split(",")) if a.only else None, a.force)


if __name__ == "__main__":
    sys.exit(main())
