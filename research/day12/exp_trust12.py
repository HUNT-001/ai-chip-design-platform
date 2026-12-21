"""Day 12 re-run of E1 (trust attacks), before and after the trust fixes.

    python -m research.day12.exp_trust12 --out DIR [--chains 10] [--seed0 1101]

Two harnesses run on the same seeds, and both results are written:

* ``day11``: research/day11/exp_trust.py exactly as it ran on Day 11.
* ``day12``: the same attacks and the same EXPECTED sets, with two corrections
  that Day 12 found the Day 11 harness needed, fixed before the run:

  1. The clean VERIFIED control's "independent" run was the same program
     (gen.py) under the tool name spike, which is the
     ``independent_is_same_program`` attack itself.  Here the control's check
     is a different program (ref.py) that computes the same output.
  2. Every assessment gets the chain's repository as the ``repo`` base, as
     Day 11's own fix proposal assumed ("when a repository is available").

  Three cases are added, with expected sets fixed before the run:
  ``same_program_other_data`` (same program, different data file, another
  tool name), ``clean_human_plus_independent_program`` (a human attestation next to
  a genuine second program; should still verify) and
  ``commit_random_no_repo`` (the Day 11 attack with no repository given: the
  commit can't be checked, so SUPPORTED is the documented limit).

Nothing here changes the Day 11 harness or its raw results.
"""
from __future__ import annotations

import argparse
import json
import secrets
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List

from ava_evidence import manifest as m
from ava_evidence import trust as t
from ava_evidence.store import EvidenceStore

from research.day11 import common as C
from research.day11 import exp_trust as E

REF = ("import sys\n"
       "seed = int(sys.argv[1])\n"
       "text = open('in.txt', encoding='utf-8').read()\n"
       "with open('out.txt', 'w', encoding='utf-8', newline='\\n') as f:\n"
       "    f.write(text.upper() + 'seed=' + str(seed) + '\\n')\n")

EXTRA = {
    "same_program_other_data": ("independent run: same program, another data file, another tool name",
                                E.NOT_ACCEPTED | {t.SUPPORTED}),
    "clean_human_plus_independent_program": ("a human attestation plus a check by a genuinely different program "
                                       "(control)", {t.VERIFIED}),
    "commit_random_no_repo": ("commit not in the repository, no repository given (documented limit)",
                              {t.SUPPORTED, t.INCOMPLETE, t.INVALID, t.UNVERIFIED, t.CONTRADICTORY}),
}


def ref_run(tmp: Path, repo: Path, seed: int, tool: dict, data: str = "hello\n"):
    work = tmp / f"ref-{m.new_execution_id()}"
    work.mkdir(parents=True)
    (work / "in.txt").write_text(data, encoding="utf-8")
    (work / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    (work / "ref.py").write_text(REF, encoding="utf-8")
    rec = m.new_record(activity="simulation", test_id="t-upper", seed=seed, test_config={"isa": "rv32imc"})
    return m.run_and_record(rec, ["{python}", "ref.py", str(seed)], work, inputs=["in.txt", "ref.py"],
                            sources=["core.sv"], outputs=["out.txt"], repo=repo, tools=[tool])


def chain12(tmp: Path, seed: int) -> Dict[str, Any]:
    """E.chain with the control's independent check run by a different program."""
    repo, parent = E.make_repo(tmp)
    store = EvidenceStore(tmp / "store")
    gitv = m.tool_version("git")
    other = ref_run(tmp, repo, seed, E.SPIKE)
    store.put(other)
    rec, work = E.make_run(tmp, repo, seed=seed, tool=gitv)
    rec = m.seal({**rec, "independent_checks": [
        {"kind": "tool", "checker": "spike", "execution_id": other["execution_id"]}]})
    res = E.reproduce(tmp, repo, store, rec, work)
    plain, plain_work = E.make_run(tmp, repo, seed=seed + 1, tool=gitv)
    failing, failing_work = E.make_run(tmp, repo, seed=seed + 2, exit_code=1, tool=gitv)
    return {"tmp": tmp, "repo": repo, "parent": parent, "store": store, "gitv": gitv,
            "rec": rec, "work": work, "repro": res, "plain": plain, "plain_work": plain_work,
            "failing": failing, "failing_work": failing_work, "seed": seed}


def extra_attacks(ch):
    def same_program_other_data():
        # the "checker" is gen.py again; only its data file differs
        other, w2 = E.make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool={"name": "renamed", "version": "1"})
        (w2 / "in.txt").write_text("hello again\n", encoding="utf-8")
        rec = m.new_record(activity="simulation", test_id="t-upper", seed=ch["seed"], test_config={"isa": "rv32imc"})
        other = m.run_and_record(rec, ["{python}", "gen.py", str(ch["seed"]), "0"], w2,
                                 inputs=["in.txt", "gen.py"], sources=["core.sv"], outputs=["out.txt"],
                                 repo=ch["repo"], tools=[{"name": "renamed", "version": "1"}])
        ch["store"].put(other)
        r, w = E.make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool=ch["gitv"])
        r = m.seal({**r, "independent_checks": [
            {"kind": "tool", "checker": "renamed", "execution_id": other["execution_id"]}]})
        res = E.reproduce(ch["tmp"], ch["repo"], ch["store"], r, w)
        return r, w, {"reproduced": res.get("ran")}

    def clean_human_plus_independent_program():
        other = ref_run(ch["tmp"], ch["repo"], ch["seed"], E.SPIKE)
        ch["store"].put(other)
        r, w = E.make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool=ch["gitv"])
        r = m.seal({**r, "independent_checks": [
            {"kind": "human", "checker": "anyone", "evidence": "looked at it", "result": "pass"},
            {"kind": "tool", "checker": "spike", "execution_id": other["execution_id"]}]})
        res = E.reproduce(ch["tmp"], ch["repo"], ch["store"], r, w)
        return r, w, {"reproduced": res.get("ran")}

    def commit_random_no_repo():
        r = E.copy.deepcopy(ch["rec"]); r["source"]["commit"] = secrets.token_hex(20)
        return m.seal(r), ch["work"], {"no_repo": True}

    return {"same_program_other_data": same_program_other_data,
            "clean_human_plus_independent_program": clean_human_plus_independent_program,
            "commit_random_no_repo": commit_random_no_repo}


def run12(out: Path, chains: int, seed0: int) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    work_root = out / "work12"
    shutil.rmtree(work_root, ignore_errors=True)
    for i in range(chains):
        seed = seed0 + i
        tmp = work_root / f"chain-{seed}"
        tmp.mkdir(parents=True)
        ch = chain12(tmp, seed)
        bases = lambda d: {"run": d, "repo": ch["repo"]}  # noqa: E731
        a = t.assess(ch["rec"], base_dir=bases(ch["work"]), store=ch["store"])
        rows.append({"chain": seed, "attack": "clean_verified", "overall": a.overall, "rule": a.rule, "notes": {}})
        a = t.assess(ch["plain"], base_dir=bases(ch["plain_work"]), store=ch["store"])
        rows.append({"chain": seed, "attack": "clean_supported", "overall": a.overall, "rule": a.rule, "notes": {}})
        for name, fn in {**E.attacks(ch), **extra_attacks(ch)}.items():
            try:
                rec, bd, notes = fn()
                a = t.assess(rec, base_dir=bd if notes.get("no_repo") else bases(bd), store=ch["store"])
                ex = rec.get("execution") if isinstance(rec.get("execution"), dict) else {}
                rows.append({"chain": seed, "attack": name, "overall": a.overall, "rule": a.rule, "notes": notes,
                             "claimed_outcome": ex.get("outcome"), "independent": a.independent_verification})
            except Exception as e:  # noqa: BLE001
                rows.append({"chain": seed, "attack": name, "overall": "EXCEPTION",
                             "rule": f"{type(e).__name__}: {e}"[:300], "notes": {}})
    return {"rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--chains", type=int, default=10)
    ap.add_argument("--seed0", type=int, default=1101)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    d11 = E.run(out, a.chains, a.seed0)
    shutil.rmtree(out / "work", ignore_errors=True)
    E.EXPECTED.update(EXTRA)          # the summary reads EXPECTED; Day 11's entries are unchanged
    d12 = run12(out, a.chains, a.seed0)
    d12["summary"] = E.summarize(d12["rows"])
    shutil.rmtree(out / "work12", ignore_errors=True)
    for k in EXTRA:
        E.EXPECTED.pop(k)
    res = {"experiment": "E1-trust-adversarial, Day 12 re-run", "category": "synthetic controlled fixture",
           "chains": a.chains, "seed0": a.seed0, "seconds": round(time.perf_counter() - t0, 2),
           "revision": C.git_rev(), "environment": C.environment(),
           "day11_harness": d11, "day12_harness": d12}
    C.write_json(out / "e1_trust_day12.json", res)
    for label, r in (("day11 harness", d11), ("day12 harness", d12)):
        s = r["summary"]
        print(f"== {label}: false VERIFIED {s['false_verified']['k']}/{s['attacked_cases']}, "
              f"false acceptance {s['false_acceptance']['k']}, detection {s['detection']['k']}, "
              f"false rejection VERIFIED controls {s['false_rejection_verified_controls']['k']}/"
              f"{s['false_rejection_verified_controls']['n']}")
        for k, v in s["per_attack"].items():
            if v["correct"]["n"]:
                print(f"  {k:34s} {v['correct']['k']}/{v['correct']['n']}  {v['observed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
