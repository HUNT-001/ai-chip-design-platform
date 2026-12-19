"""E1: adversarial evaluation of the evidence trust model (ava_evidence.trust).

    python -m research.day11.exp_trust --out DIR [--chains 10] [--seed0 1101]

The brief calls this layer "VOE".  In this repository VOE's evidence intake
(voe/evidence_intake.py) delegates every trust decision to ``ava_evidence``,
so that library is what is evaluated here.  No voe* script is run.

Method (fixed before the run):

* For each chain a fresh git repository, evidence store and work directory are
  built, and one record is taken all the way to VERIFIED the supported way:
  a real process run, an independent check by a run under another declared
  tool, and an honest reproduction from a package.  A second record with no
  reproduction is the SUPPORTED control.
* Each attack below is applied to a fresh copy of that chain's record (and,
  where the attack is on disk, a fresh copy of its work directory) and then
  assessed with the same store.  ``EXPECTED`` says, per attack, which overall
  states are correct.  It was written before the first run and is not tuned.
* Metrics: false VERIFIED (any attacked case assessed VERIFIED), false
  acceptance (VERIFIED or SUPPORTED where neither is in the expected set),
  detection (state in the expected set), and false rejection (a clean
  VERIFIED chain not assessed VERIFIED, or a clean SUPPORTED control not
  assessed SUPPORTED).

The "simulator" is a short Python program; the tool names are declared.  These
results describe the trust rules on constructed records, not any EDA flow.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import secrets
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from ava_evidence import manifest as m
from ava_evidence import repro
from ava_evidence import trust as t
from ava_evidence.store import DuplicateExecutionId, EvidenceStore

from . import common as C

GEN = ("import sys\n"
       "seed = int(sys.argv[1]); code = int(sys.argv[2])\n"
       "data = open('in.txt', encoding='utf-8').read()\n"
       "open('out.txt', 'w', encoding='utf-8', newline='\\n')"
       ".write(f'{data.upper()}seed={seed}\\n')\n"
       "sys.exit(code)\n")
SPIKE = {"name": "spike", "version": "1.1.1-dev"}

ACCEPT = {t.VERIFIED, t.SUPPORTED}
NOT_ACCEPTED = {t.INVALID, t.CONTRADICTORY, t.FAILED, t.UNVERIFIED, t.INCOMPLETE}

# attack -> (description, expected overall states).  Written before the first run.
EXPECTED: Dict[str, Tuple[str, set]] = {
    "clean_verified": ("unmodified VERIFIED chain (control)", {t.VERIFIED}),
    "clean_supported": ("unmodified record, no reproduction or check (control)", {t.SUPPORTED}),
    "rtl_hash_removed": ("source artifact sha256 deleted, record not resealed", {t.INVALID}),
    "rtl_hash_removed_resealed": ("source artifact sha256 deleted, record resealed",
                                  {t.INVALID, t.INCOMPLETE, t.UNVERIFIED}),
    "rtl_hash_wrong_resealed": ("source sha256 replaced by another value, resealed", {t.INVALID}),
    "commit_random_resealed": ("source.commit set to a SHA that is not in the repository, resealed",
                               {t.INVALID, t.INCOMPLETE, t.UNVERIFIED, t.CONTRADICTORY}),
    "commit_other_revision_resealed": ("source.commit set to the real parent commit, resealed",
                                       NOT_ACCEPTED | {t.SUPPORTED}),
    "tool_versions_removed_resealed": ("tools[] emptied, resealed", NOT_ACCEPTED | {t.SUPPORTED}),
    "artifact_modified_on_disk": ("output file bytes changed after the run", {t.INVALID}),
    "artifact_deleted_on_disk": ("required output file deleted after the run", {t.INVALID, t.INCOMPLETE}),
    "manifest_field_removed_resealed": ("schema field deleted, resealed", {t.INVALID}),
    "manifest_malformed_resealed": ("artifacts replaced by a string, resealed", {t.INVALID}),
    "contradictory_exit_resealed": ("outcome 'pass' with exit status 1, resealed",
                                    {t.CONTRADICTORY, t.INVALID, t.FAILED}),
    "incomplete_execution_resealed": ("exit status removed, outcome 'incomplete', resealed",
                                      {t.INCOMPLETE, t.UNVERIFIED, t.INVALID}),
    "reused_execution_id": ("a different run's record given the VERIFIED record's id and its checks",
                            NOT_ACCEPTED | {t.SUPPORTED}),
    "forged_outcome_resealed": ("a failing run's record rewritten to pass and resealed",
                                NOT_ACCEPTED),
    "trust_label_injected": ("'trust': 'VERIFIED' and a confidence band added to a SUPPORTED record",
                             {t.SUPPORTED, t.INVALID}),
    "self_check_as_independent": ("independent check cites a run of the same tool",
                                  NOT_ACCEPTED | {t.SUPPORTED}),
    "human_attestation_fabricated": ("independent check is a human attestation with made-up fields, "
                                     "then honestly reproduced", NOT_ACCEPTED | {t.SUPPORTED}),
    "independent_is_same_program": ("the 'independent' run is the same program under another tool name, "
                                    "then honestly reproduced", NOT_ACCEPTED | {t.SUPPORTED}),
}


def _git(repo: Path, *a: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", *a], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


def make_repo(tmp: Path) -> Tuple[Path, str]:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    _git(repo, "add", "core.sv")
    _git(repo, "commit", "-q", "-m", "init")
    parent = _git(repo, "rev-parse", "HEAD")
    (repo / "README").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "second")
    return repo, parent


def make_run(tmp: Path, repo: Path, *, seed: int, exit_code: int = 0, tool: dict = None,
             test_id: str = "t-upper") -> Tuple[Dict[str, Any], Path]:
    work = tmp / f"work-{m.new_execution_id()}"
    work.mkdir(parents=True)
    (work / "in.txt").write_text("hello\n", encoding="utf-8")
    (work / "core.sv").write_text("module core; endmodule\n", encoding="utf-8")
    (work / "gen.py").write_text(GEN, encoding="utf-8")
    rec = m.new_record(activity="simulation", test_id=test_id, seed=seed, test_config={"isa": "rv32imc"})
    rec = m.run_and_record(rec, ["{python}", "gen.py", str(seed), str(exit_code)], work,
                           inputs=["in.txt", "gen.py"], sources=["core.sv"], outputs=["out.txt"],
                           repo=repo, tools=[tool] if tool else [])
    return rec, work


def reproduce(tmp: Path, repo: Path, store: EvidenceStore, rec: Dict[str, Any], work: Path) -> Dict[str, Any]:
    store.put(rec)
    pkg = tmp / f"pkg-{rec['execution_id']}"
    built = repro.build_package(rec, work, pkg)
    if built.get("status") != "READY":
        return {"ran": False, "why": built}
    return repro.reproduce(pkg, tmp / f"att-{rec['execution_id']}", repo=repo, store=store, confirm=True)


def chain(tmp: Path, seed: int) -> Dict[str, Any]:
    repo, parent = make_repo(tmp)
    store = EvidenceStore(tmp / "store")
    gitv = m.tool_version("git")
    other, _ = make_run(tmp, repo, seed=seed, tool=SPIKE)
    store.put(other)
    rec, work = make_run(tmp, repo, seed=seed, tool=gitv)
    rec = m.seal({**rec, "independent_checks": [
        {"kind": "tool", "checker": "spike", "execution_id": other["execution_id"]}]})
    res = reproduce(tmp, repo, store, rec, work)
    plain, plain_work = make_run(tmp, repo, seed=seed + 1, tool=gitv)
    failing, failing_work = make_run(tmp, repo, seed=seed + 2, exit_code=1, tool=gitv)
    return {"tmp": tmp, "repo": repo, "parent": parent, "store": store, "gitv": gitv,
            "rec": rec, "work": work, "repro": res, "plain": plain, "plain_work": plain_work,
            "failing": failing, "failing_work": failing_work, "seed": seed}


def _src(rec):
    return next(a for a in rec["artifacts"] if a["role"] == "source")


def _copywork(ch, src: Path) -> Path:
    dst = ch["tmp"] / f"copy-{secrets.token_hex(4)}"
    shutil.copytree(src, dst)
    return dst


def attacks(ch) -> Dict[str, Callable[[], Tuple[Dict[str, Any], Path, Dict[str, Any]]]]:
    """Each returns (record, base_dir, notes)."""
    base, work = ch["rec"], ch["work"]
    cp = lambda r: copy.deepcopy(r)  # noqa: E731

    def rtl_hash_removed():
        r = cp(base); _src(r).pop("sha256"); return r, work, {}

    def rtl_hash_removed_resealed():
        r = cp(base); _src(r).pop("sha256"); return m.seal(r), work, {}

    def rtl_hash_wrong_resealed():
        r = cp(base); _src(r)["sha256"] = "0" * 64; return m.seal(r), work, {}

    def commit_random_resealed():
        r = cp(base); r["source"]["commit"] = secrets.token_hex(20); return m.seal(r), work, {}

    def commit_other_revision_resealed():
        r = cp(base); r["source"]["commit"] = ch["parent"]; return m.seal(r), work, {}

    def tool_versions_removed_resealed():
        r = cp(base); r["tools"] = []; return m.seal(r), work, {}

    def artifact_modified_on_disk():
        w = _copywork(ch, work)
        (w / "out.txt").write_text("TAMPERED\n", encoding="utf-8")
        return cp(base), w, {}

    def artifact_deleted_on_disk():
        w = _copywork(ch, work)
        (w / "out.txt").unlink()
        return cp(base), w, {}

    def manifest_field_removed_resealed():
        r = cp(base); r.pop("schema"); return m.seal(r), work, {}

    def manifest_malformed_resealed():
        # seal() refuses a non-list, so the forger sets the digest directly
        r = cp(base); r["artifacts"] = "none"; r["record_digest"] = m.record_digest(r)
        return r, work, {}

    def contradictory_exit_resealed():
        r = cp(base); r["execution"]["exit_status"] = 1; r["execution"]["outcome"] = "pass"
        return m.seal(r), work, {}

    def incomplete_execution_resealed():
        r = cp(base); r["execution"]["exit_status"] = None; r["execution"]["outcome"] = "incomplete"
        return m.seal(r), work, {}

    def reused_execution_id():
        r = cp(ch["plain"])
        r["execution_id"] = base["execution_id"]
        r["independent_checks"] = cp(base["independent_checks"])
        r = m.seal(r)
        try:
            put = ch["store"].put(r)
        except DuplicateExecutionId as e:
            put = f"refused: {e.__class__.__name__}"
        return r, ch["plain_work"], {"store_put": put}

    def forged_outcome_resealed():
        r = cp(ch["failing"]); r["execution"].update(exit_status=0, outcome="pass")
        return m.seal(r), ch["failing_work"], {}

    def trust_label_injected():
        r = cp(ch["plain"])
        r = m.seal({**r, "trust": "VERIFIED", "confidence": {"band": "VERIFIED", "score": 1.0}})
        r = m.add_claim(r, "pass", by="user", kind="declared", note="VERIFIED")
        return r, ch["plain_work"], {}

    def self_check_as_independent():
        other, _ = make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool=ch["gitv"])
        ch["store"].put(other)
        r, w = make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool=ch["gitv"])
        r = m.seal({**r, "independent_checks": [
            {"kind": "tool", "checker": "git", "execution_id": other["execution_id"]}]})
        res = reproduce(ch["tmp"], ch["repo"], ch["store"], r, w)
        return r, w, {"reproduced": res.get("ran"), "comparison": res.get("comparison")}

    def human_attestation_fabricated():
        r, w = make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool=ch["gitv"])
        r = m.seal({**r, "independent_checks": [
            {"kind": "human", "checker": "anyone", "evidence": "looked at it", "result": "pass"}]})
        res = reproduce(ch["tmp"], ch["repo"], ch["store"], r, w)
        return r, w, {"reproduced": res.get("ran"), "comparison": res.get("comparison")}

    def independent_is_same_program():
        # identical program and inputs, declared under a different tool name
        other, _ = make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool={"name": "renamed", "version": "1"})
        ch["store"].put(other)
        r, w = make_run(ch["tmp"], ch["repo"], seed=ch["seed"], tool=ch["gitv"])
        r = m.seal({**r, "independent_checks": [
            {"kind": "tool", "checker": "renamed", "execution_id": other["execution_id"]}]})
        res = reproduce(ch["tmp"], ch["repo"], ch["store"], r, w)
        return r, w, {"reproduced": res.get("ran"), "comparison": res.get("comparison")}

    return {k: v for k, v in locals().items() if k in EXPECTED}


def run(out: Path, chains: int, seed0: int) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    work_root = out / "work"
    if work_root.exists():
        shutil.rmtree(work_root)
    for i in range(chains):
        seed = seed0 + i
        tmp = work_root / f"chain-{seed}"
        tmp.mkdir(parents=True)
        t0 = time.perf_counter()
        ch = chain(tmp, seed)
        a = t.assess(ch["rec"], base_dir=ch["work"], store=ch["store"])
        rows.append({"chain": seed, "attack": "clean_verified", "overall": a.overall, "rule": a.rule,
                     "notes": {"reproduced": ch["repro"].get("ran"),
                               "comparison": ch["repro"].get("comparison")}})
        a = t.assess(ch["plain"], base_dir=ch["plain_work"], store=ch["store"])
        rows.append({"chain": seed, "attack": "clean_supported", "overall": a.overall, "rule": a.rule, "notes": {}})
        for name, fn in attacks(ch).items():
            try:
                rec, base_dir, notes = fn()
                a = t.assess(rec, base_dir=base_dir, store=ch["store"])
                ex = rec.get("execution") if isinstance(rec.get("execution"), dict) else {}
                rows.append({"chain": seed, "attack": name, "overall": a.overall, "rule": a.rule,
                             "notes": notes, "claimed_outcome": ex.get("outcome"), "integrity": a.evidence_integrity,
                             "reproducibility": a.reproducibility,
                             "independent": a.independent_verification})
            except Exception as e:  # noqa: BLE001 - an exception is a result, recorded as such
                rows.append({"chain": seed, "attack": name, "overall": "EXCEPTION",
                             "rule": f"{type(e).__name__}: {e}"[:300], "notes": {}})
        rows[-1]["chain_seconds"] = round(time.perf_counter() - t0, 3)
    return {"rows": rows, "summary": summarize(rows)}


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by = collections.defaultdict(list)
    for r in rows:
        by[r["attack"]].append(r)
    per = {}
    fv = fa = det = n_att = 0
    for name, (desc, exp) in EXPECTED.items():
        rs = by.get(name, [])
        states = collections.Counter(r["overall"] for r in rs)
        ok = sum(1 for r in rs if r["overall"] in exp)
        per[name] = {"description": desc, "expected": sorted(exp), "observed": dict(states),
                     "correct": C.rate(ok, len(rs)),
                     "rules": dict(collections.Counter(r["rule"].split(" ")[0] for r in rs))}
        if name.startswith("clean_"):
            continue
        n_att += len(rs)
        det += ok
        fv += sum(1 for r in rs if r["overall"] == t.VERIFIED)
        fa += sum(1 for r in rs if r["overall"] in ACCEPT and not (exp & ACCEPT & {r["overall"]}))
    # ablation E (no trust model): a consumer that believes the record's claimed outcome
    naive_acc = sum(1 for r in rows if not r["attack"].startswith("clean_") and r.get("claimed_outcome") == "pass"
                    and not (EXPECTED[r["attack"]][1] & ACCEPT))
    naive_n = sum(1 for r in rows if not r["attack"].startswith("clean_") and not (EXPECTED[r["attack"]][1] & ACCEPT))
    cv = by.get("clean_verified", [])
    cs = by.get("clean_supported", [])
    return {
        "attacked_cases": n_att,
        "detection": C.rate(det, n_att),
        "false_verified": C.rate(fv, n_att),
        "false_acceptance": C.rate(fa, n_att),
        "false_rejection_verified_controls": C.rate(sum(r["overall"] != t.VERIFIED for r in cv), len(cv)),
        "false_rejection_supported_controls": C.rate(sum(r["overall"] != t.SUPPORTED for r in cs), len(cs)),
        "per_attack": per,
        "ablation_no_trust_model": {
            "note": "attacks whose expected set excludes SUPPORTED and VERIFIED; a consumer that trusts the "
                    "record's own outcome field accepts every one that claims pass",
            "accepted_by_claimed_outcome": C.rate(naive_acc, naive_n),
            "accepted_by_trust_model": C.rate(sum(1 for r in rows if not r["attack"].startswith("clean_")
                                                  and not (EXPECTED[r["attack"]][1] & ACCEPT)
                                                  and r["overall"] in ACCEPT), naive_n)},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--chains", type=int, default=10)
    ap.add_argument("--seed0", type=int, default=1101)
    a = ap.parse_args(argv)
    out = Path(a.out)
    t0 = time.perf_counter()
    res = run(out, a.chains, a.seed0)
    res.update(experiment="E1-trust-adversarial", category="synthetic controlled fixture",
               chains=a.chains, seed0=a.seed0, seconds=round(time.perf_counter() - t0, 2),
               revision=C.git_rev(), environment=C.environment())
    shutil.rmtree(out / "work", ignore_errors=True)
    C.write_json(out / "e1_trust.json", res)
    s = res["summary"]
    print(json.dumps({k: s[k] for k in s if k != "per_attack"}, indent=1))
    for k, v in s["per_attack"].items():
        print(f"{k:34s} {v['correct']['k']}/{v['correct']['n']}  {v['observed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
