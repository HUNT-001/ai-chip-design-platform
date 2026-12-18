"""An independent, seeded holdout history for validating the Day 6 and Day 7 engines.

The Day 6 fixture (``scenarios``) was written alongside the engines and its
labels were used while developing them, so agreement with it is a development
check.  This module generates histories the engines were not developed on:

* a different synthetic design ("tinysoc"): other file names, other tests,
  and a dataflow where some tests read a module they are not named after
  (``decode`` feeds the ALU tests, ``agu`` feeds the load/store tests);
* a stand-in simulator that evaluates each RTL file's ``assign`` expression on
  test vectors and compares with a reference model, so a fault is a real change
  in behaviour, not a marker string;
* faults made by operator mutation, chosen by a seed;
* opaque execution, campaign and commit-message names, so nothing the engines
  read encodes the scenario class;
* ground truth returned separately (``world["truth"]``) and meant to be written
  to a different directory from the graph.  ``validation`` runs the engines in
  a separate process that is given only the graph file.

The records are real ``ava-evidence/1.0`` records from real processes.  The
design, the simulator and the faults are synthetic, and every score computed on
these histories says only how the rules behave on them.
"""
from __future__ import annotations

import ast
import hashlib
import json
import random
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ava_evidence import manifest as m

from ..ingest import design, records, rtl
from ..ingest import git as gitin
from ..store import GraphStore
from . import scenarios as SC

REPO_URL = "test://tinysoc"
DESIGN = "fixture/tinysoc@1"
ANNOTATION = "annotation:fixture-tinysoc@1"
TOOL = "tinysim"

EXPR = {"decode": "a", "alu_add": "a + b", "alu_sub": "a - b", "alu_and": "a & b",
        "shifter": "a << (b & 31)", "mul": "(a * b) & 0xFFFF", "agu": "a + b", "lsu": "a",
        "csr": "a | b"}
# mul carries a latent defect from the start: it truncates products to 16 bits.
# Odd seeds draw small operands and never expose it; even seeds can.

# test -> (modules in dataflow order, reference op, mnemonic, mismatch type, disassembly, word)
TESTS: Dict[str, Tuple[List[str], str, str, str, str, str]] = {
    "t-add": (["decode", "alu_add"], "add", "add", "REGMISMATCH", "add x5,x6,x7", "0x007302b3"),
    "t-addi": (["decode", "alu_add"], "add", "addi", "REGMISMATCH", "addi x5,x6,9", "0x00930293"),
    "t-sub": (["decode", "alu_sub"], "sub", "sub", "REGMISMATCH", "sub x5,x6,x7", "0x407302b3"),
    "t-and": (["decode", "alu_and"], "and", "and", "REGMISMATCH", "and x5,x6,x7", "0x007372b3"),
    "t-sll": (["decode", "shifter"], "sll", "sll", "REGMISMATCH", "sll x5,x6,x7", "0x007312b3"),
    "t-mul": (["decode", "mul"], "mul", "mul", "REGMISMATCH", "mul x5,x6,x7", "0x027302b3"),
    "t-lw": (["agu", "lsu"], "add", "lw", "MEMMISMATCH", "lw x5,4(x6)", "0x00432283"),
    "t-sw": (["agu", "lsu"], "add", "sw", "MEMMISMATCH", "sw x7,4(x6)", "0x00732223"),
    "t-csr": (["csr"], "or", "csrrw", "CSRMISMATCH", "csrrw x5,mscratch,x6", "0x340312f3"),
}
NAMES = sorted(TESTS)
MODULE_OF = {"add": "alu_add", "addi": "alu_add", "sub": "alu_sub", "and": "alu_and", "sll": "shifter",
             "mul": "mul", "lw": "lsu", "sw": "lsu", "csrrw": "csr"}
TOOL_FAILS = {"t-sll": "3.1"}            # a modelled simulator defect from tool 3.1 on

MUTATIONS = {"+": ["-", "^", "|"], "-": ["+", "^"], "&": ["|", "^"], "|": ["&", "^"], "<<": [">>"]}
EQUIVALENT = {"a + b": "b + a", "a & b": "b & a", "a | b": "b | a"}
COMPUTE = ["alu_add", "alu_sub", "alu_and", "shifter", "csr"]

CLASSES = ["regression", "benign_refactor", "docs_only", "tool_change", "config_change",
           "seed_dependent", "multiple", "unrelated_module", "dependent_module",
           "missing_provenance", "contradictory"]

SIM = r'''import ast, json, random, re, shutil, sys
M = (1 << 32) - 1
OPS = {ast.Add: lambda x, y: x + y, ast.Sub: lambda x, y: x - y, ast.Mult: lambda x, y: x * y,
       ast.BitAnd: lambda x, y: x & y, ast.BitOr: lambda x, y: x | y, ast.BitXor: lambda x, y: x ^ y,
       ast.LShift: lambda x, y: x << y, ast.RShift: lambda x, y: x >> y}
def ev(n, env):
    if isinstance(n, ast.Expression): return ev(n.body, env)
    if isinstance(n, ast.BinOp) and type(n.op) in OPS: return OPS[type(n.op)](ev(n.left, env), ev(n.right, env))
    if isinstance(n, ast.Name) and n.id in env: return env[n.id]
    if isinstance(n, ast.Constant) and isinstance(n.value, int): return n.value
    raise SystemExit("unsupported expression")
REF = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "and": lambda a, b: a & b,
       "or": lambda a, b: a | b, "sll": lambda a, b: a << (b & 31), "mul": lambda a, b: a * b}
spec = json.load(open("spec.json", encoding="utf-8"))
cfg = json.load(open("config.json", encoding="utf-8"))
tool = json.load(open("tool.json", encoding="utf-8"))
rng = random.Random(spec["seed"])
hi = 255 if spec["seed"] % 2 else M
vec = [(rng.randint(0, hi), rng.randint(0, hi)) for _ in range(16)] + ([(M, 1)] if cfg.get("check_overflow") else [])
exprs = []
for mod in spec["chain"]:
    text = open("_src/rtl/" + mod + ".sv", encoding="utf-8").read()
    exprs.append(ast.parse(re.search(r"assign y = (.*);", text).group(1), mode="eval"))
bad = False
for a, b in vec:
    x = a
    for e in exprs:
        x = ev(e, {"a": x, "b": b}) & M
    want = REF[spec["op"]](a, b)
    if x != want & M or (cfg.get("check_overflow") and want > M):
        bad = True
if tool.get("fails_from") and tool["version"] >= tool["fails_from"]:
    bad = True
shutil.copyfile("fail.json" if bad else "pass.json", "bug_report.json")
sys.exit(1 if bad else 0)
'''


def rtl_text(name: str, expr: str) -> str:
    return (f"module {name}(input [31:0] a, input [31:0] b, output [31:0] y);\n"
            f"  assign y = {expr};\nendmodule\n")


def _eval(expr: str, a: int, b: int) -> int:
    ops = {ast.Add: lambda x, y: x + y, ast.Sub: lambda x, y: x - y, ast.Mult: lambda x, y: x * y,
           ast.BitAnd: lambda x, y: x & y, ast.BitOr: lambda x, y: x | y, ast.BitXor: lambda x, y: x ^ y,
           ast.LShift: lambda x, y: x << y, ast.RShift: lambda x, y: x >> y}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BinOp):
            x, y = ev(n.left), ev(n.right)
            if isinstance(n.op, (ast.LShift, ast.RShift)) and not 0 <= y < 64:
                raise ValueError(f"shift by {y}")  # untrusted RTL: bound the work, never grow without limit
            return ops[type(n.op)](x, y)
        if isinstance(n, ast.Name):
            return {"a": a, "b": b}[n.id]
        if isinstance(n, ast.Constant) and isinstance(n.value, int) and 0 <= n.value < 2 ** 32:
            return n.value
        raise ValueError(f"unsupported expression node {type(n).__name__}")
    return ev(ast.parse(expr, mode="eval")) & 0xFFFFFFFF


def _mutants(expr: str) -> List[str]:
    out = []
    for op, repl in MUTATIONS.items():
        tok = f" {op} "
        if tok in expr:
            out += [expr.replace(tok, f" {r} ", 1) for r in repl]
    return out + [f"({expr}) + 1"]


def _differs(orig: str, mut: str) -> bool:
    probe = [(3, 5), (200, 7), (17, 0), (255, 255), (1, 31)]
    return any(_eval(orig, a, b) != _eval(mut, a, b) for a, b in probe)


def _oid(seed: int, *parts: Any) -> str:
    return hashlib.sha256("|".join(map(str, (seed,) + parts)).encode()).hexdigest()[:10]


def _report(test: str) -> Dict[str, Any]:
    _, _, _, mtype, dis, word = TESTS[test]
    saved = SC.FAILS.get(test)
    SC.FAILS[test] = (mtype, dis, word)
    try:
        return SC._report(test)
    finally:
        if saved is None:
            del SC.FAILS[test]
        else:
            SC.FAILS[test] = saved


def run_test(tmp: Path, repo: Path, eid: str, campaign: str, test: str, *, seed: int = 1,
             tool: str = "3.0", config: Optional[Dict[str, Any]] = None, disputed: bool = False,
             reproduces: Optional[Dict[str, Any]] = None, timeout: int = 60) -> Tuple[Dict[str, Any], Path]:
    """Run one test of the tinysoc design against the working tree of ``repo`` and
    return the sealed record and its run directory.  Used for the history and by
    the patch validation engine (with ``repo`` a patch worktree)."""
    chain, op = TESTS[test][0], TESTS[test][1]
    work = tmp / "runs" / eid
    if work.exists():
        shutil.rmtree(work)
    for mod in chain:
        SC._write(work / "_src" / "rtl" / f"{mod}.sv", (repo / "rtl" / f"{mod}.sv").read_text(encoding="utf-8"))
    SC._write(work / "spec.json", json.dumps({"chain": chain, "op": op, "seed": seed}))
    SC._write(work / "config.json", json.dumps(config or {}))
    SC._write(work / "tool.json", json.dumps({"version": tool, "fails_from": TOOL_FAILS.get(test)}))
    SC._write(work / "fail.json", json.dumps(_report(test), indent=1))
    SC._write(work / "pass.json", json.dumps(SC._pass_report(test), indent=1))
    SC._write(work / "sim.py", SIM)
    rec = m.new_record(activity="comparison", test_id=test, execution_id=eid, campaign_id=campaign,
                       seed=seed, test_config={"design": DESIGN, "bench": test, **(config or {})})
    rec = m.run_and_record(rec, ["{python}", "sim.py"], work,
                           inputs=["spec.json", "config.json", "tool.json", "fail.json", "pass.json", "sim.py"],
                           sources=[f"_src/rtl/{mod}.sv" for mod in chain], outputs=["bug_report.json"],
                           repo=repo, tools=[{"name": TOOL, "version": tool}], timeout=timeout)
    rec["source"]["repo"] = REPO_URL
    if reproduces:
        rec["reproduction"] = {"of": reproduces["execution_id"], "of_digest": reproduces["record_digest"]}
    if disputed:
        rec["independent_checks"] = [{"checker": "re-run on a second simulator (fixture)",
                                      "kind": "rerun", "result": "pass"}]
    return m.seal(rec), work


def _commit(repo: Path, files: Dict[str, str], day: int, subject: str = "update") -> str:
    for path, text in files.items():
        SC._write(repo / path, text)
    SC._git(repo, "add", "--", *files)
    SC._git(repo, "commit", "-q", "-m", subject, day=day)
    return SC._git(repo, "rev-parse", "HEAD")


def build(seed: int, tmp: Optional[Path] = None, classes: Optional[List[str]] = None) -> Dict[str, Any]:
    """Generate one history.  Returns {graph, repo, tmp, runs, campaigns, truth, ...}.

    ``truth`` holds the ground truth; keep it out of anything the engines read.
    Roughly 0.1 s per run; the full class list is about 210 runs."""
    rng = random.Random(seed)
    tmp = Path(tmp or tempfile.mkdtemp(prefix="ava-holdout-"))
    repo = tmp / "repo"
    repo.mkdir(parents=True)
    SC._git(repo, "init", "-q")
    SC._git(repo, "config", "core.autocrlf", "false")
    expr = dict(EXPR)
    day = 1
    shas = {"c0": _commit(repo, {f"rtl/{k}.sv": rtl_text(k, v) for k, v in expr.items()}
                          | {"README.md": "tinysoc\n"}, day, "initial")}
    runs: List[Tuple[Dict[str, Any], Path]] = []
    campaigns: List[Dict[str, Any]] = []
    truth: Dict[str, Any] = {"seed": seed, "design": DESIGN, "events": [], "rows": [], "failures": [],
                             "note": "synthetic ground truth; never give this to the engines"}
    order = list(classes or CLASSES)
    rng.shuffle(order)

    def campaign(tag: str, plan: List[Tuple[str, Dict[str, Any]]]) -> Dict[str, Any]:
        cid = "k-" + _oid(seed, tag)
        out = {"campaign": cid, "tag": tag, "commit": SC._git(repo, "rev-parse", "HEAD"), "runs": {}}
        for test, o in plan:
            n = o.get("n", 1)
            eid = "x-" + _oid(seed, tag, test, n)
            rep = None
            if o.get("reproduces"):
                rep = next(r for r, _ in runs if r["execution_id"] == out["runs"][(test, o["reproduces"])])
            if o.get("dirty"):
                SC._write(repo / o["dirty"][0], o["dirty"][1])
            try:
                rec, work = run_test(tmp, repo, eid, cid, test, seed=o.get("seed", 1), tool=o.get("tool", "3.0"),
                                     config=o.get("config"), disputed=o.get("disputed", False), reproduces=rep)
            finally:
                if o.get("dirty"):
                    SC._git(repo, "checkout", "--", o["dirty"][0])
            runs.append((rec, work))
            out["runs"][(test, n)] = eid
        campaigns.append(out)
        return out

    def outcome(c, test, n=1):
        eid = c["runs"].get((test, n))
        rec = next((r for r, _ in runs if r["execution_id"] == eid), None)
        return (rec.get("execution") or {}).get("outcome") if rec else None

    every = [(t, {}) for t in NAMES]
    prev = campaign("base", every)
    for i, cls in enumerate(order, 1):
        day += 1
        ev: Dict[str, Any] = {"index": i, "class": cls, "mutated": {}}
        files: Dict[str, str] = {}
        plan = [(t, {}) for t in NAMES]
        if cls in ("regression", "multiple", "unrelated_module", "dependent_module", "contradictory"):
            pool = {"regression": COMPUTE, "multiple": COMPUTE, "unrelated_module": ["decode"],
                    "dependent_module": ["agu"], "contradictory": ["csr"]}[cls]
            mods = rng.sample(pool, 2 if cls == "multiple" else 1)
            for mod in mods:
                mut = rng.choice([x for x in _mutants(expr[mod]) if _differs(expr[mod], x)])
                files[f"rtl/{mod}.sv"] = rtl_text(mod, mut)
                ev["mutated"][f"rtl/{mod}.sv"] = {"from": expr[mod], "to": mut}
            if cls == "contradictory":
                plan = [(t, {"disputed": True} if t == "t-csr" else {}) for t in NAMES]
        elif cls == "benign_refactor":
            mod = rng.choice([k for k in expr if expr[k] in EQUIVALENT])
            files[f"rtl/{mod}.sv"] = rtl_text(mod, EQUIVALENT[expr[mod]])
            ev["refactored"] = f"rtl/{mod}.sv"
        elif cls == "missing_provenance":
            mod = rng.choice(COMPUTE)
            mut = rng.choice([x for x in _mutants(expr[mod]) if _differs(expr[mod], x)])
            victims = [t for t in NAMES if mod in TESTS[t][0]]
            plan = [(t, {"dirty": (f"rtl/{mod}.sv", rtl_text(mod, mut))} if t in victims else {}) for t in NAMES]
            ev["uncommitted"] = {f"rtl/{mod}.sv": {"from": expr[mod], "to": mut}}
        elif cls == "tool_change":
            plan = [(t, {"tool": "3.1"}) for t in NAMES]
        elif cls == "config_change":
            plan = [(t, {"config": {"check_overflow": True}} if t == "t-add" else {}) for t in NAMES]
        elif cls == "seed_dependent":
            plan = [(t, {}) for t in NAMES] + [("t-mul", {"seed": 2, "n": 2})]
        if not files:
            files = {"README.md": f"tinysoc\n\nrevision {i}\n"}
        sha = _commit(repo, files, day)
        ev["commit"] = sha
        ev["files"] = sorted(files)
        if cls in ("regression", "multiple", "unrelated_module", "dependent_module") and rng.random() < 0.5:
            plan.append(("__repro__", {}))
        real = [p for p in plan if p[0] != "__repro__"]
        cur = campaign(f"event-{i}", real)
        if len(real) != len(plan):
            failing = [t for t in NAMES if outcome(cur, t) == "fail"]
            if failing:
                t = rng.choice(failing)
                orig = next(r for r, _ in runs if r["execution_id"] == cur["runs"][(t, 1)])
                eid = "x-" + _oid(seed, cur["tag"], t, 2)
                rec, work = run_test(tmp, repo, eid, cur["campaign"], t, reproduces=orig)
                runs.append((rec, work))
                cur["runs"][(t, 2)] = eid
                ev["reproduced"] = t
        ev["campaign"] = cur["campaign"]
        # ground truth for each test row (previous campaign -> this one)
        for t in NAMES:
            a, b = outcome(prev, t), outcome(cur, t)
            reads = {f"rtl/{x}.sv" for x in TESTS[t][0]}
            committed = bool(reads & set(ev["mutated"]))
            clean = not (cls == "contradictory" and t == "t-csr") and not (
                cls == "missing_provenance" and reads & set(ev.get("uncommitted", {})))
            regression = a == "pass" and b == "fail" and committed and clean
            truth["rows"].append({"base": prev["campaign"], "new": cur["campaign"], "test": t,
                                  "outcomes": [a, b], "regression": regression, "class": cls})
            for n in (1, 2):
                if outcome(cur, t, n) != "fail":
                    continue
                if not clean:
                    kind, commit = "abstain", None
                elif committed:
                    kind, commit = "commit", sha
                elif cls in ("tool_change", "config_change", "seed_dependent"):
                    kind, commit = "environment", None
                else:
                    kind, commit = "unknown", None
                truth["failures"].append({"execution": cur["runs"][(t, n)], "test": t, "class": cls,
                                          "expected": kind, "commit": commit})
        truth["events"].append(ev)
        # restore the design and record a clean campaign, so the next event starts from all-pass
        day += 1
        if ev["mutated"]:
            _commit(repo, {p: rtl_text(Path(p).stem, expr[Path(p).stem]) for p in ev["mutated"]}, day)
        elif cls == "benign_refactor":
            expr[Path(ev["refactored"]).stem] = EQUIVALENT[expr[Path(ev["refactored"]).stem]]
            _commit(repo, {"README.md": f"tinysoc\n\nrevision {i}b\n"}, day)
        else:
            _commit(repo, {"README.md": f"tinysoc\n\nrevision {i}b\n"}, day)
        fix = campaign(f"restore-{i}", every)
        for t in NAMES:
            a, b = outcome(cur, t), outcome(fix, t)
            truth["rows"].append({"base": cur["campaign"], "new": fix["campaign"], "test": t,
                                  "outcomes": [a, b], "regression": False, "class": f"restore:{cls}"})
        prev = fix
    g = ingest(runs, repo)
    return {"graph": g, "repo": repo, "tmp": tmp, "runs": runs, "campaigns": campaigns, "truth": truth,
            "seed": seed}


def make_runner(rundir: Path):
    """A patch-validation runner for tinysoc: runs one test against a worktree.

    Run directories go under ``rundir``, never inside the worktree, so the tree
    stays clean and every record keeps dirty=False."""
    rundir = Path(rundir)

    def run(tree: Path, test: str, eid: str, setup: Dict[str, Any]) -> Tuple[Dict[str, Any], Path]:
        cfg = {k: v for k, v in (setup.get("config") or {}).items() if k not in ("design", "bench")}
        tool = (setup.get("tools") or {}).get(TOOL, "3.0")
        return run_test(rundir, Path(tree), eid, "k-validate", test, seed=setup.get("seed") or 1,
                        tool=tool, config=cfg or None)
    return run


def elaborate(tree: Path, files: List[str]) -> Dict[str, Any]:
    """The tinysoc front end: each modified module must hold one ``module <name>`` whose
    name matches its file, and one ``assign y = <expr>;`` the fixture simulator can parse.
    This is the design's own elaboration, not an HDL tool's."""
    import re
    problems = []
    for f in files:
        text = (Path(tree) / f).read_text(encoding="utf-8")
        mods = re.findall(r"^module (\w+)\(", text, flags=re.M)
        if mods != [Path(f).stem]:
            problems.append(f"{f}: modules {mods}, expected [{Path(f).stem}]")
            continue
        m = re.findall(r"assign y = (.*);", text)
        if len(m) != 1:
            problems.append(f"{f}: {len(m)} assign statements")
            continue
        try:
            _eval(m[0], 3, 5)
        except Exception as e:  # noqa: BLE001 - any parse or evaluation error is a front-end failure
            problems.append(f"{f}: {type(e).__name__}: {e}")
    return {"executed": True, "ok": not problems, "tool": "tinysoc front end (fixture)",
            "detail": "; ".join(problems) or f"{len(files)} file(s) parsed"}


def ingest(runs: List[Tuple[Dict[str, Any], Path]], repo: Path, upto: Optional[int] = None) -> GraphStore:
    """Build the graph from the first ``upto`` runs (all by default)."""
    g = GraphStore()
    rtl.ingest_rtl(g, REPO_URL, rtl.scan_tree(repo))
    gitin.ingest_commits(g, REPO_URL, gitin.read_log(repo))
    new = []
    for rec, work in runs[:upto]:
        res = records.ingest_record(g, rec, work)
        if res.status != "ingested":
            raise RuntimeError(f"holdout record {rec['execution_id']} not ingested: {res}")
        new.append(g.find("Execution", id=rec["execution_id"]))
    gitin.link_sources(g, repo, REPO_URL, new)
    design.annotate_failures(g, repo=REPO_URL, design=DESIGN, module_of=MODULE_OF, provenance=ANNOTATION)
    return g


def cleanup(world: Dict[str, Any]) -> None:
    shutil.rmtree(world["tmp"], ignore_errors=True)
