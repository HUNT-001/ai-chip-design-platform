"""The verification graph's schema: what each node and edge means.

Every node kind has a natural key, and its id is derived from that key, so
the same fact ingested twice lands on the same node.  Every edge kind has a
fixed direction (``src`` kind -> ``dst`` kind), a meaning, and a strength:

    recorded   read directly from a source record (a git commit, an
               execution record, a bug report, a parsed RTL file)
    derived    computed deterministically from recorded facts (a bug
               signature from a mismatch, a commit's ancestry)
    inferred   a heuristic or an annotation; never treated as established

A query may combine strengths, but it reports which strength each step of a
path rests on, and a path is only as strong as its weakest edge.

Every edge carries provenance: where the fact came from, as
``<source kind>:<identifier>``, for example ``record:<execution_id>@<digest>``,
``git:<commit>``, ``file:<repo path>@<sha256>`` or ``annotation:<name>@<version>``.
An edge without provenance is refused.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

SCHEMA_VERSION = "ava-graph/1.0"

RECORDED = "recorded"
DERIVED = "derived"
INFERRED = "inferred"
STRENGTHS = (RECORDED, DERIVED, INFERRED)
_RANK = {RECORDED: 0, DERIVED: 1, INFERRED: 2}


def weakest(strengths: Iterable[str]) -> str:
    """The weakest strength in ``strengths`` (recorded if there are none)."""
    out = RECORDED
    for s in strengths:
        if _RANK[s] > _RANK[out]:
            out = s
    return out


class NodeKind(NamedTuple):
    name: str
    key: Tuple[str, ...]          # the properties that identify the node
    meaning: str


class EdgeKind(NamedTuple):
    name: str
    src: str
    dst: str
    strength: str                 # the strongest strength this kind may carry
    meaning: str


NODE_KINDS: Dict[str, NodeKind] = {k.name: k for k in (
    NodeKind("Repository", ("url",), "A source repository, by its URL with credentials stripped."),
    NodeKind("Commit", ("sha",), "A git commit, by full SHA-1."),
    NodeKind("SourceFile", ("repo", "path"), "A file path inside a repository."),
    NodeKind("Module", ("repo", "path", "name"),
             "An HDL module as defined in one file.  Two files that define the same "
             "name (a design and its mutant) are two modules."),
    NodeKind("Revision", ("repo", "commit", "dirty"),
             "The source state an execution ran against: a commit, and whether the "
             "tree was dirty (true, false or unknown)."),
    NodeKind("Campaign", ("id",), "A verification campaign, from a record's campaign_id."),
    NodeKind("Test", ("id",), "A test, from a record's test.id."),
    NodeKind("Configuration", ("sha256",), "A test configuration, by the canonical hash of its config."),
    NodeKind("Seed", ("value",), "A random seed."),
    NodeKind("ToolVersion", ("name", "version"), "A tool at one version, as the record captured it."),
    NodeKind("Execution", ("id",), "One execution, from an ava-evidence/1.x record."),
    NodeKind("Evidence", ("sha256",),
             "A file the record hashed.  Content-addressed: the same bytes in two "
             "runs are one evidence node."),
    NodeKind("Assessment", ("execution", "record_digest"),
             "The Day 3 trust assessment of one sealed record."),
    NodeKind("Failure", ("execution", "index"),
             "One mismatch an execution reported, by its position in the bug report."),
    NodeKind("Exception", ("execution", "kind"),
             "An execution that could not run to a verdict (engine error, timeout, "
             "an exit status outside the tool's contract)."),
    NodeKind("Bug", ("signature",),
             "A bug identity: sha256(\"type|field|mnemonic\")[:12], the formula Forge "
             "and ava-relate-graph use, so the id matches the Jira issue's ava-sig label."),
    NodeKind("KnownDefect", ("id",),
             "A defect whose location is recorded, such as an injected RTL bug patch."),
    NodeKind("Coverage", ("execution", "metric"), "A coverage figure one execution reported."),
    # Day 14: verification campaigns over real tools (ava_graph.vcampaign)
    NodeKind("Objective", ("campaign", "id"),
             "A verification objective a campaign was planned to settle, from its spec."),
    NodeKind("Result", ("id",),
             "One normalized result of one execution (a build, a testbench verdict, a cocotb "
             "testcase, a formal check), with its classification and strength."),
    NodeKind("Conflict", ("id",),
             "An unresolved disagreement between results, or between a tool and its evidence."),
    NodeKind("CampaignAssessment", ("campaign", "digest"),
             "The campaign-level assessment (ava_graph.vcampaign.assess), by its content digest."),
    # Day 15: verification planning
    NodeKind("VerificationObjective", ("id",),
             "A verification objective from a Day 15 catalog (not tied to one campaign)."),
    NodeKind("Tool", ("name",), "A tool a test needs, by name (versions are ToolVersion nodes)."),
    NodeKind("Property", ("id",), "An assertion or formal property a test checks, as the catalog names it."),
    NodeKind("VerificationPolicy", ("id",), "The verification policy of a catalog (mandatory rules)."),
    NodeKind("VerificationPlan", ("id",), "A Day 15 risk-aware plan for one revision change, by plan id."),
    # Day 16: closed-loop debugging and guarded repair (ava_graph.repair)
    NodeKind("TriagedFailure", ("id",), "One non-passing result with its Day 16 triage category, by failure id."),
    NodeKind("RootCauseHypothesis", ("id",), "One competing explanation of a failure group, with its evidence tier."),
    NodeKind("EvidenceItem", ("id",), "One supporting or contradicting observation a hypothesis cites, by digest."),
    NodeKind("SourceRegion", ("repo", "path", "file_sha256", "first_line", "last_line"),
             "Lines of one source file, at the file content the localisation read."),
    NodeKind("DiagnosticExperiment", ("id",), "A planned or executed run that separates hypotheses."),
    NodeKind("CandidatePatch", ("id",), "A generated RTL patch candidate, by candidate id (hash of revision and diff)."),
    NodeKind("RepairAssessment", ("id",), "The multi-dimensional assessment of one candidate, by digest."),
    NodeKind("HumanApproval", ("id",), "An engineer's recorded decision on a candidate, by audit-log entry hash."),
    # Day 18: verification closure and readiness (ava_graph.readiness)
    NodeKind("Requirement", ("id",), "A design requirement from an ava-requirements/1.0 file."),
    NodeKind("SpecSection", ("id",), "The specification section a requirement cites, as the requirement file names it."),
    NodeKind("CoverageObservation", ("id",),
             "One normalized coverage figure (one type, one module) merged from runs with the same identity."),
    NodeKind("VerificationGap", ("id",), "A classified difference between intended and demonstrated verification."),
    NodeKind("Waiver", ("id",), "A waiver from the hash-chained waiver log, by waiver id."),
    NodeKind("ReadinessAssessment", ("digest",), "One revision-specific readiness assessment, by assessment digest."),
    NodeKind("GateResult", ("assessment", "gate"), "One gate's outcome inside one readiness assessment."),
)}

EDGE_KINDS: Dict[str, EdgeKind] = {k.name: k for k in (
    EdgeKind("COMMIT_CHILD_OF", "Commit", "Commit", RECORDED,
             "The source commit lists the destination as a parent."),
    EdgeKind("COMMIT_IN_REPOSITORY", "Commit", "Repository", RECORDED,
             "The commit was read from this repository."),
    EdgeKind("COMMIT_MODIFIES_FILE", "Commit", "SourceFile", RECORDED,
             "git reports the file added, modified, deleted or renamed by the commit "
             "relative to its first parent."),
    EdgeKind("FILE_IN_REPOSITORY", "SourceFile", "Repository", RECORDED,
             "The file path belongs to this repository."),
    EdgeKind("FILE_CONTAINS_MODULE", "SourceFile", "Module", RECORDED,
             "The file's text declares the module (parsed at the revision in the provenance)."),
    EdgeKind("MODULE_DEPENDS_ON_MODULE", "Module", "Module", INFERRED,
             "The source module instantiates a module with the destination's name.  "
             "Recorded when exactly one definition of that name is in scope; inferred "
             "when the name had several definitions and this is one of them."),
    EdgeKind("REVISION_OF_COMMIT", "Revision", "Commit", RECORDED,
             "The revision is this commit (plus the recorded dirty state)."),
    EdgeKind("CAMPAIGN_CONTAINS_TEST", "Campaign", "Test", RECORDED,
             "An execution record with this campaign_id ran this test."),
    EdgeKind("EXECUTION_RUNS_TEST", "Execution", "Test", RECORDED, "The record names this test."),
    EdgeKind("EXECUTION_IN_CAMPAIGN", "Execution", "Campaign", RECORDED, "The record names this campaign."),
    EdgeKind("EXECUTION_USES_CONFIGURATION", "Execution", "Configuration", RECORDED,
             "The record's test.config_sha256."),
    EdgeKind("EXECUTION_USES_SEED", "Execution", "Seed", RECORDED, "The record's seed."),
    EdgeKind("EXECUTION_USES_TOOL", "Execution", "ToolVersion", RECORDED, "The record's tools[]."),
    EdgeKind("EXECUTION_AT_REVISION", "Execution", "Revision", RECORDED, "The record's source block."),
    EdgeKind("EXECUTION_READS_EVIDENCE", "Execution", "Evidence", RECORDED,
             "An input or source artifact of the record."),
    EdgeKind("EXECUTION_PRODUCES_EVIDENCE", "Execution", "Evidence", RECORDED,
             "An output or log artifact of the record."),
    EdgeKind("EVIDENCE_COPY_OF_FILE", "Evidence", "SourceFile", DERIVED,
             "The artifact's bytes hash to the same sha256 as this file's git blob at the "
             "executing revision's commit: the run read that file as it was in git."),
    EdgeKind("EXECUTION_CITES_EXECUTION", "Execution", "Execution", RECORDED,
             "A report record's evidence_refs[] cites the destination record."),
    EdgeKind("EXECUTION_REPRODUCES_EXECUTION", "Execution", "Execution", RECORDED,
             "The record is a reproduction attempt of the destination (reproduction.of)."),
    EdgeKind("ASSESSMENT_OF_EXECUTION", "Assessment", "Execution", DERIVED,
             "ava_evidence.trust.assess() of the sealed record."),
    EdgeKind("EVIDENCE_SUPPORTS_ASSESSMENT", "Evidence", "Assessment", DERIVED,
             "The assessment rests on this artifact (it is one the assessment listed)."),
    EdgeKind("FAILURE_OCCURS_IN_EXECUTION", "Failure", "Execution", RECORDED,
             "The mismatch is listed in a bug report the execution produced, and that "
             "report's sha256 matches the record."),
    EdgeKind("FAILURE_REPORTED_IN_EVIDENCE", "Failure", "Evidence", RECORDED,
             "The bug report file the mismatch was read from."),
    EdgeKind("EXCEPTION_OCCURS_IN_EXECUTION", "Exception", "Execution", RECORDED,
             "The record's execution block shows no verdict (error, timeout, unknown exit)."),
    EdgeKind("COMMIT_PRECEDES_FAILURE", "Commit", "Failure", RECORDED,
             "The failing execution ran at this commit: the head of the source state "
             "the failure was observed on.  It says when, not why."),
    EdgeKind("BUG_ASSOCIATED_WITH_FAILURE", "Bug", "Failure", DERIVED,
             "The failure's signature, computed from its mismatch type, field and "
             "instruction mnemonic, is this bug's signature."),
    EdgeKind("FAILURE_AFFECTS_MODULE", "Failure", "Module", INFERRED,
             "An annotation maps the failing instruction to the module that implements "
             "it.  An annotation is a reading of the design, not a trace."),
    EdgeKind("KNOWN_DEFECT_IN_FILE", "KnownDefect", "SourceFile", RECORDED,
             "The defect's patch edits this file."),
    EdgeKind("KNOWN_DEFECT_TARGETS_TEST", "KnownDefect", "Test", RECORDED,
             "The defect table names this test as one meant to expose it."),
    EdgeKind("EXECUTION_REPORTS_COVERAGE", "Execution", "Coverage", RECORDED,
             "The execution's own output reported the coverage figure."),
    # Day 14: verification campaigns
    EdgeKind("CAMPAIGN_TARGETS_REVISION", "Campaign", "Revision", RECORDED,
             "A stage record of the campaign ran against this source state."),
    EdgeKind("CAMPAIGN_HAS_OBJECTIVE", "Campaign", "Objective", RECORDED,
             "The campaign's spec lists the objective."),
    EdgeKind("EXECUTION_DEPENDS_ON_EXECUTION", "Execution", "Execution", RECORDED,
             "The record's lineage names the destination as the prerequisite whose output it used."),
    EdgeKind("EXECUTION_HAS_RESULT", "Execution", "Result", DERIVED,
             "The result was read from this execution's own output files (hash-checked)."),
    EdgeKind("RESULT_ADDRESSES_OBJECTIVE", "Result", "Objective", RECORDED,
             "The spec says the result's stage addresses the objective."),
    EdgeKind("RESULT_CORRELATES_WITH_RESULT", "Result", "Result", INFERRED,
             "A correlation rule links the two results: derived when computed exactly "
             "(agreement on one check), inferred when heuristic (a shared failing input, "
             "a regression candidate)."),
    EdgeKind("RESULT_CONTRADICTS_RESULT", "Result", "Result", DERIVED,
             "The source PASSes and the destination FAILs the same check on the same design."),
    EdgeKind("CONFLICT_INVOLVES_RESULT", "Conflict", "Result", DERIVED,
             "The result is one side of the conflict."),
    EdgeKind("CONFLICT_IN_CAMPAIGN", "Conflict", "Campaign", DERIVED,
             "The conflict was found when the campaign was analysed."),
    EdgeKind("RESULT_SUPPORTS_ASSESSMENT", "Result", "CampaignAssessment", DERIVED,
             "The campaign assessment counted this result toward an objective."),
    EdgeKind("CAMPAIGN_HAS_ASSESSMENT", "Campaign", "CampaignAssessment", DERIVED,
             "The assessment of the campaign's analysed results."),
    EdgeKind("RESULT_AFFECTS_MODULE", "Result", "Module", INFERRED,
             "A failing result of a check on a design whose top module is the destination.  "
             "It locates the failure no finer than the design under test."),
    EdgeKind("RESULT_HAS_COUNTEREXAMPLE", "Result", "Evidence", DERIVED,
             "A failing formal result and the counterexample trace its own execution wrote (hash-checked)."),
    # Day 15: verification planning (catalog links are recorded in the catalog file; a link's
    # ``basis`` property says whether it is declared, measured, derived from records or inferred)
    EdgeKind("TEST_VERIFIES_OBJECTIVE", "Test", "VerificationObjective", RECORDED,
             "The catalog states the test verifies the objective (basis on the edge)."),
    EdgeKind("TEST_EXERCISES_MODULE", "Test", "Module", RECORDED,
             "The test reaches the module: declared, measured coverage, read in a record, a historical "
             "failure association, or an inferred instantiation rule (basis and rule on the edge)."),
    EdgeKind("TEST_DEPENDS_ON_TEST", "Test", "Test", RECORDED, "The catalog says the test needs the other first."),
    EdgeKind("TEST_REQUIRES_TOOL", "Test", "Tool", RECORDED, "The test's stages need this tool."),
    EdgeKind("TEST_COVERS_PROPERTY", "Test", "Property", RECORDED, "The test checks this property."),
    EdgeKind("OBJECTIVE_CONCERNS_MODULE", "VerificationObjective", "Module", RECORDED,
             "The catalog says the objective is about this module."),
    EdgeKind("OBJECTIVE_REQUIRED_BY_POLICY", "VerificationObjective", "VerificationPolicy", RECORDED,
             "The policy requires the objective whenever a change exposes it."),
    EdgeKind("COMMIT_MODIFIES_MODULE", "Commit", "Module", DERIVED,
             "The commit's diff changes the module's text (read by the Day 15 revision diff)."),
    EdgeKind("PLAN_TARGETS_COMMIT", "VerificationPlan", "Commit", RECORDED, "The plan is for this target revision."),
    EdgeKind("PLAN_SELECTS_TEST", "VerificationPlan", "Test", DERIVED,
             "The plan selected the test; the rule ids and mandatory flag are on the edge."),
    EdgeKind("PLAN_EXCLUDES_TEST", "VerificationPlan", "Test", DERIVED,
             "The plan excluded the test; the rule ids are on the edge."),
    EdgeKind("PLAN_REUSES_EXECUTION", "VerificationPlan", "Execution", DERIVED,
             "The plan reused this execution's result after re-validating its identity and evidence."),
    EdgeKind("PLAN_RAN_CAMPAIGN", "VerificationPlan", "Campaign", RECORDED,
             "A round of the plan ran as this Day 14 campaign."),
    EdgeKind("EXECUTION_EXERCISES_MODULE", "Execution", "Module", DERIVED,
             "The execution's record lists the module's file as a source it read."),
    # Day 16: closed-loop debugging and guarded repair
    EdgeKind("FAILURE_OBSERVED_IN_EXECUTION", "TriagedFailure", "Execution", RECORDED,
             "The triaged failure is a result of this execution's sealed record."),
    EdgeKind("FAILURE_GROUPED_WITH_FAILURE", "TriagedFailure", "TriagedFailure", INFERRED,
             "Correlation put both failures in one group (relation and rule on the edge); records stay separate."),
    EdgeKind("FAILURE_HAS_HYPOTHESIS", "TriagedFailure", "RootCauseHypothesis", DERIVED,
             "A hypothesis generated for the failure's group (tier on the hypothesis)."),
    EdgeKind("HYPOTHESIS_SUPPORTED_BY_EVIDENCE", "RootCauseHypothesis", "EvidenceItem", DERIVED,
             "The observation supports the hypothesis; the observation's own provenance is on the item."),
    EdgeKind("HYPOTHESIS_CONTRADICTED_BY_EVIDENCE", "RootCauseHypothesis", "EvidenceItem", DERIVED,
             "The observation contradicts the hypothesis (weight on the edge)."),
    EdgeKind("HYPOTHESIS_REFERENCES_MODULE", "RootCauseHypothesis", "Module", DERIVED,
             "The hypothesis names this module."),
    EdgeKind("HYPOTHESIS_REFERENCES_SOURCE_REGION", "RootCauseHypothesis", "SourceRegion", DERIVED,
             "The hypothesis names these lines, at the file content hashed on the region."),
    EdgeKind("REGION_IN_FILE", "SourceRegion", "SourceFile", RECORDED, "The region's lines are in this file."),
    EdgeKind("DIAGNOSTIC_EXPERIMENT_TESTS_HYPOTHESIS", "DiagnosticExperiment", "RootCauseHypothesis", DERIVED,
             "The experiment was planned to support or weaken the hypothesis (verdict on the edge once run)."),
    EdgeKind("EXPERIMENT_RAN_CAMPAIGN", "DiagnosticExperiment", "Campaign", RECORDED,
             "The experiment ran as this Day 14 campaign in a sandbox worktree."),
    EdgeKind("REPAIR_ADDRESSES_HYPOTHESIS", "CandidatePatch", "RootCauseHypothesis", DERIVED,
             "The candidate was generated from this hypothesis."),
    EdgeKind("PATCH_MODIFIES_FILE", "CandidatePatch", "SourceFile", RECORDED, "The candidate's diff changes this file."),
    EdgeKind("PATCH_MODIFIES_MODULE", "CandidatePatch", "Module", DERIVED, "The changed lines are inside this module."),
    EdgeKind("PATCH_VALIDATED_BY_EXECUTION", "CandidatePatch", "Execution", RECORDED,
             "An execution of the candidate's validation (candidate side or control side on the edge)."),
    EdgeKind("PATCH_INTRODUCES_RESULT", "CandidatePatch", "Test", DERIVED,
             "The test's outcome under the candidate against the control (fixed, newly_failing, unchanged)."),
    EdgeKind("PATCH_REJECTED_DUE_TO_FAILURE", "CandidatePatch", "Test", DERIVED,
             "The candidate was rejected because this test still or newly failed."),
    EdgeKind("REPAIR_ASSESSMENT_OF_PATCH", "RepairAssessment", "CandidatePatch", DERIVED,
             "The assessment is about this candidate."),
    EdgeKind("REPAIR_ASSESSMENT_REFERENCES_EVIDENCE", "RepairAssessment", "Execution", DERIVED,
             "An execution the assessment rests on."),
    EdgeKind("HUMAN_APPROVAL_AUTHORIZES_PATCH", "HumanApproval", "CandidatePatch", RECORDED,
             "A named engineer's decision recorded in the candidate's hash-chained audit log."),
    # Day 18: verification closure and readiness.  OBJECTIVE_APPLIES_TO_MODULE is OBJECTIVE_CONCERNS_MODULE,
    # MODULE_IMPLEMENTED_IN_FILE is FILE_CONTAINS_MODULE read backwards; both already exist.
    EdgeKind("REQUIREMENT_DEFINES_OBJECTIVE", "Requirement", "VerificationObjective", RECORDED,
             "The requirement file lists the objective under the requirement."),
    EdgeKind("OBJECTIVE_ADDRESSES_REQUIREMENT", "VerificationObjective", "Requirement", RECORDED,
             "The same link read from the objective's side (kept so either end can be walked)."),
    EdgeKind("REQUIREMENT_CITES_SECTION", "Requirement", "SpecSection", RECORDED,
             "The requirement file names this specification section."),
    EdgeKind("PROPERTY_VERIFIES_OBJECTIVE", "Property", "VerificationObjective", DERIVED,
             "The catalog stage that checks the property's harness addresses the objective (assertions included)."),
    EdgeKind("EXECUTION_EVALUATES_PROPERTY", "Execution", "Property", DERIVED,
             "The execution is the formal stage that checked the property's harness; its result is on the edge."),
    EdgeKind("EXECUTION_PRODUCES_COVERAGE", "Execution", "CoverageObservation", DERIVED,
             "The observation counts points from this execution's coverage.dat (hash-checked against its record)."),
    EdgeKind("COVERAGE_SUPPORTS_OBJECTIVE", "CoverageObservation", "VerificationObjective", INFERRED,
             "The observation measures a module the objective concerns.  Module-level only: it does not say the "
             "covered points are the ones the objective needs."),
    EdgeKind("EVIDENCE_SUPPORTS_VERIFICATION_CLAIM", "Execution", "ReadinessAssessment", DERIVED,
             "The assessment used this fresh, valid execution as evidence."),
    EdgeKind("FAILURE_AFFECTS_OBJECTIVE", "Result", "VerificationObjective", DERIVED,
             "A fresh, valid FAIL verdict of a stage that addresses the objective."),
    EdgeKind("GAP_CONCERNS_OBJECTIVE", "VerificationGap", "VerificationObjective", DERIVED,
             "The gap is about this objective."),
    EdgeKind("GAP_CONCERNS_REQUIREMENT", "VerificationGap", "Requirement", DERIVED,
             "The gap is about this requirement."),
    EdgeKind("WAIVER_EXEMPTS_OBJECTIVE", "Waiver", "VerificationObjective", RECORDED,
             "The waiver's scope names the objective (whether it is in force is on the edge)."),
    EdgeKind("WAIVER_COVERS_GAP", "Waiver", "VerificationGap", RECORDED,
             "The waiver's scope names the gap, or an objective the gap is about."),
    EdgeKind("ASSESSMENT_EVALUATES_REQUIREMENT", "ReadinessAssessment", "Requirement", DERIVED,
             "The assessment decided the requirement's state (on the edge)."),
    EdgeKind("ASSESSMENT_HAS_GATE", "ReadinessAssessment", "GateResult", DERIVED, "A gate of the assessment."),
    EdgeKind("ASSESSMENT_FINDS_GAP", "ReadinessAssessment", "VerificationGap", DERIVED, "The assessment found the gap."),
    EdgeKind("ASSESSMENT_OF_COMMIT", "ReadinessAssessment", "Commit", DERIVED,
             "The checkout the assessment evaluated was at this commit (dirty state on the assessment)."),
)}

# Edge kinds whose strength depends on the instance (see MODULE_DEPENDS_ON_MODULE).
VARIABLE_STRENGTH = {"MODULE_DEPENDS_ON_MODULE", "RESULT_CORRELATES_WITH_RESULT", "FAILURE_GROUPED_WITH_FAILURE"}

PROVENANCE_RE = re.compile(r"^(record|git|file|annotation|report|derived|import):\S{1,400}$")
ID_RE = re.compile(r"^[A-Za-z]+:[0-9a-f]{20}$")


class SchemaError(ValueError):
    """A node or edge that does not fit the schema."""


def _canon(v: Any) -> str:
    if v is None:
        return "\x00null"
    if isinstance(v, bool):
        return "\x00true" if v else "\x00false"
    return str(v)


def node_id(kind: str, key: Dict[str, Any]) -> str:
    """The stable id of a node: its kind plus a hash of its natural key."""
    nk = NODE_KINDS.get(kind)
    if nk is None:
        raise SchemaError(f"unknown node kind {kind!r}")
    missing = [k for k in nk.key if k not in key]
    if missing:
        raise SchemaError(f"{kind} key needs {missing}")
    text = "\x1f".join(f"{k}={_canon(key[k])}" for k in nk.key)
    return f"{kind}:" + hashlib.sha256(f"{kind}\x1e{text}".encode("utf-8")).hexdigest()[:20]


def edge_id(kind: str, src: str, dst: str) -> str:
    return "E" + hashlib.sha256(f"{kind}\x1e{src}\x1e{dst}".encode("utf-8")).hexdigest()[:24]


def kind_of(nid: str) -> str:
    return nid.split(":", 1)[0]


def check_node(kind: str, props: Dict[str, Any]) -> None:
    nk = NODE_KINDS.get(kind)
    if nk is None:
        raise SchemaError(f"unknown node kind {kind!r}")
    for k in nk.key:
        if k not in props:
            raise SchemaError(f"{kind} needs key property {k!r}")


def check_edge(kind: str, src: str, dst: str, strength: str, provenance: List[str]) -> None:
    ek = EDGE_KINDS.get(kind)
    if ek is None:
        raise SchemaError(f"unknown edge kind {kind!r}")
    if kind_of(src) != ek.src or kind_of(dst) != ek.dst:
        raise SchemaError(f"{kind} goes {ek.src} -> {ek.dst}, not "
                          f"{kind_of(src)} -> {kind_of(dst)}")
    if strength not in STRENGTHS:
        raise SchemaError(f"unknown strength {strength!r}")
    if kind in VARIABLE_STRENGTH:
        pass
    elif _RANK[strength] < _RANK[ek.strength]:
        raise SchemaError(f"{kind} cannot be {strength}; at best {ek.strength}")
    if not provenance:
        raise SchemaError(f"{kind} {src} -> {dst} has no provenance")
    for p in provenance:
        if not isinstance(p, str) or not PROVENANCE_RE.match(p):
            raise SchemaError(f"bad provenance {p!r}")


def describe() -> Dict[str, Any]:
    """The schema as data (VERIFICATION_GRAPH_SCHEMA.md is generated from the same tables)."""
    return {
        "schema": SCHEMA_VERSION,
        "strengths": list(STRENGTHS),
        "nodes": [{"kind": k.name, "key": list(k.key), "meaning": k.meaning}
                  for k in NODE_KINDS.values()],
        "edges": [{"kind": e.name, "src": e.src, "dst": e.dst, "strength": e.strength,
                   "meaning": e.meaning} for e in EDGE_KINDS.values()],
    }

