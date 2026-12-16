"""
AGENT_H/confidence_scorer.py
=============================
T12 — Formalized Verification Confidence Score

Aggregates verification evidence from all agents (A–L + H) into a single
scalar [0.0, 1.0] that says how much evidence the run produced and how good it
was.  It is an evidence-strength summary, not a probability that the RTL is
correct and not a sign-off: the run's verdict (completed / failed /
incomplete) is the gate, and the band can never claim more than the verdict.

Scoring model
-------------
The score is a weighted arithmetic mean over the *active* evidence sources,
the ones whose report exists:

  score = Σ w_i × s_i / Σ w_i   (for all active evidence sources i)

A source whose report is missing contributes nothing, not a default.  The
mismatch rate is a source only when commits were compared (total_commits > 0).

Evidence sources and their weights:

  Source                  Weight  Description
  ─────────────────────── ──────  ──────────────────────────────────────────
  coverage_completeness   0.30    Line/branch/toggle coverage vs thresholds
  mismatch_rate           0.25    (1 - bugs/commits) across all runs
  intent_checks           0.15    Fraction of intent specs passing
  formal_depth            0.10    BMC depth achieved by Agent L
  cdc_clean               0.05    0 HIGH CDC violations
  equiv_verified          0.10    Equivalence check passed
  perf_healthy            0.05    No performance regressions
  tests_generated         0.03    Causal tests written / 30 (capped)
  minimizer_coverage      0.02    Minimization runs / distinct mismatch classes

The weights are set by hand and have not been calibrated against outcomes.

Evidence bands (from the score alone):
  ≥ 0.90  → VERIFIED    (strong evidence, every active source near clean)
  ≥ 0.70  → HIGH        (good evidence, minor gaps)
  ≥ 0.50  → MEDIUM      (partial evidence, more testing advised)
  ≥ 0.30  → LOW         (significant gaps)
  < 0.30  → CRITICAL    (major functional issues present)

The reported band is then capped (see `apply_verdict`):
  verdict failed                         → CRITICAL
  verdict incomplete                     → INCOMPLETE
  no active source                       → INSUFFICIENT_EVIDENCE
  fewer than MIN_ACTIVE_SOURCES active,
  and the evidence band is MEDIUM or up  → INSUFFICIENT_EVIDENCE
  active sources carry less than
  MIN_ACTIVE_WEIGHT_SHARE of the weight,
  and the evidence band is MEDIUM or up  → INSUFFICIENT_EVIDENCE
A skipped report is not a source: it observed nothing (#161).
The uncapped band stays in the report as `evidence_band`.

Usage
-----
  from AGENT_H.confidence_scorer import ConfidenceScorer

  scorer = ConfidenceScorer(run_dir=Path("rundir"))
  report = scorer.compute()
  print(report["score"], report["band"])
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

if __package__:
    from .manifest_merge import commit_manifest, snapshot_manifest
else:
    from manifest_merge import commit_manifest, snapshot_manifest

SCHEMA_VERSION = "2.1.0"

#: Fewer active sources than this cannot support MEDIUM or better: one clean
#: number is not a body of evidence.
MIN_ACTIVE_SOURCES = 3

#: The share of the total source weight that active sources must carry for
#: MEDIUM or better.  Without it, dropping skipped reports (#161) would raise
#: a score: three clean numbers over 41% of the weight read as VERIFIED, with
#: no formal, equivalence or CDC evidence at all.
MIN_ACTIVE_WEIGHT_SHARE = 0.5

BAND_INCOMPLETE   = "INCOMPLETE"
BAND_INSUFFICIENT = "INSUFFICIENT_EVIDENCE"

#: Evidence bands that say something good about the RTL.  These are the ones a
#: thin evidence base must not be allowed to claim; LOW and CRITICAL are bad
#: news and stand on any evidence.
_FAVOURABLE_BANDS = frozenset({"VERIFIED", "HIGH", "MEDIUM"})

#: Manifest statuses that settle the run's verdict.  The orchestrator writes
#: completed/failed/incomplete; the schema's lifecycle also has passed, timeout
#: and infra_error.  A running_* status settles nothing.
_STATUS_VERDICT = {
    "completed":   "completed",
    "passed":      "completed",
    "failed":      "failed",
    "incomplete":  "incomplete",
    "timeout":     "incomplete",
    "infra_error": "incomplete",
}


# ─────────────────────────────────────────────────────────
# Evidence source definitions
# ─────────────────────────────────────────────────────────

@dataclass
class EvidenceSource:
    name:    str
    weight:  float
    score:   float    = 0.0    # 0–1 computed score
    active:  bool     = True   # False if evidence file not found
    detail:  str      = ""


@dataclass
class ConfidenceReport:
    score:       float
    band:        str
    sources:     List[EvidenceSource]
    weighted_avg: float
    explanation: str


# ─────────────────────────────────────────────────────────
# Score computation helpers
# ─────────────────────────────────────────────────────────

def _load_json(path: Path) -> Optional[Dict]:
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError) as exc:
            # Unreadable is not the same as absent: name the file.
            logger.warning("Report %s unreadable (%s); treating it as missing", path, exc)
    return None


def _coverage_score(coverage: Dict) -> Tuple[float, str]:
    """Score coverage completeness."""
    line_pct    = coverage.get("line_coverage_pct", 0)
    branch_pct  = coverage.get("branch_coverage_pct", 0)
    toggle_pct  = coverage.get("toggle_coverage_pct", 0)

    # Weighted average: line 50%, branch 30%, toggle 20%
    avg = (line_pct * 0.5 + branch_pct * 0.3 + toggle_pct * 0.2) / 100.0
    detail = f"line={line_pct:.1f}% branch={branch_pct:.1f}% toggle={toggle_pct:.1f}%"
    return round(min(avg, 1.0), 4), detail


def _mismatch_rate_score(manifest: Dict) -> Tuple[float, str]:
    """Score: (1 - mismatches/total_commits), floor at 0."""
    metrics = manifest.get("metrics", {})
    total   = metrics.get("total_commits", 0)
    bugs    = metrics.get("total_mismatches", 0)
    if total == 0:
        return 0.5, "no commit data"
    rate  = bugs / total
    score = max(0.0, 1.0 - rate * 10)   # 10 mismatches per 100 commits → score = 0
    return round(min(score, 1.0), 4), f"bugs={bugs}, commits={total}, rate={rate:.4f}"


def _intent_score(intent: Dict) -> Tuple[float, str]:
    specs_run  = max(intent.get("specs_run", 1), 1)
    violations = intent.get("total_violations", 0)
    score = max(0.0, 1.0 - violations / specs_run)
    return round(score, 4), f"violations={violations}, specs={specs_run}"


def _formal_depth_score(equiv: Dict) -> Tuple[float, str]:
    depth      = equiv.get("bmc_depth_achieved", 0)
    seq_result = equiv.get("sequential_result", "skipped")
    if seq_result == "skipped":
        return 0.5, "equivalence check skipped"
    if seq_result in ("PASS", "EQUIVALENT"):
        score = min(1.0, depth / 20.0)    # 20 cycles BMC → full score
    else:
        score = 0.0
    return round(score, 4), f"seq={seq_result}, depth={depth}"


def _cdc_score(cdc: Dict) -> Tuple[float, str]:
    high = sum(1 for p in cdc.get("paths", []) if p.get("severity") == "HIGH")
    if high == 0:
        return 1.0, "no HIGH CDC violations"
    score = max(0.0, 1.0 - high * 0.25)
    return round(score, 4), f"HIGH violations={high}"


def _equiv_score(equiv: Dict) -> Tuple[float, str]:
    comb = equiv.get("combinational_result", "skipped")
    seq  = equiv.get("sequential_result",    "skipped")
    if comb == "skipped" and seq == "skipped":
        return 0.5, "equiv check skipped"
    pass_states = {"PASS", "EQUIVALENT", "pass", "equivalent"}
    comb_ok = comb in pass_states
    seq_ok  = seq  in pass_states
    score = (int(comb_ok) + int(seq_ok)) / 2.0
    return round(score, 4), f"comb={comb}, seq={seq}"


def _perf_score(perf: Dict) -> Tuple[float, str]:
    alerts = perf.get("threshold_alerts", [])
    high_alerts = [a for a in alerts if a.get("severity") in ("HIGH", "CRITICAL")]
    if not high_alerts:
        return 1.0, "no performance regressions"
    score = max(0.0, 1.0 - len(high_alerts) * 0.2)
    return round(score, 4), f"performance alerts={len(high_alerts)}"


def _tests_generated_score(causal: Dict) -> Tuple[float, str]:
    written = causal.get("files_written", 0)
    score = min(1.0, written / 30.0)  # 30 tests = full score
    return round(score, 4), f"tests={written}"


def _minimizer_score(knowledge: Dict) -> Tuple[float, str]:
    bugs = knowledge.get("total_bugs", 0)
    if bugs == 0:
        return 1.0, "no bugs to minimize"
    min_count = knowledge.get("minimized_count", 0)
    score = min(1.0, min_count / max(bugs, 1))
    return round(score, 4), f"minimized={min_count}/{bugs}"


def _evidence_band(score: float) -> str:
    if score >= 0.90:
        return "VERIFIED"
    if score >= 0.70:
        return "HIGH"
    if score >= 0.50:
        return "MEDIUM"
    if score >= 0.30:
        return "LOW"
    return "CRITICAL"


def verdict_of(manifest: Optional[Dict]) -> Optional[str]:
    """The run verdict a manifest records, or None if it records none yet."""
    status = str((manifest or {}).get("status", "") or "").lower()
    return _STATUS_VERDICT.get(status)


def _active_weight_share(report: Dict[str, Any]) -> Optional[float]:
    """Active weight over total weight, or None if the report has no sources."""
    sources = report.get("sources")
    if not isinstance(sources, list) or not sources:
        return None
    try:
        total  = sum(float(s.get("weight", 0)) for s in sources)
        active = sum(float(s.get("weight", 0)) for s in sources if s.get("active"))
    except (TypeError, ValueError, AttributeError):
        return None
    return active / total if total > 0 else None


def apply_verdict(report: Dict[str, Any], verdict: Optional[str]) -> Dict[str, Any]:
    """Cap a confidence report's band so it never claims more than the run did.

    Pure and idempotent: it always starts from `evidence_band` (the band the
    score alone earns), so calling it again with the final verdict re-caps
    rather than stacking.  A report without `evidence_band` -- one written
    before this field existed -- is capped from its `band`.
    """
    out = dict(report)
    evidence_band = out.get("evidence_band") or out.get("band") or "CRITICAL"
    active = out.get("active_sources")

    band, reason = evidence_band, None
    if verdict == "failed":
        band, reason = "CRITICAL", "the run failed: a check found a violation"
    elif verdict == "incomplete":
        band, reason = BAND_INCOMPLETE, "the run is incomplete: a check could not verify"
    elif isinstance(active, int) and active == 0:
        band, reason = BAND_INSUFFICIENT, "no evidence source produced a report"
    elif (isinstance(active, int) and active < MIN_ACTIVE_SOURCES
          and evidence_band in _FAVOURABLE_BANDS):
        band, reason = BAND_INSUFFICIENT, (
            f"only {active} evidence source(s) active; "
            f"{MIN_ACTIVE_SOURCES} needed for {evidence_band}")
    elif (_active_weight_share(out) is not None
          and _active_weight_share(out) < MIN_ACTIVE_WEIGHT_SHARE
          and evidence_band in _FAVOURABLE_BANDS):
        band, reason = BAND_INSUFFICIENT, (
            f"active sources carry {_active_weight_share(out):.0%} of the weight; "
            f"{MIN_ACTIVE_WEIGHT_SHARE:.0%} needed for {evidence_band}")

    out["evidence_band"] = evidence_band
    out["band"]          = band
    out["verdict"]       = verdict
    out["cap_reason"]    = reason
    score = out.get("score")
    score_txt = f"{score:.3f}" if isinstance(score, (int, float)) else "n/a"
    out["explanation"] = (
        f"Confidence {band} (evidence {evidence_band}, score {score_txt}, "
        f"{active if isinstance(active, int) else '?'} active source(s))"
        + (f": {reason}" if reason else "")
    )
    return out


# ─────────────────────────────────────────────────────────
# Main scorer
# ─────────────────────────────────────────────────────────

class ConfidenceScorer:
    """
    Reads all available reports from run_dir and computes an aggregated
    verification confidence score.

    Parameters
    ----------
    run_dir  : path to the AVA run directory (contains all JSON reports)
    manifest : optional pre-loaded manifest dict; loaded from run_dir if None
    verdict  : the run's verdict (completed / failed / incomplete).  Defaults
               to what the manifest's status records; None caps nothing.
    """

    def __init__(self, run_dir: Path, manifest: Optional[Dict] = None,
                 verdict: Optional[str] = None) -> None:
        self.run_dir  = Path(run_dir)
        self.manifest = manifest or _load_json(self.run_dir / "run_manifest.json") or {}
        self.verdict  = verdict if verdict is not None else verdict_of(self.manifest)

    def compute(self) -> Dict[str, Any]:
        started = datetime.now(timezone.utc)
        outputs = self.manifest.get("outputs", {})

        sources: List[EvidenceSource] = []

        def _add(name: str, weight: float, path_key: str,
                 fn, fallback_score: float = 0.5) -> None:
            path = self.run_dir / (outputs.get(path_key) or path_key)
            data = _load_json(path)
            if data is None:
                sources.append(EvidenceSource(name, weight, fallback_score, False,
                                              "file not found"))
            elif str(data.get("status", "")).lower() == "skipped":
                # A skipped report observed nothing.  It is missing evidence,
                # not a clean result: a skipped cdc_report.json used to score
                # 1.0, "no HIGH CDC violations" (#161).
                reason = data.get("reason") or "no reason given"
                sources.append(EvidenceSource(name, weight, fallback_score, False,
                                              f"skipped: {reason}"))
            else:
                score, detail = fn(data)
                sources.append(EvidenceSource(name, weight, score, True, detail))

        # Coverage (Agent F/E output)
        _add("coverage_completeness", 0.30, "coverage_summary.json",
             _coverage_score, 0.3)

        # Mismatch rate from manifest metrics
        # Only a source when commits were compared: with none, there is no rate.
        mismatch_score, mismatch_detail = _mismatch_rate_score(self.manifest)
        compared = (self.manifest.get("metrics") or {}).get("total_commits", 0) or 0
        sources.append(EvidenceSource("mismatch_rate", 0.25, mismatch_score,
                                      compared > 0, mismatch_detail))

        # Intent violations (Agent H T11)
        _add("intent_checks", 0.15, "intent_report.json", _intent_score, 0.5)

        # Formal depth / equivalence (Agent L)
        _add("formal_depth", 0.10, "equiv_report.json", _formal_depth_score, 0.5)

        # CDC (Agent J)
        _add("cdc_clean", 0.05, "cdc_report.json", _cdc_score, 0.5)

        # Equivalence (Agent L again, different score)
        _add("equiv_verified", 0.10, "equiv_report.json", _equiv_score, 0.5)

        # Performance (Agent K)
        _add("perf_healthy", 0.05, "perf.json", _perf_score, 0.8)

        # Causal tests generated (Agent G causal engine)
        _add("tests_generated", 0.03, "causal_evolution_report.json",
             _tests_generated_score, 0.0)

        # Minimization coverage (knowledge graph stats)
        _add("minimizer_coverage", 0.02, "knowledge_graph_stats.json",
             _minimizer_score, 0.5)

        # Weighted average (active sources only)
        total_weight = sum(s.weight for s in sources if s.active)
        if total_weight == 0:
            weighted_avg = 0.0
        else:
            weighted_avg = sum(s.weight * s.score for s in sources if s.active) / total_weight

        score = round(min(max(weighted_avg, 0.0), 1.0), 4)

        evidence_band = _evidence_band(score)
        active_count  = sum(1 for s in sources if s.active)

        finished = datetime.now(timezone.utc)

        report = {
            "schema_version": SCHEMA_VERSION,
            "agent":          "confidence_scorer",
            "run_id":         self.manifest.get("run_id", "unknown"),
            "score":          score,
            "band":           evidence_band,
            "evidence_band":  evidence_band,
            "active_sources": active_count,
            "weighted_avg":   round(weighted_avg, 4),
            "sources": [
                {
                    "name":   s.name,
                    "weight": s.weight,
                    "score":  s.score,
                    "active": s.active,
                    "detail": s.detail,
                }
                for s in sources
            ],
            "started_at":  started.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "finished_at": finished.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "duration_s":  round((finished - started).total_seconds(), 3),
        }

        report = apply_verdict(report, self.verdict)
        logger.info("ConfidenceScorer: score=%.3f band=%s", score, report["band"])
        return report


def run_from_manifest(manifest_path: Path) -> int:
    try:
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
            base_manifest = snapshot_manifest(manifest)
    except (json.JSONDecodeError, OSError) as exc:
        logger.error("confidence_scorer: cannot read manifest %s: %s", manifest_path, exc)
        # 3: could not verify -- nothing was checked (#39), unlike 1 = violation found
        return 3

    run_dir = Path(manifest["run_dir"])
    scorer  = ConfidenceScorer(run_dir, manifest)
    report  = scorer.compute()

    report_path = run_dir / "confidence_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")

    manifest.setdefault("outputs", {})["confidence_report"] = "confidence_report.json"
    manifest.setdefault("metrics", {})["confidence_score"] = report["score"]
    manifest.setdefault("metrics", {})["confidence_band"]  = report["band"]

    commit_manifest(manifest_path, base_manifest, manifest)

    return 0
