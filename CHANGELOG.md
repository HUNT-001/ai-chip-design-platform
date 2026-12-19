# Changelog

All notable changes to AVA — Autonomic Verification Agent are documented here.

---

## [Unreleased]

### Added
- **End-to-end workflow and engineering workspace** (Day 10; `ava_graph/workflow.py`,
  `ava_graph/workspace.py`, `ava_graph/web/`, docs in `docs/day10/`). Sixteen stages
  from project and revision to risk, plan, approval, execution, provenance, evidence
  validation, graph ingest, regression, root cause, recommendations, patch proposal,
  patch validation and the workspace view. Each stage ends completed, partial, failed,
  blocked, unavailable, awaiting approval or skipped, with the reason; a failed stage
  blocks its dependants instead of being skipped. Failure injection for demonstrations
  (`tamper_record`, `runner_unavailable`, `analysis_error`, `graph_unavailable`).
  A read-only local web workspace (token auth, strict CSP, no external assets) shows
  projects, campaigns, evidence and trust, failure intelligence, investigations and
  patches, campaign plans and audit logs from the backend, and forwards reader ops to
  the graph API. `python -m ava_graph demo setup|tour|clean` builds a reproducible
  synthetic workspace; `scripts/release_check.sh` runs the supported suites with raw
  output; `ava_graph.bench.perf10` measures the workflow and workspace API.
  Everything shown ran on the synthetic tinysoc-c design or the Ibex sample: a
  demonstration, not validation. Untrusted RTL runs with no sandbox and there is
  no project isolation. The Atlassian Forge app is not changed.
- **Debugging workflow, isolated patches and patch validation** (`ava_graph/intel/`,
  docs in `docs/day7/`). `debug_failure` runs a nine-step investigation with an
  audit trail and returns `ava-debug-report/1.0`. `patch.py` proposes a revert of
  the suspect commit's hunks (or registers a hand-written diff) as a file outside
  the repository, checks the diff (size, paths, file modes, no test or build
  scripts), applies it only in a throwaway worktree with repository hooks off,
  and keeps a hash-chained audit log with an approval state machine.
  `patch_validation.py` runs patched and control worktrees through a runner and
  grades the result (PATCH_REJECTED, PATCH_NOT_TESTED, TESTS_FAILED,
  PARTIALLY_VALIDATED, REQUIRES_HARDWARE_VALIDATION,
  VALIDATED_IN_AVAILABLE_ENVIRONMENT), or writes a local handoff script when
  there is no runner. New reader ops `debug_failure`, `forge_debug_panel`,
  `patch_status`; admin op `patch_decision`; commands `python -m ava_graph debug`
  and `patch`. Nothing pushes or merges.
- **Holdout validation and test-selection evaluation** on a seeded synthetic
  design with mutation faults (`holdout.py`, `validation.py`, `selection.py`),
  with the engine run in a separate process that never sees the ground truth.

- **Regression intelligence on the evidence graph** (`ava_graph/intel/`,
  docs in `docs/intel/`). Compares campaigns, revisions or two executions and
  gives each test one status; classifies every pass-to-fail step as a source
  change, an environment change, confounded, intermittent, contradictory or
  insufficient provenance, and names only commits that changed what the test
  read. Root-cause hypotheses get ids, evidence tiers (confirmed, strongly
  supported, weak, insufficient evidence), the relationships traversed,
  contradictions from history, missing evidence and the next run that would
  settle them. Deterministic failure clustering at five levels. RTL change
  impact by four documented rules, explained test recommendations (nothing is
  run), and explanations keyed by Forge's run id, signature and testKey. Ten
  new reader operations, `python -m ava_graph explain` and `scenario`, a
  labelled synthetic regression history and `python -m ava_graph.intel.evaluate`.
  The Day 4 root-cause report no longer counts a later pass on fixed sources
  as evidence against the commit that introduced the fault.
- **The Forge request names the commit.** `ava_graph.forge` follows AVA Triage
  for Jira's optional `ci` object (Forge 482501a): `forge_event` adds the
  execution's commit, only from a clean recorded tree, and the GitHub
  repository when the remote is github.com. `forge_body` writes the exact body
  to POST, refusing a report whose bytes no longer match the sealed record.
  New command `python -m ava_graph forge-body` (writes the body, sends
  nothing). The Forge golden file is regenerated at 482501a with 7 `ci`
  fixtures; the 26 earlier reports give the same answers as at 26ff117.

### Fixed
- **Regression intelligence no longer leans on a weak baseline.** A
  `stable_pass` or `fixed` row now carries a caveat when a passing record is
  weak or dirty, and `investigate_failure` caps commit and environment
  hypotheses at `weak` (and names no commit) when the passing baseline is not
  strong and clean, reported as `baseline_gate`. The `new_failure`
  classification is unchanged.
- **A skipped verifier is no longer a pass (#161).** The simulators' commit logs
  now reach `rtl_commit.jsonl` / `iss_commit.jsonl`, so the AGENT_H trace
  verifiers run on real records. Each report's outcome goes through
  `observed_pass`: `status: skipped` or a missing `pass` is unobserved, and an
  unobserved gating entry makes the run `incomplete` (exit 3), never `completed`.
  A run where no gating verifier observed anything is `incomplete` with
  `no_gating_verifier_observed`. The manifest gets a `verifiers` map,
  `ran` / `not_run` / `not_applicable` per report file.
- **Contract patterns (#161).** `@contract` above `@for_instruction` left every
  built-in contract with `pattern=None`, so `ecall_generates_trap` applied to
  every record. Fixed before the logs were handed over.
- **Confidence.** A skipped report is no longer an evidence source (a skipped
  `cdc_report.json` used to score 1.0). MEDIUM or better now also needs active
  sources to carry at least half the total weight; otherwise the band is
  `INSUFFICIENT_EVIDENCE`.

### Changed
- A root-cause hypothesis is **confirmed** only after an independent check: the
  failure reproduced, and for a fault recorded in the configuration, a control
  run without it passed. The configuration label alone now gives at most
  strongly supported.
- Contradictions from an earlier failure episode (separated from this failure by
  a clean pass at the same setup) are listed as set-aside evidence and no longer
  block a commit conclusion.

- **Commit-log schema 2.2.0 (#177, PR 1 of 4).** A log may declare the fields its
  producer reports in a first-line header record, `{"_header": {"schema_version":
  "2.2.0", "fields_reported": [...]}}`. Only the identity fields stay required on
  every record. Headerless logs are legacy and still valid. New validator
  `AGENT_A/commitlog_validator.py`; format described in `docs/dut_commit_log.md`.
  No comparator or producer reads or writes the header yet.

---

## [2.60.0] — 2026-07-19

### Added — batch 4, part 4: verification / AI digital twin
- **T79 — Verification digital twin** (`AGENT_H/verification_twin.py`). The
  status/forecast/readiness layer on top of the run reports and campaign
  history (distinct from the micro-ISS `digital_twin.py`):
  - **Live status** — per-module verification state + overall health band.
  - **Deterministic replay** — reproduces a recorded run's verdict from its
    stored inputs and **flags non-reproducible runs** (an environment that
    can't replay its own record is itself a finding); plus failure-replay with
    a concrete `make TEST=… SEED=…` reproduction.
  - **What-if projection** — add-tests / fix-bugs / add-agents levers projected
    against the fitted coverage curve.
  - **Coverage-closure forecasting** — fits ``cov(t)=Cmax·(1−e^(−t/τ))`` (Cmax
    searched, τ by linear regression on ``ln(Cmax−cov)``), inverts it to
    predict runs-to-goal, and **honestly reports "unreachable" when the
    asymptote is below the goal** — coverage that plateaus low will never close,
    and an optimistic number would mislead. Validated to recover known
    (Cmax, τ) from synthetic data at R²≈1.0.
  - **Regression-outcome prediction** (linear trend + residual-based
    confidence) and a transparent **tape-out readiness** rubric where a single
    open **blocker caps readiness to NOT_READY** regardless of the averages.
  - **Silicon-twin sync adapters** (FPGA/emulator/post-silicon) that diff
    externally-supplied hardware samples against the RTL reference and return
    ``awaiting_hardware`` — never fabricated silicon data — when none is given.
  - Wired into `ava_patched.py` → `verification_twin_report.json`.
- 8 pytest cases (`TestVerificationTwin`). Full repo sweep: **999 passed,
  8 skipped**.

---

## [2.59.0] — 2026-07-19

### Added — batch 4, part 3: AGENT_B RTL→verification-environment synthesis
- **T78 — Testbench generator** (`AGENT_B/testbench_generator.py`). Consumes a
  parsed `rtl_graph` module (port list, params, hierarchy) and emits a
  **complete, structurally-compilable** verification environment:
  - **Interface** with driver/monitor clocking blocks; **UVM** package —
    item, driver, monitor, sequencer, agent, scoreboard, functional-coverage
    subscriber, env, random + smoke sequences; **tb_top** with clock/reset gen,
    DUT connect (every port wired) and config-db/virtual-interface plumbing;
    base + smoke + constrained-random **tests**.
  - **Plain-SV self-checking smoke TB** (no UVM; iverilog/verilator) and a
    **cocotb** Python test + Makefile.
  - **SVA assertion package** (post-reset known-value + detected-handshake
    stability), filelist, UVM Makefile, `regression.yaml`, README.
  - **Token-aware clock/reset detection** (handles `clk_i`/`rst_ni`,
    `aclk`/`aresetn`, PULP `Clk_CI`/`Rst_RBI`; rejects the `first`/`burst`
    substring traps) and **bus-protocol detection** (AXI4-Lite/APB/Wishbone/
    AXI-Stream/TileLink) driving protocol-legal stimulus + handshake SVA.
  - **Honest scoreboard**: the reference-model `predict()` is a clearly-marked
    scaffold (a generator cannot infer DUT function), pre-populated with a hint
    to AVA's existing golden when the DUT class is recognised (ALU/FIFO/FSM/bus).
  - Deterministic (same RTL → byte-identical output).
- **Validated on real RTL**: generates a full 12-file, 575-line environment from
  cv32e40p_alu and ibex_alu (`AGENT_B/examples/`); every generated `.sv` passes
  a structural balance check, every DUT port is connected, and the cocotb output
  Python-compiles. Wired into `ava_patched.py` (gated on `rtl_dir`/`tb_targets`).
- 10 pytest cases (`TestTestbenchGenerator`). Full repo sweep: **991 passed,
  8 skipped**.

### Known limitation
- Detection works on **flat port lists**. Modules that expose buses via
  SystemVerilog **interface ports / structs** (e.g. many CVA6 AXI modules) are
  parsed but their protocol is not auto-classified — the env still generates,
  just without bus-specific stimulus/SVA. Documented in
  `docs/DATA_AND_HARDWARE_REQUIREMENTS.md`.

---

## [2.58.0] — 2026-07-19

### Hardened — RTL parser validated across a 9-repo, 1,795-file corpus
Ran `rtl_graph` over a real multi-core corpus (Ibex, CVA6, cv32e40p, VeeR EH1,
BlackParrot, RSD, core-v-verif, riscv-dv) checked into `corpus/`. Running it at
scale exposed four bugs that Ibex-only testing never would have — each is now
fixed and pinned with a regression test:
- **Assertion idioms** — only backtick macros (`` `ASSERT ``) were counted, so
  CVA6 reported **0** assertions when it has **572**. Now also matches
  `assert/assume/cover property` and immediate `assert(`.
- **`state`/`nstate` FSM idiom + abutted width** — VeeR declares
  `logic[3:0] state, nstate;` (no space before `[`) and uses ternary next-state
  assignments. The signal-declaration regex missed the abutted bracket and the
  FSM idiom family was too narrow, so VeeR's 16-state JTAG TAP was invisible.
  Now extracted exactly: **16 states, 32 transitions**.
- **Ternary / nested-`case` transitions** — `ns = c ? A : B;` yielded the bogus
  edge `ns -> c` (the condition) instead of the two real targets, and a
  non-greedy `begin…end` truncated arms at the first inner `end`. Replaced with
  a sequential case-arm scanner that resolves next-state assignments to the
  *known-state* identifiers on the RHS. cv32e40p's controller/debug/mult FSMs
  (6/3/5 states) now extract correctly.
- **Empty-module similarity** — modules the parser recovered nothing from got
  all-zero feature vectors that cosine scored as **identical**, producing 1,734
  bogus "clones" on CVA6. `similarity` now returns 0 when either side has no
  structural features, and `find_clones` skips modules below a structural-mass
  floor. CVA6 clone pairs dropped 1734 → 436, all now genuine (VeeR's 820
  RAM-macro clone pairs are a real parametrized-memory family).
- 4 new regression tests (`TestRTLGraph`). Full repo sweep: **981 passed,
  8 skipped**. New `corpus/` with `docs/CORPUS_SCOREBOARD.md`.
- `rtl_graph` wired into `ava_patched.py` (gated on a `rtl_dir`), emitting
  `rtl_graph_report.json` and feeding extracted FSMs to `rtl_basics_verifier`.

---

## [2.57.0] — 2026-07-18

### Added — batch 4, part 2: RTL graph layer (validated on lowRISC Ibex)
- **T77 — RTL graph construction** (`AGENT_H/rtl_graph.py`). The foundation for
  GNN-style analysis, module similarity and testbench generation — built and
  validated against **real lowRISC Ibex RTL** (`corpus/ibex_rtl/`), not toy
  examples:
  - Structural SystemVerilog parser: modules, parameters, ports (direction /
    width / type), internal signals, continuous assignments, procedural blocks,
    submodule instances, assertion sites. Explicitly **not** an elaborator;
    unhandled constructs are reported in `parse_warnings`.
  - **Dataflow / combinational / hierarchy graphs**, with `find_comb_loops`,
    `graph_depth`, and structural `embed()` → `similarity()` → `find_clones()`
    (unsupervised — no training data needed).
  - **FSM extraction** recovering states, transitions and the reset state from
    the two-process idiom, emitting `rtl_basics_verifier`'s `fsm_def` directly:
    real RTL → extracted FSM → illegal-transition/deadlock checking with no
    hand-written model.
  - Validated against the **ibex_controller** state machine: all 10 states and
    **17/17 transitions** recovered exactly, zero missing, zero spurious.

### Fixed — three parser bugs that only real RTL exposed
- **Instance regex backtracking** — `for(` was parsed as an instance of type
  `fo` named `r` (34 phantom instances in `ibex_alu`). Instantiation now
  requires mandatory whitespace between type and instance name.
- **Truncated case arms** — a non-greedy `begin … end` match stopped at the
  first *inner* `end`, silently dropping transitions after a nested `if`
  (lost `FIRST_FETCH -> DBG_TAKEN_IF`). Replaced with balanced-depth scanning.
- **False combinational loops** — the dataflow graph ignored statement order,
  so the ubiquitous blocking-assignment cascade (`x = a; x = f(x);`) and
  bit-sliced `for` accumulate looked like feedback (7 false loops in
  `ibex_alu`). Procedural blocks are now resolved with **versioned (SSA)
  semantics**: each output is reduced to the *entry* values it depends on, so a
  signal depending on its own entry value is genuine feedback and an ordered
  cascade is not. Verified on five semantic cases plus real Ibex: **0 false
  positives, genuine loops still caught.**
- 10 pytest cases. Full repo sweep: **979 passed, 7 skipped**.

---

## [2.56.0] — 2026-07-18

### Added — batch 4, part 1: formal verification core (level 14)
- **T75 — Formal engine** (`AGENT_H/formal_engine.py`). A real, self-contained
  decision procedure — no SAT binary, no EDA licence:
  - Boolean expression AST (`Var/Not/And/Or/Implies/Iff/Xor/Const`) with
    structural property construction.
  - **Tseitin CNF encoding** (linear size, no distribution blow-up).
  - **DPLL SAT solver** with unit propagation, pure-literal elimination and an
    activity heuristic, plus deletion-based **unsat-core** extraction.
  - Symbolic `TransitionSystem` (init + primed/unprimed transition relation)
    with k-step unrolling.
  - **Bounded model checking**: `bmc_safety`, `bmc_liveness` (lasso witness),
    `reachable`, `deadlock_free`, `mutual_exclusion`, sequential `equivalence` —
    each producing a concrete, replayable **counterexample trace**.
  - **Verdicts are honest**: `violated` (real counterexample), `bounded_proof`
    (no counterexample up to depth k — the default), and `proved` *only* when a
    completeness threshold is supplied. BMC is refutation-complete, not a proof
    method, and the API says so.
  - The solver is **validated against exhaustive brute force** on randomly
    generated formulas in the test-suite, and every returned model is checked to
    actually satisfy its formula.
- **T76 — Formal analysis** (`AGENT_H/formal_analysis.py`):
  - **Coverage** — `cover_property` (reachability of a scenario; an uncovered
    cover means dead stimulus), `unreachable_states`, sound
    `cone_of_influence` reduction with ratio, and `proof_coverage` (which state
    variables any proven property actually constrains).
  - **Debug** — `detect_vacuity` (a `G(a→b)` whose antecedent is unreachable is
    a vacuous pass, flagged HIGH), delta-debugging `minimize_counterexample`,
    causal `explain_counterexample`, and `proof_core` (minimal assumption set
    the proof depends on, via unsat core).
  - **Assertion mining** — Daikon-style `mine_assertions`: propose templates
    (constant, implication, mutual exclusion, one-hot, `|=>` next-cycle,
    bounded `|-> ##[0:k]` response), then eliminate every template falsified by
    an observed sample. Survivors are ranked by support × specificity and
    explicitly labelled `candidate` — observed behaviour is not verified intent.
- 15 pytest cases. Full repo sweep: **969 passed, 7 skipped**.

---

## [2.55.0] — 2026-07-18

### Added — roadmap gap-closing batch 3 of 4 (analytics & intelligence)
- **T71 — Failure analytics** (`AGENT_H/failure_analytics.py`). Canonical
  signatures (hex/num/path/time/indexed-identifier normalisation) + stable
  `fingerprint()`; **clustering** by four signals (exact signature, token
  **Jaccard** log similarity, weighted **stack-trace** overlap where innermost
  frames dominate, **waveform cosine**) via single-link agglomeration;
  **deduplication** with occurrence counts and dedup ratio; **prioritisation**
  (severity × blast radius × recency, critical-area detection, regression-blocker
  flag, first-occurrence run); **trend classification** — new / persistent /
  intermittent / aging / recurring / resolved with a flip rate.
- **T72 — Bug intelligence** (`AGENT_H/bug_intelligence.py`). **Ochiai
  spectrum-based fault localization** (plus Tarantula) ranking RTL files by
  suspiciousness from pass/fail spectra; severity prediction with interpretable
  features; **lifetime prediction from historical medians** (returns `None` +
  zero confidence rather than inventing a number when there is no history);
  **Laplace-smoothed reopen probability**; duplicate-bug detection reusing the
  shared canonical signature; and six-way **root-cause classification**
  (rtl / testbench / constraint / environment / simulator / tool) with evidence
  and an honest `unknown` fallback.
- **T73 — Regression intelligence** (`AGENT_H/regression_intelligence.py`).
  Test-impact analysis (fail-safe: tests with no coverage data are always
  included, never silently skipped); recency-weighted detection rate;
  value/cost prioritisation; budgeted selection that reports **what it dropped
  and why**; **LPT scheduling** (4/3-approximation for makespan) with balance;
  health monitoring where **flakiness = result-flip rate**, so consistently
  failing tests read as broken rather than flaky; incremental plans and a
  measurable CPU/wall-clock cost report.
- **T74 — Dashboards** (`AGENT_H/dashboard.py`). Six standalone HTML views —
  executive, engineer, regression, coverage, bug, failure — with inline SVG
  `sparkline`, `heatmap`, `sankey` and module health `scorecard` (A–F), plus
  native `<details>` drill-down. No JS libraries, no CDN, all content
  HTML-escaped (injection-tested). Generated at the end of the extended
  pipeline once every other report exists.
- All wired into `ava_patched.py`. 26 pytest cases.
  Full repo sweep: **954 passed, 7 skipped**.

---

## [2.54.0] — 2026-07-18

### Added — roadmap gap-closing batch 2 of 4 (interconnect levels 1–3)
- **T67 — RTL basics: FSM / FIFO / memory** (`AGENT_H/rtl_basics_verifier.py`,
  level 1). Reference models for the three blocks every design contains:
  FSM (`fsm_illegal_transition`, `fsm_unknown_state`, `fsm_deadlock`,
  `fsm_unreachable_state` via reachability from reset, `fsm_onehot_violation`);
  FIFO (`fifo_overflow`/`underflow`/`ordering`/`flag_error`/`occupancy`/
  `gray_pointer`); memory (`mem_read_mismatch` against a shadow memory,
  `mem_out_of_bounds`, `mem_uninitialised_read`, `mem_byte_enable`,
  `mem_port_collision`, `mem_ecc_undetected`). Blocks with no `*_def`
  declaration are ignored — never a false positive.
- **T68 — SoC peripherals** (`AGENT_H/soc_peripheral_verifier.py`, level 19):
  **GPIO** (direction, read-back, interrupt condition), **SPI** (CPOL/CPHA
  sampling edge, CS protocol, MSB/LSB bit order), **I²C** (START/STOP framing,
  SDA-stable-while-SCL-high, ACK/NACK, arbitration), **Timer** (period,
  overflow flag) and **PWM** (duty, period, with tolerance). Complements the
  existing DMA/UART/CRYPTO checkers in `peripheral_verifier`.
- **T69 — Interconnects** (`AGENT_H/interconnect_verifier.py`, level 5):
  **Wishbone** (handshake, cycle, pipelined stall), **AXI4-Lite**
  (VALID-stable-until-READY, no-burst/no-exclusive subset rules, response
  pairing), **AXI-Stream** (TVALID stability, payload stability, TLAST/packet
  length, TKEEP/TSTRB reserved combinations), **TileLink** (TL-UL/TL-UH opcode
  legality, source-id reuse in flight, A/D response pairing, size/alignment).
  Extends `bus_verifier` (AXI4/AHB/APB).
- **T70 — Advanced interconnects** (`AGENT_H/advanced_link_verifier.py`,
  level 3): shared link-layer checks for **PCIe / CXL / UCIe / CCIX / NVLink /
  OpenCAPI** (sequence gap/duplicate, CRC-FEC undetected error, flow-control
  credit overflow/leak, ACK-NAK/replay, LTSSM state legality) plus
  protocol-specific **PCIe ordering**, **CXL** device-type and coherence
  pairing, **UCIe** module/lane config, **Ethernet MAC** (runt/giant/FCS/IPG)
  and **NoC** (XY turn-model violations + cyclic channel-dependency deadlock
  via a graph cycle finder).
  *Scope is stated honestly in the module docstring: these are link/transaction
  layer invariants, not a PCIe-SIG/CXL compliance suite, and no PHY modelling.*
- All four wired into `ava_patched.py::_run_extended_pipeline`.
- 24 pytest cases. Full repo sweep: **928 passed, 7 skipped**.

---

## [2.53.0] — 2026-07-18

### Added — roadmap gap-closing batch 1 of 4
- **T64 — Power-Aware Verification** (`AGENT_H/power_verifier.py`) — **opens
  taxonomy level 15, previously entirely unstarted.** A power-domain state
  machine checking UPF/CPF-style intent: `power_gated_activity` (state changed
  under a gated clock), `power_off_activity`, `power_isolation` (un-clamped
  output from a collapsed rail), `power_retention` / `power_retention_leak`,
  `power_sequencing`, `power_dvfs_opp` (operating-point legality) and
  `power_dvfs_order` (unsafe V/F transition ordering). Additive
  `power_trace.jsonl`; OPP checks skip cleanly with no table.
- **T65 — CDC / RDC Checker** (`AGENT_H/cdc_verifier.py`, upgrades AGENT_J from
  🟡) — structural crossing rules: `cdc_unsynchronized`, `cdc_shallow_sync`
  (< 2 flop stages), `cdc_multibit_unsafe` (wide bus through plain FF sync),
  `cdc_gray_violation` (>1 bit changed on a declared gray bus),
  `cdc_handshake_protocol` (four-phase req/ack), `cdc_reset_crossing`
  (removal/recovery), `cdc_glitch_source`. Same-domain signals are never
  flagged. Additive `cdc_trace.jsonl`.
- **T66 — Equivalence Checker** (`AGENT_H/equivalence_verifier.py`, upgrades
  AGENT_L from 🟡) — three engines: **exhaustive** combinational equivalence
  (a genuine proof over ≤2²⁰ assignments, with concrete counterexamples),
  latency-tolerant **sequential** comparison (finds the retiming offset instead
  of reporting spurious mismatches), and I/O-trace equivalence. Reports
  `equiv_incomplete` honestly when the input space is too large to enumerate
  rather than claiming a proof.
- All three wired into `ava_patched.py::_run_extended_pipeline`.
- 18 pytest cases. Full repo sweep: **904 passed, 7 skipped**.

---

## [2.52.0] — 2026-07-09

### Added
- **T63 — Vector GHASH Checker** (`AGENT_H/vghash_verifier.py`, Zvkg). Golden
  reference for the GF(2¹²⁸) primitives behind AES-GCM authentication:
  - `vgmul.vv` — GHASH multiply `vd ← vd ⊗ vs2`.
  - `vghsh.vv` — GHASH add-multiply `vd ← (vd ⊕ vs1) ⊗ vs2`.
  - Carry-less multiply mod `x¹²⁸+x⁷+x²+x+1` with the spec's `brev8`
    within-byte reversal and shift/`0x87` reduction; 128-bit / 4-word groups.
  - **Validated two independent ways**: (1) agreement with a textbook **NIST
    SP 800-38D** GF(2¹²⁸) multiply on random operands, and (2) the GHASH
    recurrence reproduces **NIST GCM Test Case 2** (`f38cbb1a…b6b0f885`).
    Also asserts `vgmul == vghsh(vs1=0)`, commutativity and identity.
  - **vghash_result** (HIGH). Additive `vghash_trace.jsonl` (32-hex or 4-word).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vghash`,
  `run_from_manifest` → `vghash_report.json`).
- 6 pytest cases (`tests/test_extended_agents.py::TestVGHASHVerifier`).
  Completes the Zvk vector-crypto family (Zvkned/Zvknh/Zvksh/Zvksed/**Zvkg**).
  Full repo sweep: **886 passed, 7 skipped**.

---

## [2.51.0] — 2026-07-09

### Added
- **T62 — Vector SM4 Checker** (`AGENT_H/vsm4_verifier.py`, Zvksed). Golden
  reference for the RISC-V *vector* SM4 block-cipher instructions:
  - `vsm4r.[vv,vs]` — four SM4 cipher rounds (cipher linear `L`, S-box subword).
  - `vsm4k.vi` — four SM4 key-expansion rounds, round-key group from the `rnd`
    immediate (`uimm[2:0]`), with the CK round-constant table + key linear `L'`.
  - 128-bit / 4-word groups; reuses the scalar SM4 S-box (`sm4_verifier`).
  - **Validated end-to-end against GB/T 32907** — composing a full key schedule
    + 32-round encryption reproduces the published ciphertext
    `681edf34…536e4246`; decryption (round keys reversed) round-trips.
  - **vsm4_result** (HIGH). Additive `vsm4_trace.jsonl` (4-word groups).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vsm4`,
  `run_from_manifest` → `vsm4_report.json`).
- 5 pytest cases (`tests/test_extended_agents.py::TestVSM4Verifier`). Completes
  the vector-crypto suite: Zvkned (AES) + Zvknh (SHA-2) + Zvksh (SM3) + Zvksed
  (SM4). Full repo sweep: **880 passed, 7 skipped**.

---

## [2.50.1] — 2026-07-09

### Fixed
- **AGENT_C schema consolidation** — the ISS commit-log path was on schema
  v2.1.0 (name-keyed `regs`/`csrs` dicts) but `run_iss.validate_commitlog` still
  hard-coded a `"2.0.0"` schema check, and `AGENT_C/test_spike_parser.py` /
  `test_run_iss_integration.py` still asserted the old v2.0.0 list-of-`{rd,value}`
  shape. Pointed the validator at the imported `SCHEMA_VERSION` constant (so it
  can't drift again) and migrated the stale assertions to the v2.1.0 dict form.
- Full repository test sweep now green: **875 passed, 7 skipped** across
  `tests/` + `AGENT_C/` + `AGENT_D/` + `AGENT_E/` (was 33 failing in AGENT_C).
  AGENT_E's compliance-report `schemaversion` (2.0.0) is a separate, internally
  consistent versioning and was intentionally left unchanged.

---

## [2.50.0] — 2026-07-09

### Added
- **T61 — AES Key-Schedule Checkers** (Zkne/Zvkned, FIPS-197-validated).
  - **Scalar `aes64ks1i`** added to `AGENT_H/aes_verifier.py` (RV64 key-schedule
    instruction 1: `rs1[63:32]` → RotWord/SubWord/Rcon, `(tmp^rc)@(tmp^rc)`;
    `rnum` immediate 0x0–0xA). Rides the commit log with the shadow regfile,
    alongside the existing `aes64ks2`.
  - **New `AGENT_H/vaeskf_verifier.py`** — vector forward key schedule
    `vaeskf1.vi` (AES-128) and `vaeskf2.vi` (AES-256) on 128-bit / 4-word
    groups, transcribing the authoritative sail incl. the out-of-range
    immediate projection. **vaeskf_result** (HIGH), additive
    `vaeskf_trace.jsonl`.
  - **Validation**: iterating `aes64ks1i`+`aes64ks2` reproduces the full FIPS-197
    AES-128 expanded key (`a0fafe17…b6630ca6`); `vaeskf1` likewise; `vaeskf2`
    reproduces a full AES-256 (Nk=8) expansion vs a textbook reference.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vaeskf`,
  `run_from_manifest` → `vaeskf_report.json`).
- 7 pytest cases (`TestAESKeySchedule`, `AESVerifier` `aes64ks1i` path).
  Closes the last crypto key-schedule gap.

---

## [2.49.0] — 2026-07-09

### Added
- **T60 — Vector SM3 Checker** (`AGENT_H/vsm3_verifier.py`, Zvksh). Golden
  reference for the RISC-V *vector* SM3 hash instructions:
  - `vsm3me.vv` — SM3 message expansion (8 new schedule words per 256-bit group,
    `ZVKSH_W` = P1-based recurrence).
  - `vsm3c.vi` — SM3 compression, **two rounds** per instruction selected by the
    `rnds` immediate; transcribes the authoritative sail (per-round `SS1/SS2/
    TT1/TT2`, `FFj/GGj/Tj`, the `rev8` big/little-endian swaps, and the rolled
    `{G1,G2,E1,E2,C1,C2,A1,A2}` output packing).
  - **Validated end-to-end against GB/T 32905-2016** — composing full SM3 from
    `vsm3me` + `vsm3c` reproduces `"abc"` → `66c7f0f4…8f4ba8e0`, `"abcd"×16` →
    `debe9ff9…9c0c5732`, and the empty-string digest, proving the round math,
    byte-swaps, and element-group packing together.
  - **vsm3_result** (HIGH). Additive `vsm3_trace.jsonl` (8-word groups).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vsm3`,
  `run_from_manifest` → `vsm3_report.json`).
- 5 pytest cases (`tests/test_extended_agents.py::TestVSM3Verifier`). Completes
  the vector-crypto tier (Zvkned + Zvknh + Zvksh).

---

## [2.48.0] — 2026-07-09

### Added
- **T59 — Vector SHA-2 Checker** (`AGENT_H/vsha_verifier.py`, Zvknha/Zvknhb).
  Golden reference for the RISC-V *vector* SHA-2 instructions:
  - `vsha2ms.vv` — message-schedule expansion (4 new words per element group,
    `Wt = σ₁(W[t-2]) + W[t-7] + σ₀(W[t-15]) + W[t-16]`).
  - `vsha2ch.vv` / `vsha2cl.vv` — two-round hash compression; `cl` consumes the
    low two `vs1` words, `ch` the high two (round constant is pre-added in
    software per the spec, so the golden takes the already-`+K` words).
  - **SEW-selected algorithm**: SEW=32 → SHA-256, SEW=64 → SHA-512.
  - **Validated end-to-end against `hashlib`** — composing a full multi-block
    SHA-256 and a SHA-512 purely from `vsha2ms` + `vsha2c` reproduces the exact
    published digests (`ba7816bf…`, `ddaf35a1…`), proving both the arithmetic
    **and** the element-group layout.
  - **vsha_result** (HIGH). Additive `vsha_trace.jsonl` (4-word groups, `sew`).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vsha`,
  `run_from_manifest` → `vsha_report.json`).
- 6 pytest cases (`tests/test_extended_agents.py::TestVSHAVerifier`, incl. the
  hashlib full-hash validations for SHA-256/512 and the cl/ch word-selection).
  Second vector-crypto agent (Zvk).

---

## [2.47.0] — 2026-07-09

### Added
- **T58 — Vector AES Checker** (`AGENT_H/vaes_verifier.py`, Zvkned). Golden
  reference for the RISC-V *vector* AES round instructions — `vaesef`/`vaesem`
  (encrypt final/middle), `vaesdf`/`vaesdm` (decrypt), `vaesz` (round-key XOR) —
  each on **128-bit element groups** (one full AES state per group):
  - Full-128 ShiftRows + SubBytes + MixColumns, **reusing the FIPS-197-validated
    scalar AES core** (`aes_verifier` S-box / GF(2⁸) MixColumns).
  - Encrypt round validated against the **FIPS-197 round vector** (key 0:
    `193de3be… → 046681e5…`); the decrypt round is the standard inverse cipher
    (AddRoundKey → InvMixColumns → InvShiftRows → InvSubBytes) and **round-trips**
    every encrypt round (tested).
  - **vaes_result** (HIGH) — computed group ≠ reported group. Additive
    `vaes_trace.jsonl` (128-bit values as 32-hex strings).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vaes`,
  `run_from_manifest` → `vaes_report.json`).
- 4 pytest cases (`tests/test_extended_agents.py::TestVAESVerifier`, incl. the
  FIPS-197 vector + decrypt round-trip) + 7 standalone. First **vector-crypto**
  agent (Zvk).

---

## [2.46.0] — 2026-07-09

### Added
- **T57 — SM4 Scalar Cryptography Checker** (`AGENT_H/sm4_verifier.py`). Golden
  reference for the RISC-V SM4 instructions (Zksed) — `sm4ed` (cipher round) and
  `sm4ks` (key-schedule round) — the Chinese national block cipher (GB/T
  32907-2016):
  - Standard 256-entry SM4 S-box + the two linear transforms
    (`L = x⊕x⋘2⊕x⋘10⊕x⋘18⊕x⋘24`, `L' = x⊕x⋘13⊕x⋘23`); byte-select `bs`,
    rotate-by-`8·bs`, XOR into `rs1`.
  - **Validated against the GB/T 32907 test vector** — the test suite composes
    the module's `sm4ed`/`sm4ks` into a full SM4-128 encryption and checks the
    published ciphertext `681edf34d206965e86b3e94f536e4246` exactly; plus S-box
    permutation and the T-function composition property. Not self-referential.
  - **sm4_result** (HIGH) — committed `rd` ≠ golden. Source operands via the
    shadow register file; rides the standard commit log.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_sm4`, runs on
  `rtl_log`, writes `sm4_report.json`).
- 4 pytest cases (`tests/test_extended_agents.py::TestSM4Verifier`, incl. the
  GB/T vector) + 6 standalone. **Crypto coverage is now complete for the scalar
  suite: AES + SHA-256/512 + SM3 + SM4 + Zbkb/Zbkx.**

### Fixed
- **AGENT_D bug-report serialization** (`compare_commitlogs.py`) — `to_dict`
  used `dataclasses.asdict()`, which crashes on the `CompareStats.mismatch_by_type`
  **defaultdict** field on Python 3.10 ("first argument must be callable or
  None"), breaking every bug-report emission. Rebuilt `to_dict` from `vars()`
  with defaultdict→dict coercion (found by the base-agent health check; verified
  by a standalone repro).

---

## [2.45.0] — 2026-07-09

### Added
- **AGENT_A semantic analyzer** (`AGENT_A/semantic_analyzer.py`) — fills the one
  base-pipeline gap: AGENT_A previously held only the v2.1.0 schemas +
  `interfaces.md` (the `SemanticMap` logic lived inside the orchestrator). Now a
  real Phase-1 module:
  - **Schema validation** (stdlib-only, no `jsonschema`) — `validate_record`
    checks commit-log records (required `schema_version`/`seq`/`pc`/`disasm`,
    integer `seq`, 0x-hex `pc`, object `regs`/`csrs`, array `mem_reads`/
    `mem_writes` with `addr`, `trap.cause`); `validate_manifest` checks the run
    manifest (required fields, `status` enum, schema version).
  - **DUT extraction** — `extract_dut` parses Verilog/SystemVerilog for the
    module name, ports (direction + width, incl. comma-separated port lists),
    and clock/reset pins.
  - `SemanticAnalyzer.analyze()` + `run_from_manifest` → `semantic_report.json`;
    exported from `AGENT_A/__init__.py`.
- 4 pytest cases (`tests/test_extended_agents.py::TestSemanticAnalyzer`) + 9
  standalone.

---

## [2.44.0] — 2026-07-09

### Added
- **T56 — AES Scalar Cryptography Checker** (`AGENT_H/aes_verifier.py`). Golden
  reference for the RV64 AES instructions (Zkne/Zknd): `aes64es`/`aes64esm`
  (encrypt round, final/middle), `aes64ds`/`aes64dsm` (decrypt), `aes64im`
  (inverse MixColumns for key schedule), `aes64ks2`.
  - Full AES core: 256-entry S-box + inverse, GF(2⁸) `xtime`/`gmul`,
    forward/inverse **MixColumns**, and the RV64 **ShiftRows** byte layout
    (low-8-byte selection `[0,5,10,15,4,9,14,3]`; the round's high half is the
    same instruction with operands swapped).
  - **Validated against FIPS-197** — the test suite checks `aes64esm` reproduces
    the Appendix B round-1 SubBytes→ShiftRows→MixColumns output
    (`046681e5…2806264c`) exactly, `aes64es` matches the published
    ShiftRows+SubBytes, MixColumns matches §4.3 (`db 13 53 45 → 8e 4d a1 bc`),
    and decrypt/`aes64im` invert their forward transforms. The golden is
    provably correct, **not** self-referential.
  - **aes_result** (HIGH) — committed `rd` ≠ golden. Source operands via the
    shadow register file; rides the standard commit log.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_aes`, runs on
  `rtl_log`, writes `aes_report.json` when AES ops present).
- 4 pytest cases (`tests/test_extended_agents.py::TestAESVerifier`, incl. the
  FIPS-197 vector) + 9 standalone. Crypto coverage now: **AES + SHA-256/512 +
  SM3 + Zbkb/Zbkx**.

---

## [2.43.0] — 2026-07-09

### Added
- **T55 — Zacas Compare-and-Swap Checker** (`AGENT_H/cas_verifier.py`). Golden
  checker for the `amocas.w/.d/.q` atomic compare-and-swap — the primitive all
  lock-free/concurrent code is built on, where a subtly-wrong CAS silently
  corrupts every lock and queue that uses it:
  - **cas_return** (HIGH) — `rd` after the op must equal the old memory value.
  - **cas_success** (HIGH) — when `mem_old == compare`, memory becomes `swap`.
  - **cas_fail** (HIGH) — when `mem_old != compare`, memory is unchanged.
  - Width (`.w/.d/.q`) masks the compared values. Metrics: ops / successes /
    failures. Additive `cas_trace.jsonl`; clean no-op when absent.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_cas`,
  `run_from_manifest` → `cas_report.json`).
- 5 pytest cases (`tests/test_extended_agents.py::TestCASVerifier`) + 10
  standalone.

---

## [2.42.0] — 2026-07-09

### Added
- **Zbkb / Zbkx — bit-manipulation for cryptography** in `crypto_verifier.py`
  (`zbk_one` / `zbk_two` golden functions):
  - **Zbkb**: `pack`/`packh`/`packw` (combine register halves/bytes), `brev8`
    (reverse bits within each byte), `zip`/`unzip` (RV32 bit interleave).
  - **Zbkx**: `xperm8` / `xperm4` (byte / nibble permutation, `rs2` = index
    vector).
  - Two-source operand handling + RV32/RV64 auto-detection; reuses the shadow
    register file. Same `crypto_result` (HIGH) check.
- 2 new in-repo pytest cases (independent-reference golden cross-check +
  round-trip identity `unzip(zip(x))==x`) + 8 standalone. The scalar-crypto
  agent now covers **SHA-256/512 + SM3 + Zbkb/Zbkx**.

---

## [2.41.0] — 2026-07-09

### Added
- **T54 — Scalar Cryptography Checker** (`AGENT_H/crypto_verifier.py`). Golden
  reference for the RISC-V scalar-crypto transform instructions — pure
  single-source bit functions with an exact model, where a mismatch is an
  unambiguous (and security-critical) datapath bug:
  - **SHA-256** (`sha256sig0/sig1/sum0/sum1`, 32-bit), **SHA-512**
    (`sha512sig0/sig1/sum0/sum1`, RV64 64-bit), **SM3** (`sm3p0/p1`) — each
    recomputed from the standard ROTR/ROTL/SHR/XOR recipe and compared to the
    committed `rd`.
  - **crypto_result** (HIGH) — committed `rd` ≠ golden transform of `rs1`.
  - Source `rs1` recovered from a **golden shadow register file**; runs on the
    standard commit log (no separate trace). Per-op metrics.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_crypto`, runs on
  `rtl_log`, writes `crypto_report.json` when crypto ops present).
- 6 pytest cases (`tests/test_extended_agents.py::TestCryptoVerifier`, including
  an independent-reference cross-check of the golden model) + 10 standalone.

---

## [2.40.0] — 2026-07-09

### Added
- **T53 — Load/Store Queue Checker** (`AGENT_H/lsq_verifier.py`). Golden checker
  for single-core store-to-load forwarding and memory disambiguation — the
  intra-core LSQ machinery (cross-core ordering is the coherence/consistency
  agents). Rides the **standard commit log** (`mem_reads` = loads,
  `mem_writes` = stores), no separate trace:
  - **lsq_forward** (HIGH) — a load whose address has a program-order-older
    store must observe the **youngest** such store's value (store-to-load
    forwarding); catches missing forwarding (stale memory read), forwarding from
    the wrong store, and a load bypassing an older store it should have seen
    (memory-ordering / disambiguation violation).
  - **lsq_store_order** (HIGH, when commit cycles present) — stores to the same
    address drain to memory in program order.
  - **Soundness:** a load with no earlier in-trace store to its address is
    skipped (its value comes from un-modelled initial memory), so no false
    positives. Metrics: loads, stores, forwards-checked, addresses.
- Wired into `ava_patched.py::_run_extended_pipeline` as a commit-log verifier
  (`_lsq`, runs on `rtl_log`, writes `lsq_report.json` when memory ops present).
- 7 pytest cases (`tests/test_extended_agents.py::TestLSQVerifier`) + 12
  standalone.

---

## [2.39.0] — 2026-07-09

### Added
- **T52 — Out-of-Order Scoreboard Checker** (`AGENT_H/ooo_verifier.py`). Golden
  checker for OOO *scheduling* correctness (the scoreboard / Tomasulo / ROB
  discipline that lets instructions execute out of order while preserving
  sequential semantics — a level the pipeline verifier's in-order model doesn't
  cover):
  - **ooo_commit_order** (HIGH) — instructions must **commit in program order**
    (ROB retires in order); commit cycles non-decreasing in program order.
  - **ooo_raw_hazard** (HIGH) — an instruction may **issue only after** the
    newest earlier producer of each source register has **completed** (RAW
    respected through forwarding; issue == producer-complete is legal).
  - **ooo_exec_timing** (HIGH) — `issue ≤ complete ≤ commit` per instruction.
  - **ooo_rename** (MED) — no two in-flight (issue…commit) instructions may
    share a physical destination register.
  - **ooo_squash** (MED) — a squashed (mis-speculated) instruction must never
    commit.
  - Metrics: instruction count, **max in-flight (reorder depth)**, mean
    issue→commit latency. `src`/`dst` parsed from the disassembly when not given
    explicitly; scheduling fields read from an `ooo` sub-dict or top level.
- Wired into `ava_patched.py::_run_extended_pipeline` as a commit-log verifier
  (`_ooo`, runs on `rtl_log`, writes `ooo_report.json` when OOO fields present).
- 7 pytest cases (`tests/test_extended_agents.py::TestOOOVerifier`) + 14
  standalone.

---

## [2.38.0] — 2026-07-09

### Added
- **APLIC (Advanced PLIC, direct-delivery)** in `aia_verifier.py` — a new
  `APLICModel` completing the AIA family alongside IMSIC. `topi`/`claimi`
  arbitration with APLIC's distinctive semantics:
  - **aplic_topi** (HIGH) — selects the **lowest `iprio`** (APLIC priority is
    *smaller = higher*, unlike PLIC; `iprio 0` reserved → treated as 1) among
    sources that are pending (`setip`) ∧ enabled (`setie`) ∧ **active**
    (`sourcecfg` not inactive/delegated) ∧ `iprio < ithreshold`, gated by
    `idelivery`; ties → lowest identity.
  - **aplic_threshold** (HIGH) — selected `iprio ≥ ithreshold` (masked).
  - **aplic_inactive** (HIGH) — selected source inactive/delegated or not
    pending+enabled.
  - **aplic_delivery** (HIGH) — `topi ≠ 0` while `idelivery` off.
  - New ops `aplic_config` / `aplic_topi` in the same `aia_trace.jsonl`.
- 3 new in-repo pytest cases (`TestAIAVerifier`) + 11 standalone. The interrupt
  architecture now spans **PLIC + CLINT + CLIC + AIA (IMSIC + APLIC)**.

---

## [2.37.0] — 2026-07-09

### Added
- **Canonical trace synthesizer** (`AGENT_H/demo_traces.py`) — emits a
  well-formed, *passing* example of every trace the extended tier consumes (an
  enriched `rtl_commit.jsonl` plus `coherence_/consistency_/interrupt_/debug_/
  hypervisor_/aia_trace` and `reset_snapshot`) and a matching run manifest via
  `write_demo_run(run_dir)`. Serves as (a) the reference contract the ISS/RTL
  adapters should populate, and (b) an integration harness.
- **Phase-6 end-to-end integration test**
  (`tests/test_agents.py::TestPhase6Integration`) — drives every extended-tier
  agent against a synthesized run and asserts each one **fires** (`status ==
  completed`, not skipped) and **passes** on clean input, plus that the
  commit-log agents (vector / perf-counter / branch-predictor / coverage) are
  active on the enriched log. Closes the integration gap from ADR-001.

### Changed
- **Split the test suite** — T50 (Hypervisor), T51 (AIA/IMSIC) and the Phase-6
  integration test moved from `tests/test_agents.py` (now 4605 lines) to
  `tests/test_extended_agents.py`, keeping each module under the workspace
  mount's file-serving cap (ADR-001 action item #5). Run with
  `pytest tests/ --import-mode=importlib -p no:cacheprovider -q`.

### Verified
- Full in-repo suite (whole `tests/` directory): **532 passed, 1 skipped**.

---

## [2.36.0] — 2026-06-30

### Added
- **T51 — AIA / IMSIC Checker** (`AGENT_H/aia_verifier.py`). Golden checker for
  the Advanced Interrupt Architecture's IMSIC (Incoming MSI Controller) `topei`
  (top external interrupt) selection — the message-signaled counterpart to the
  PLIC/CLIC wired controllers:
  - **imsic_topei** (HIGH) — `topei` returns the **smallest identity number**
    (IMSIC priority = identity, smaller = higher) among interrupts that are
    pending (`eip`) AND enabled (`eie`) AND below `eithreshold`, gated by
    `eidelivery`.
  - **imsic_delivery** (HIGH) — `topei ≠ 0` while `eidelivery` is off.
  - **imsic_threshold** (HIGH) — selected identity ≥ `eithreshold` (masked).
  - **imsic_disabled** (HIGH) — selected identity not both pending and enabled.
  - Additive `aia_trace.jsonl` contract (`imsic_config` + `imsic_topei`).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_aia`,
  `run_from_manifest` → `aia_report.json`).
- 7 new pytest cases (`TestAIAVerifier`) + 9 standalone. Interrupt architecture
  now spans **PLIC + CLINT + CLIC + AIA/IMSIC**.

---

## [2.35.0] — 2026-06-30

### Added
- **T50 — Hypervisor Two-Stage Translation Checker**
  (`AGENT_H/hypervisor_verifier.py`). Golden checker for the RISC-V Hypervisor
  (H) extension's defining feature: a guest virtual address is translated by the
  **VS-stage** (`vsatp`) to a guest physical address, which the **G-stage**
  (`hgatp`) translates to a supervisor/host PA (`TwoStageMMU`).
  - Verifies the **composition** and the H-specific **fault semantics** that no
    non-virtual core has: a VS-stage fault is an *ordinary* page fault
    (exec/load/store = 12/13/15), a G-stage fault is a distinct *guest*-page
    fault (20/21/23); per-stage permissions checked independently.
  - **htrans_result** (HIGH) — composed supervisor PA wrong.
  - **htrans_fault** (HIGH) — fault missing / spurious / wrong cause / wrong
    stage.
  - Scope: each stage is supplied as its resolved VPN→(GPN,perms) /
    GPN→(PPN,perms) mapping — the multi-level page-table *walk* of a single
    stage is already covered by `vm_verifier` / `sv_mmu_verifier`, so this agent
    focuses on the two-stage composition + fault classification.
  - Additive `hypervisor_trace.jsonl` contract (`config` + `translate`).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_hyp`,
  `run_from_manifest` → `hypervisor_report.json`).
- 8 new pytest cases (`TestHypervisorVerifier`) + 10 standalone.

---

## [2.34.0] — 2026-06-30

### Added
- **CLIC (Core-Local Interrupt Controller / fast interrupts)** in
  `interrupt_verifier.py` — a new `CLICModel` and golden arbitration:
  - **clic_arbitration** (HIGH) — the presented interrupt is the highest
    `clicintctl` (level in the top `nlbits`, priority below, so a raw compare
    orders level-then-priority) among pending ∧ enabled interrupts, ties broken
    to the **highest** interrupt id (vs. PLIC's lowest).
  - **clic_threshold** (HIGH) — a presented interrupt's level must exceed
    `mintthresh`.
  - **clic_disabled** (HIGH) — a not-enabled interrupt is never presented.
  - New ops `clic_config` / `clic_claim` (sharing the `pending` stream) in the
    same `interrupt_trace.jsonl`.
- 2 new in-repo pytest cases + 7 standalone (highest-level, tie→priority,
  tie→highest-id, wrong-pick, threshold, disabled, none-above-threshold).

---

## [2.33.0] — 2026-06-30

### Added
- **T49 — Reset-State Checker** (`AGENT_H/reset_verifier.py`). Golden checker for
  the RISC-V architectural reset state — a wrong reset value silently corrupts
  every boot and is untouched by the runtime verifiers. Over a reset snapshot
  (priv / PC / CSRs):
  - **reset_priv** (HIGH) — resets into M-mode.
  - **reset_mstatus_mie** (HIGH) — `mstatus.MIE = 0` (interrupts disabled).
  - **reset_mstatus_mprv** (HIGH) — `mstatus.MPRV = 0`.
  - **reset_pc** (HIGH) — PC equals the reset vector (`expected.pc` /
    `reset_vector`).
  - **reset_misa** (MEDIUM) — if `misa` is implemented, MXL is valid (1/2/3,
    RV32/64 auto-detected) and a base-integer bit (I/E) is set.
  - **reset_csr** (HIGH) — every CSR in `expected.csrs` matches its reset value.
  - Accepts one snapshot or a multi-hart list.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_reset`,
  `run_from_manifest` → `reset_report.json`).
- 8 new pytest cases (`TestResetVerifier`) + 12 standalone.

---

## [2.32.0] — 2026-06-30

### Added
- **T48 — Debug & Trigger Module Checker** (`AGENT_H/debug_verifier.py`).
  Golden checker for the RISC-V Debug spec + hardware Trigger (breakpoint/
  watchpoint) module — a level the trap/privilege agents don't cover:
  - **Trigger (mcontrol)** golden match: a trigger fires iff its access type
    (execute/load/store) is enabled, the privilege is enabled, and `tdata2`
    matches the accessed address (execute ⇒ PC, load/store ⇒ data addr).
    `trigger_missed` (matched but didn't fire), `trigger_spurious` (fired with
    no match), `trigger_cause` (a debug-entering fire must set `dcsr.cause=2`).
  - **Debug entry**: `dcsr.cause` per source (ebreak=1, trigger=2, haltreq=3,
    step=4, resethaltreq=5) via `debug_cause`; `dpc` = halted PC via
    `debug_dpc`; single-step runs exactly one instruction via `step_count`.
  - **Abstract commands**: must run only while halted (`abstract_nothalted`) and
    an access-register read returns the true value (`abstract_result`).
  - Additive `debug_trace.jsonl` contract
    (`trigger_config`/`exec`/`load`/`store`/`halt`/`step`/`resume`/`abstract`).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_debug`,
  `run_from_manifest` → `debug_report.json`).
- 9 new pytest cases (`TestDebugVerifier`) + 12 standalone.

---

## [2.31.0] — 2026-06-30

### Added
- **T47 — Performance-Counter Checker** (`AGENT_H/perf_counter_verifier.py`).
  Golden checker for `mcycle` / `minstret` / `mcountinhibit`, reading the
  `perf_counters` field the **standard commit log** already carries — so it needs
  no separate trace and runs in the normal pipeline.
  - **perf_instret_increment** (HIGH) — `minstret` increases by exactly 1 per
    retired instruction; 0 when IR-inhibited; a trapping (non-retiring) record
    may be 0 or 1.
  - **perf_cycle_monotonic** (HIGH) — `mcycle` is non-decreasing (superscalar
    retire ⇒ delta 0 allowed), and exactly 0 when CY-inhibited.
  - Metrics: cycles/instret spanned, IPC, CPI. Clean no-op when no record
    carries `perf_counters`.
- Wired into `ava_patched.py::_run_extended_pipeline` as a commit-log verifier
  (`_perfcnt`, runs on `rtl_log`, writes `perf_counter_report.json`).
- 8 new pytest cases (`TestPerfCounterVerifier`) + 11 standalone.

---

## [2.30.0] — 2026-06-30

### Added
- **T46 — Interrupt Controller Checker** (`AGENT_H/interrupt_verifier.py`).
  Golden model of the RISC-V interrupt controllers, a verification level the
  trap/privilege agents don't cover (they check the CSR side of an already-
  delivered trap, not the controller that decides *which* interrupt fires):
  - **PLIC** priority arbitration — `claim` must return the highest-priority
    source that is pending AND enabled for the context AND priority > threshold,
    ties broken to the lowest source id, priority 0 = never
    (`plic_claim_wrong`); a source at/below threshold or at priority 0 is never
    claimable (`plic_threshold`, `plic_priority0`); claim clears pending (state
    progression verified by the golden `PLICModel`).
  - **CLINT** — timer interrupt `MTIP` set iff `mtime >= mtimecmp`
    (`clint_mtip`); software interrupt `MSIP` equals the written bit
    (`clint_msip`).
  - Additive `interrupt_trace.jsonl` contract
    (`config`/`pending`/`claim`/`complete`/`clint`). Clean no-op without a trace.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_interrupt` import,
  `EXTENDED_AGENTS_AVAILABLE`, `run_from_manifest` → `interrupt_report.json`).
- 9 new pytest cases (`TestInterruptVerifier`) + 12 standalone (priority,
  threshold, priority-0, tie-break, claim-clears-pending, disabled/no-pending,
  CLINT mtip/msip, robustness, schema, manifest).

---

## [2.29.0] — 2026-06-30

### Added
- **Consistency coverage** — the memory-consistency level now feeds the closed
  self-evolving loop (mirroring the coherence-coverage work).
  `memory_model_verifier.consistency_coverage_bins()` / `consistency_universe()`
  emit `mmpair:{store_load,load_load,store_store,load_store}` (the po pair types
  / reordering opportunities present) and `mmsync:{fence,aq,rl,rmw}` (ordering
  mechanisms exercised) — an 8-bin universe (weights 2–3 → real holes).
  `coverage_collector` accepts `consistency_execution=` and merges them into the
  same `coverage_summary.json` (new `mmpair`/`mmsync` categories);
  `stimulus_generator` has matching templates that emit minimal
  `consistency_execution` seeds, self-validating. The loop closes the full
  register/value/cross/operand/coherence/consistency universe with generated
  stimulus.
- 1 in-repo pytest case (`test_consistency_coverage_and_loop`) + 5 standalone.

---

## [2.28.0] — 2026-06-30

### Added
- **RVWMO enrichment** of the memory-consistency checker
  (`memory_model_verifier.py`) — the RISC-V synchronization mechanisms real
  concurrent code depends on:
  - **Acquire/release** (`.aq` / `.rl`, RCsc) — an acquire load is ordered
    before every later op in program order; every earlier op is ordered before a
    release store. Restores ordering weak RVWMO otherwise drops. (Test: a
    release+acquire MP is forbidden; release *alone* is insufficient.)
  - **Fence predecessor/successor sets** (`FENCE pr,pw,sr,sw`) — a fence now
    orders only accesses whose types are in its predecessor/successor sets, so
    `FENCE r,r` correctly leaves a store→load relaxed while `FENCE rw,rw` orders
    it. (Default = full `rw,rw`.)
  - **RMW atomicity axiom** — for an atomic read-modify-write (LR/SC, AMO,
    grouped by `rmw` id), no store may be coherence-interposed between the
    atomic's read and its write; an interposing store breaks atomicity and is
    reported HIGH with a `load → interposed store(s) → write` witness.
- 4 new in-repo pytest cases (release/acquire, fence r/w sets, RMW atomicity)
  + 7 standalone.

---

## [2.27.0] — 2026-06-30

### Added
- **T45 — Memory-Consistency Checker** (`AGENT_H/memory_model_verifier.py`). The
  verification level *above* cache coherence: coherence governs one location,
  consistency governs ordering *across* locations — the missing-fence / illegal-
  reordering bugs that are the hardest and most severe in multicore. Rigorous
  **axiomatic** ("herd"-style) verification for **SC / TSO / RVWMO**:
  - Builds the standard relations from an observed execution — program order
    (po), **preserved** program order (ppo, model-specific), reads-from
    (rf / external rfe), coherence order (co), from-read (fr), and fence order.
  - Checks two acyclicity axioms: **sc-per-location**
    (`po-loc ∪ rf ∪ co ∪ fr`, i.e. coherence) and the model's **global order**
    (`ppo ∪ fence ∪ rfe ∪ co ∪ fr`). A **cycle = the execution is not permitted
    by the model** = a real consistency bug, reported HIGH with the offending
    cycle as a witness.
  - `ppo` per model: `sc` keeps all po; `tso` all *except* store→load (the
    store-buffer relaxation); `rvwmo` keeps only same-address pairs or a
    syntactic dependency, otherwise ordering must come from a fence.
  - **Validated against the canonical litmus tests**: SB (allowed under TSO,
    forbidden under SC, forbidden under TSO once fenced), MP and LB (forbidden
    reorderings under TSO; allowed under RVWMO without fences/deps; forbidden
    once fenced), and coherence (CoRR) via sc-per-location. `co` from `cycle`/
    `co` rank; `rf` explicit or inferred by value. Additive
    `consistency_trace.jsonl` contract (`core/op/addr/value/cycle/rf/co/deps`).
- Wired into `ava_patched.py::_run_extended_pipeline` (`_memmodel` import,
  `EXTENDED_AGENTS_AVAILABLE`, `run_from_manifest` writing
  `memory_model_report.json` when an execution trace is present).
- 12 new pytest cases in `tests/test_agents.py::TestMemoryModelVerifier`
  (SB/MP/LB across models, fences, coherence, cycle witness, normalisation,
  robustness, schema, manifest).

---

## [2.26.0] — 2026-06-30

### Added
- **Operand-value cross-coverage** (`opnd:{srcA_class}:{srcB_class}`) — the
  operand corner-case combinations plain coverage misses ("did we test `add` of
  neg+neg? sub with a zero operand? all-ones × all-ones?"). 6×6 = 36-bin finite
  universe (weight 2 → real holes).
  - `coverage_collector.py`: maintains a **golden register-file shadow** so the
    *source*-operand values of each binary arithmetic instruction can be
    recovered from the commit log (operands read **before** the write is
    applied, so `add x5,x5,x6` correctly reads the old `x5`). Register and
    immediate operands both resolved; unresolvable operands are skipped (no
    false bins). New `opnd` category in the per-category breakdown.
  - `stimulus_generator.py`: `opnd` template sets two source registers to the
    target classes then adds them — self-validating like every other template.
- The self-evolving loop now closes a **166-bin** universe (register,
  value-class, opcode×result cross, operand-pair cross, branch, privilege, and
  four coherence categories) to ~92% with generated stimulus, discounted-UCB
  preferring directed generation.
- 3 new in-repo pytest cases + standalone operand suite.

---

## [2.25.0] — 2026-06-30

### Added
- **Coherence-aware coverage/generation loop** — the multicore coherence work
  (T44) now participates in the closed self-evolving loop, so the platform can
  *drive coverage of coherence corner cases*, not just detect violations.
  - `coherence_verifier.py`: `coherence_coverage_bins()` + `coherence_universe()`
    compute functional coverage of coherence *scenarios*:
    `cohpat:{producer_consumer,migratory,read_shared,write_shared}` (sharing
    patterns, always computable from the load/store cores); and — when the trace
    carries MESI state — `cohstate:{M,E,S,I}`, `cohtrans:{I->S,I->E,I->M,S->M,
    E->M}` and `cohshare:{1,2,3plus}`. **Soundness:** transitions are restricted
    to those a core produces via its *own* op; snoop-induced downgrades
    (`M->S`, `E->S`, remote `M->I`) are deliberately excluded because they can't
    be attributed to the owning core's op trace. Universe is dynamic (state bins
    only appear when states are present, avoiding a meaningless denominator).
    The verifier report now carries a `coherence_coverage` block.
  - `coverage_collector.py`: accepts `coherence_events=` and merges coherence
    bins into the same coverage model / `coverage_summary.json`, with new
    `cohpat/cohstate/cohtrans/cohshare` categories (weights 2–3, so coherence
    scenarios are high-priority holes).
  - `stimulus_generator.py`: coherence templates emit multicore
    `coherence_events` for each coherence bin (producer-consumer, migratory,
    read/write-shared, per-state, own-op transitions, sharer counts),
    self-validating via the collector; the generated scenarios are themselves
    coherence-clean (verified). The self-evolving loop closes coherence bins
    with generated multicore stimulus (end-to-end test ≥90%).
- 6 new in-repo pytest cases (`TestCoherenceCoverage`) + 11 standalone.

---

## [2.24.0] — 2026-06-30

### Added
- **T44 — Multicore Cache-Coherence Checker** (`AGENT_H/coherence_verifier.py`).
  A distinct verification *level*: coherence bugs (missing invalidations, stale
  reads, two simultaneous writers) only manifest across cores, so a single-core
  tandem-diff can't see them. Golden checks over a multicore memory-access trace:
  - **`read_from_valid`** (HIGH) — every load's value was actually written by
    some store to that address (or the initial value); no fabricated data.
  - **`coherence_read_monotonic`** (HIGH) — **write serialization**: all writes
    to one address occur in a single total order and every core observes them in
    that order. Per core, reads-from must be non-decreasing in the global
    per-address write order; a core that sees a newer write then an older one has
    hit a stale read / lost invalidation. Catches cross-core write-order
    disagreement.
  - **`swmr`** (HIGH) — Single-Writer/Multiple-Reader invariant, checked
    structurally from per-line MESI state: a writable (M/E) line may not coexist
    with another writable or shared holder.
  - Coherence order is taken from the trace's global-visibility order (`cycle`
    stamps, else list order); `ver` fields disambiguate equal-valued writes.
    Additive trace contract (`core/op/addr/value/cycle/state/ver`), separate
    `coherence_trace.jsonl`. Metrics: cores, addresses, loads, stores, SWMR
    checks. Clean no-op on single-core / absent traces.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_coherence` import,
  `EXTENDED_AGENTS_AVAILABLE`, `run_from_manifest` writing `coherence_report.json`
  when a coherence trace is present).
- 18 new pytest cases in `tests/test_agents.py::TestCoherenceVerifier`
  (producer-consumer, fabricated value, initial-value, stale read, cross-core
  order disagreement, explicit `ver`, SWMR two-writers / writer+reader / clean
  paths, cycle reordering, single-core no-op, robustness, schema, manifest).

---

## [2.23.0] — 2026-06-30

### Added
- **Cross-coverage (opcode × result value-class)** in the coverage collector +
  stimulus generator — the most bug-productive coverage type. New
  `cross:{mnem}:{valclass}` bins over a default arithmetic instruction set
  (`add,sub,addi,and,or,xor,sll,srl,sra,slt,sltu,mul`) × the six value classes
  (72-bin finite universe → real holes, weight 2). Answers questions plain
  coverage can't: "did we test `add` producing a *negative* result?
  `sub` producing *all-ones*?".
  - `coverage_collector.py`: cross bins derived from each record's mnemonic ×
    written-register value class; `cross_instructions` overridable via the
    coverage model; new `cross` category in the per-category breakdown.
  - `stimulus_generator.py`: `cross` template emits `{mnem} …` producing a
    value of the target class — self-validating like every other template, so
    the self-evolving loop closes over cross bins too.
- 3 new pytest cases (`TestCoverageCollector::test_cross_coverage`,
  `TestStimulusGenerator::test_cross_coverage_targets`) + the loop-closure and
  planner-integration tests updated for the larger, importance-ranked hole set.

---

## [2.22.0] — 2026-06-30

### Added
- **T43 — Coverage-Directed Stimulus Generator** (`AGENT_H/stimulus_generator.py`).
  The generation half of the self-evolving loop — it converts a coverage hole /
  constraint into a concrete RISC-V instruction **seed**, closing the loop
  end-to-end (`holes → planner → constraints → generator → seeds → run →
  collector → holes`).
  - **Templates** map each bin kind to directed stimulus: `reg:x{n}`
    (`addi`), `valclass:*` (value-producing `li`), `branch:{taken,not_taken}`
    (operand-set + branch with the next-PC reflecting the direction),
    `priv:{M,S,U}`, `instr:{mnem}`; a random fallback for unknown kinds.
  - **Self-validating by construction** — every template emits the assembly
    *and* the golden commit records it should produce; `predicted_coverage()`
    runs those through the real `CoverageCollector`, so `covers_target()` proves
    a seed hits its bin. The generator checks its own work.
  - **Real self-evolving plugins** — `make_env()` returns a `generate`/`evaluate`
    pair, and **`close_coverage()`** wires the generator into
    `SelfEvolvingEngine` and drives coverage to target with *generated*
    stimulus (not a synthetic env); the bandit learns to prefer directed over
    random generation (directed-random hybrid / coverage-guided generation).
  - `generate_from_holes()` + `run_from_manifest` read the run's
    `coverage_summary.json` and write `stimulus.json` (directed seeds + a
    self-validation count) for the next round.
- Wired into `ava_patched.py::_run_extended_pipeline` after the self-evolving
  planner (`_stimgen` import, `EXTENDED_AGENTS_AVAILABLE`), so a run now emits
  directed stimulus for its own open holes.
- 14 new pytest cases in `tests/test_agents.py::TestStimulusGenerator`,
  including an **end-to-end closure test** proving generated stimulus reaches
  ≥95% coverage through the self-evolving loop and the bandit prefers directed
  generation.

---

## [2.21.0] — 2026-06-30

### Added
- **T42 — Functional Coverage Collector** (`AGENT_H/coverage_collector.py`).
  Computes functional coverage from the commit log and, crucially, **closes the
  self-evolving loop**: it emits the exact `coverage_summary.json` that
  `AGENT_H.self_evolving_engine` consumes, so the RL closure-planner now runs on
  real coverage instead of a hypothetical snapshot.
  - **Bins** as `category:key` labels (the shape `constraint_for` already
    understands): `reg:x{1..31}` (register writes), `valclass:{zero,one,neg,
    pos_small,pos_large,all_ones}` (value classes, `classify_value`),
    `branch:{taken,not_taken}` (direction, from the next PC), `priv:{M,S,U}`,
    and `instr:{mnem}` when a model lists an expected instruction set.
  - **Finite-universe categories produce real holes**; CSR / trap / vtype are
    reported as observed-only telemetry.
  - **Importance weights** per bin (priv=3, branch=2, others=1) — higher-weight
    holes are the ones the self-evolving scheduler chases first.
  - `collect()` returns a schema-v2.1.0 report with an embedded
    `coverage_summary`; `run_from_manifest` writes both `coverage_report.json`
    and the machine `coverage_summary.json`; RV32/RV64 auto-detected.
- Wired into `ava_patched.py::_run_extended_pipeline` **before** the
  self-evolving planner (`_covcoll` import, `EXTENDED_AGENTS_AVAILABLE`), so the
  planner picks up live coverage in the same run.
- 13 new pytest cases in `tests/test_agents.py::TestCoverageCollector`,
  including an **integration test** proving the collector's holes/weights drive
  the self-evolving planner (high-weight `priv` holes ranked ahead of register
  holes; hole labels round-trip into constraints).

---

## [2.20.0] — 2026-06-30

### Added
- **T41 — RISC-V Vector (RVV) Verifier** (`AGENT_H/vector_verifier.py`). Golden
  checker for the Vector extension — the widest ISA gap, because RVV correctness
  hinges on dynamic `vtype`/`vl` state a scalar tandem-diff never inspects:
  - **`vset_vl`** (HIGH) — spec-accurate application-vector-length rules for the
    configured SEW/LMUL/VLEN (incl. **fractional LMUL** 1/8…1/2):
    `AVL ≤ VLMAX → vl==AVL`; `AVL ≥ 2·VLMAX → vl==VLMAX`; in the impl-defined
    band `VLMAX<AVL<2·VLMAX` only the spec-guaranteed bounds
    `ceil(AVL/2) ≤ vl ≤ VLMAX` are asserted (a compliant design is never
    falsely flagged); always `vl ≤ VLMAX`.
  - **`vtype_vill`** (HIGH) — an unsupported `vtype` (reserved LMUL, SEW > ELEN,
    VLMAX < 1) must set `vill` and force `vl = 0`.
  - **`velem`** (HIGH) — element-wise golden SEW-width recompute for the vector
    ALU (`vadd/vsub/vrsub`, `vand/vor/vxor`, `vsll/vsrl/vsra`,
    `vmul/vmulh/vmulhu`, `vmin/vmax/vminu/vmaxu`, `vmerge`, `vmv`) across
    **active, unmasked** elements only — masked/tail elements are skipped
    (agnostic policy is legal), so only architecturally-pinned elements are
    checked. Handles `.vv` / `.vx` / `.vi` forms.
  - **`vtail`** (MEDIUM) — under `vta=0` the destination tail `[vl, VLMAX)` must
    stay undisturbed (when the pre-state is exposed).
  - **Vector load/store** (`vle/vse`, `vlse/vsse`, `vlxei/vsxei`) — golden
    per-element **address generation** for unit-stride / strided / indexed
    modes, checking: `vmem_addr` (address set correctness), `vmem_count`
    (exactly one access per active, unmasked element — catches spurious or
    missing accesses, incl. accesses to masked-off/tail elements), `vmem_eew`
    (access size == encoded EEW), and `vmem_value` (loaded/stored element vs.
    memory value at that address). `decode_vmem` mnemonic decode; mem metrics.
  - `decode_vtype` (dict or encoded int), `vlmax`, `velem_compute`,
    `decode_vector_alu`; RVV metrics (vector-instr / vset counts, mean `vl`,
    SEW & LMUL histograms, masked-op & active-element counts). Additive trace
    contract (`vtype`, `vl`, `avl`, `vlen`, `vregs`, `vmask`, `vstate_prev`) —
    clean no-op on non-vector traces.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vector` import,
  `EXTENDED_AGENTS_AVAILABLE`, writes `vector_report.json` when vector activity
  is present).
- 24 new pytest cases in `tests/test_agents.py::TestVectorVerifier` +
  `TestVectorMemory` (vtype decode, vlmax, element golden, vset
  clean/exceed/ambiguous-band, vill, velem clean/bug/vx/vi, tail+mask skipping,
  vtail, no-op, robustness, schema, manifest; plus vmem decode, unit/strided/
  indexed addressing, spurious-access count, mask-suppressed accesses, EEW,
  load/store value, metrics/gating).

---

## [2.19.0] — 2026-06-30

### Added
- **T40 — Self-Evolving Verification Engine** (`AGENT_H/self_evolving_engine.py`).
  A reinforcement-learning coverage-closure loop — the AI "self-evolving test"
  research track. Instead of blindly generating more constrained-random tests
  as coverage plateaus, it treats closure as a **multi-armed bandit** problem:
  - **Non-stationary bandit policies** (pluggable) — coverage closure is a
    *non-stationary* problem (a strategy decays once it has covered the holes it
    is good at), so vanilla UCB1 is theoretically wrong for it. The engine ships
    four provably-grounded policies behind one interface:
    `UCB1` (stationary baseline, Auer 2002), **`DiscountedUCB1`** (γ-discounted
    counts — "forgetting", Garivier & Moulines 2011, **the default**),
    **`SlidingWindowUCB`** (window re-estimation), and **`ThompsonSampling`**
    (Bayesian Beta posterior with native uncertainty). `make_policy()` factory.
  - **Difficulty-aware + importance-ranked hole scheduler** — targets
    least-attempted, highest-weight holes first; tracks per-hole attempts and
    flags **suspected-unreachable** holes (candidate coverage waivers).
  - **`constraint_for(hole, level)` escalation ladder** — baseline → widen
    ranges → edge values → repair → adversarial, auto-climbed as a hole resists
    (constraint auto-tuning / mutation / repair / adversarial).
  - **Importance-weighted, novelty-boosted reward** = weighted coverage-closure
    + curiosity (rarely-hit regions) + bugs − runtime cost, bounded to [0,1].
  - **Intelligence metrics**: cumulative **regret** (learning-stability
    diagnostic), coverage **velocity**, coverage-**per-cost**, **closure
    prediction** (est. rounds-to-target + confidence), per-arm **uncertainty**,
    weighted coverage.
  - **`run_campaign()`** — multi-seed reproducibility runner reporting
    **mean ± 95% CI** over final coverage / rounds / regret, plus a modal
    recommended strategy (results with error bars, not one lucky run).
  - **`CoverageState`** (importance weights + region-novelty tracking),
    `evolve(generate, evaluate)` with plateau/target/exhausted stops and
    bad-plugin containment, schema-v2.1.0 report.
  - **`plan_from_coverage` / `run_from_manifest`** — offline advisory mode: no
    simulator; reads `coverage_summary.json`, ranks holes by importance ×
    difficulty, attaches an escalated constraint to each, recommends a strategy.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_selfevolve` import,
  `EXTENDED_AGENTS_AVAILABLE`, writes `self_evolving_report.json` when a
  coverage snapshot is present).
- 34 new pytest cases across
  `tests/test_agents.py::TestSelfEvolvingEngine` +
  `TestSelfEvolvingResearchGrade` (policy variants, non-stationarity vs.
  stationarity, sliding-window forgetting, Thompson posterior, constraint
  escalation, importance scheduling, novelty, suspected-unreachable, regret /
  efficiency / closure-prediction, multi-seed CI + determinism, per-policy
  plumbing, offline planning, robustness).

---

## [2.18.0] — 2026-06-30

### Added
- **T39 — Branch Predictor Verifier** (`AGENT_H/branch_predictor_verifier.py`).
  Level-7 branch-prediction verification from the commit log:
  - `bp_recovery` — after a conditional branch or direct jump, the committed
    next-PC must equal the architecturally-correct outcome (taken → target,
    not-taken → fall-through). The outcome is recomputed **independently** from
    the register operands, so a predictor that mis-speculates and fails to
    recover (commits a wrong-path instruction) is caught. Sound — no assumption
    about which predictor the DUT uses.
  - `bp_hit_flag` — if the DUT reports its own prediction (`predict.taken` /
    `predict.correct`), that hit/miss flag must agree with the actual outcome.
  - **Metrics** (analytics, never fail the run): branches, taken-rate,
    prediction accuracy, mispredicts, MPKI, and **RAS return-prediction
    accuracy** from a golden return-address stack (call/return hint model).
  - Conservatively gated: checks run only when operands / target / next-PC (and,
    for the flag check, the DUT's prediction) are available; a clean no-op on
    traces without branch information.
  - `BranchPredictorVerifier.run()` (schema v2.1.0 report with band),
    `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_branchp` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `branch_predictor_report.json` when
  branches are present).
- 12 new pytest cases in `tests/test_agents.py::TestBranchPredictorVerifier`.

---

## [2.17.0] — 2026-06-30

### Added — RV64 widening (phase 4)
- **RV64 M-extension ops** in `AGENT_H/rv64_verifier.py`:
  - 64-bit `alu64`: `mul`, `mulh`, `mulhsu`, `mulhu`, `div`, `divu`, `rem`,
    `remu` — with the RISC-V division semantics (truncate toward zero,
    divide-by-zero → −1 / all-ones, signed-overflow → dividend / 0).
  - W-suffix `aluw`: `mulw`, `divw`, `divuw`, `remw`, `remuw` — 32-bit
    operation with the same div/rem rules, result sign-extended to 64 bits.
  - `decode` recognises all the new mnemonics; the W forms are treated as word
    ops (so the `rv64_word_sext` diagnosis applies to them too).
- 5 new pytest cases in `tests/test_agents.py::TestRV64MExtension`
  (64-bit + W-op golden vectors incl. truncate-toward-zero, div-by-zero and
  overflow; `mulw`/`divw` integration pass; `mulw` bug caught).

### Verified
- Suite: **337 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes.

---

## [2.16.0] — 2026-06-30

### Added — RV64 widening (phase 3)
- **T38 — RV64 Atomics Verifier** (`AGENT_H/rv64_atomics_verifier.py`).
  Verifies the 64-bit "A" extension — `LR.D`/`SC.D` and the nine `AMO*.D`
  operations — against a golden 64-bit reference model (`amo_compute64`, with
  correct signed/unsigned 64-bit min/max and wrap). Checks AMO destination =
  old memory value, AMO write-back = `f(old, rs2)`, SC.D success/fail vs a live
  reservation, and 8-byte alignment. Reuses the shared `decode_atomic` decoder
  and acts only on `.D` atomics (clean no-op on RV32 / non-atomic traces).
- `atomics_verifier` (RV32) now **detects RV64** (a >32-bit register value) and
  no longer flags legal `.D` atomics as `rv32_illegal_d` on RV64 traces —
  leaving them to the RV64 module. RV32 behaviour is unchanged.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_rv64atom` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `rv64_atomics_report.json` when `.D`
  atomics are present).
- 13 new pytest cases in `tests/test_agents.py::TestRV64AtomicsVerifier`
  (64-bit golden vectors, clean AMO.D, signed min.D, write-back bug, LR/SC.D,
  spurious SC.D, misalignment, the RV32-guard both ways, robustness, schema,
  manifest).

### Verified
- Suite: **332 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all sixteen new agents wired.

---

## [2.15.0] — 2026-06-30

### Added — RV64 widening (phase 2)
- **T37 — Sv39 / Sv48 Virtual-Memory Verifier** (`AGENT_H/sv_mmu_verifier.py`).
  The marquee Linux-class unlock: generalises the golden page-table walker to
  the RV64 paging modes.
  - `SvMMU` — one mode-parameterised walker for **Sv39** (3-level, 39-bit VA)
    and **Sv48** (4-level, 48-bit VA): 8-byte PTEs, 64-bit satp/VA/PA, 4 KB /
    2 MB / 1 GB (and 512 GB) superpages with alignment checking, the
    non-canonical-address rule (VA high bits must sign-extend the top VA bit),
    and the R/W/X + U + SUM + MXR permission model.
  - `SvMMUVerifier` checks the DUT-served translation: `sv_translation`,
    `sv_missing_fault`, `sv_spurious_fault`.
  - Gated on **Sv39/Sv48** only, so it never double-covers the Sv32
    `vm_verifier`; conservative gating otherwise (page-table image + S/U
    privilege + virtual-address access). Clean no-op on bare-metal / Sv32 / M.
  - `satp_mode()`, `SvMMU.translate()`, `SvMMUVerifier.run()` (schema v2.1.0),
    `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_svmmu` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `sv_mmu_report.json` when Sv39/Sv48 is
  detected).
- 14 new pytest cases in `tests/test_agents.py::TestSvMMUVerifier`
  (mode detection; Sv39 4 KB / 2 MB / 1 GB walks; misaligned superpage; invalid
  PTE; non-canonical VA; checker bugs; gating; robustness; manifest).

### Verified
- Suite: **319 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all fifteen new agents wired.

---

## [2.14.0] — 2026-06-30

### Added — RV64 widening (phase 1)
- **T36 — RV64 Datapath Verifier** (`AGENT_H/rv64_verifier.py`). The first agent
  of the XLEN-64 widening. Verifies the defining RV64 semantics:
  - 64-bit `alu64()` golden ALU (full-width add/sub/logic/shift/compare,
    6-bit shift amounts).
  - W-suffix word ops `aluw()` (`addw/subw/sllw/srlw/sraw` + immediate forms):
    32-bit operation with mandatory **sign-extension to 64 bits**.
  - `rv64_word_sext` — explainable diagnosis of the classic "forgot to
    sign-extend" bug (low 32 bits correct, upper 32 not the sign-extension of
    bit 31); `rv64_word_op`, `rv64_result`, `rv64_shamt` (reserved W-shift
    shamt > 31).
  - **Auto-detects RV64** (a W-op or a >32-bit register value); a clean no-op on
    RV32 traces, so the existing suite is unaffected and no schema change is
    needed. `force=True` overrides detection.
  - `RV64Verifier.run()` (schema v2.1.0 report with band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_rv64` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `rv64_report.json` when RV64 is detected).
- 10 new pytest cases in `tests/test_agents.py::TestRV64Verifier`
  (64-bit + W-op golden vectors, sign-extension bug, 64-bit-result bug, RV32
  no-op, reserved shamt, robustness, schema, manifest).

### Verified
- Suite: **305 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all fourteen new agents wired.

---

## [2.13.0] — 2026-06-30

### Added
- **T35 — Fault-Injection Campaign Engine** (`AGENT_H/fault_injector.py`).
  A meta-verification agent: it verifies the **verification suite itself** by
  injecting hardware fault models into a known-good commit log and measuring how
  many the AVA detector panel catches (mutation testing of the environment).
  - Fault models: `bit_flip`, `stuck_at_0`, `stuck_at_1`, `register_corruption`,
    `memory_corruption`, `pc_corruption`.
  - `inject_fault()` applies a fault to a deep copy (original untouched);
    `FaultCampaign` runs a reproducible (seeded) campaign and reports
    **detection_rate / fault_coverage**, a **per-model** breakdown, and the list
    of **undetected** faults — each a concrete verification blind spot.
  - Default detector panel = golden-ALU `PipelineVerifier` + `CSRVerifier` +
    `AtomicsVerifier`; custom detector callables supported.
  - `band` reflects coverage (VERIFIED ≥0.9 … CRITICAL <0.3); the agent is a
    *measurement*, so it never fails the DUT.
  - `FaultCampaign.run()` (schema v2.1.0 report), `run_from_manifest()` runs a
    small per-run campaign measuring the panel's coverage on the run's own log.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_faultinj` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `fault_report.json`).
- 10 new pytest cases in `tests/test_agents.py::TestFaultInjector`
  (injection, bit-flip math, detection, 100% register-fault coverage, blind-spot
  reporting, determinism, robustness, schema, manifest).

### Verified
- Suite: **295 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all thirteen new agents wired.

---

## [2.12.0] — 2026-06-30

### Added
- **T34 — Bus Protocol Verifier** (`AGENT_H/bus_verifier.py`).
  Verifies on-chip bus transactions (AXI4 / AXI4-Lite / AHB / APB) against a
  golden transaction-level protocol model:
  - `axi_expected_beats()` generates the exact mandated beat-address sequence
    for FIXED / INCR / WRAP bursts (with correct WRAP wrap-around).
  - `bus_burst_length` (beats ≠ AxLEN+1), `bus_wlast` (LAST not on the final
    beat), `bus_beat_addr` (beat address ≠ mandated), `bus_4kb_boundary`
    (burst crosses a 4 KB page), `bus_wrap_invalid` (WRAP length ∉ {2,4,8,16}
    or unaligned start), `bus_resp` (invalid response code per protocol).
  - Metrics: transactions, reads, writes, beats, error responses.
  - Conservatively gated: each check fires only for the descriptor fields a
    transaction provides; unknown-protocol/partial transactions are
    metrics-only. Transactions are read from a `bus_trace` file or from a
    record's additive `bus` field.
  - `BusVerifier.run()` (schema v2.1.0 report with band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_bus` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `bus_report.json`).
- 15 new pytest cases in `tests/test_agents.py::TestBusVerifier`
  (golden FIXED/INCR/WRAP beat vectors + protocol-rule bugs + gating + metrics).

### Verified
- Suite: **285 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all twelve new agents wired.

---

## [2.11.0] — 2026-06-29

### Added
- **T33 — Cache Subsystem Verifier** (`AGENT_H/cache_verifier.py`).
  Verifies cache behaviour against a **golden set-associative cache model**
  (`CacheModel`): configurable sets/ways/line-size, LRU or FIFO replacement,
  write-back or write-through. Replays the access stream and checks the DUT's
  reported cache events:
  - `cache_hitmiss` — reported hit/miss ≠ golden model.
  - `cache_eviction` — wrong replacement victim (policy violation).
  - `cache_writeback` — dirty eviction without a write-back (or spurious one).
  - `cache_data` — a hit returned data inconsistent with the last write
    (line corruption / stale data).
  - Metrics: accesses, hits, misses, hit-rate, evictions, write-backs.
  - Conservatively gated: runs only with a known cache config and a
    **deterministic** policy (LRU/FIFO); each check fires only for the fields
    the DUT actually reports. A clean no-op otherwise.
  - `CacheModel.access()`, `CacheVerifier.run()` (schema v2.1.0 report with
    band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_cache` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `cache_report.json`).
- 14 new pytest cases in `tests/test_agents.py::TestCacheVerifier`
  (golden model hit/miss/LRU/dirty-eviction + checker bugs + gating + metrics).

### Verified
- Suite: **270 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all eleven new agents wired.

---

## [2.10.0] — 2026-06-29

### Added
- **T32 — Pipeline & Hazard Verifier** (`AGENT_H/pipeline_verifier.py`).
  Verifies pipeline hazard handling from the commit log and produces the
  Level-2 pipeline metrics:
  - **Golden in-order ALU** recomputes every RV32I ALU result from the
    architectural register file. On a mismatch it re-derives the result with the
    **un-forwarded stale** operand; if that reproduces the committed value the
    bug is diagnosed precisely as `hazard_forwarding` (forwarding/stall failure,
    naming the stale source and producer distance) — otherwise `alu_result`.
  - `control_hazard` — `jalr`/`ret`/`jr` that did not redirect to its computed
    target (flush / branch-recovery failure).
  - **Metrics** (analytics, never fail the run): RAW/WAR/WAW + control hazard
    inventory; IPC, CPI, stall cycles, utilization from `perf_counters`.
  - Shadow register file is updated from the *committed* value after each
    instruction, so a single bug is flagged exactly once — no error cascade, no
    false positive on a correct trace. Hard checks fire only when fully
    evaluable; ABI and `xN` register names both supported.
  - `alu_eval()`, `PipelineVerifier.run()` (schema v2.1.0 report with band),
    `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_pipeline` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `pipeline_report.json`).
- 12 new pytest cases in `tests/test_agents.py::TestPipelineVerifier`
  (golden ALU table, clean pass, forwarding-hazard diagnosis, generic mismatch,
  control hazard ±, hazard inventory, perf metrics, robustness, manifest).

### Verified
- Suite: **256 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all ten new agents wired.

---

## [2.9.0] — 2026-06-29

### Added
- **T31 — TLB Coherence & sfence.vma Verifier** (`AGENT_H/tlb_verifier.py`).
  Builds on the golden Sv32 MMU to verify Translation-Lookaside-Buffer
  behaviour:
  - `tlb_stale_after_sfence` — a translation served from a TLB entry that a
    covering `sfence.vma` should have invalidated (the classic "forgot to flush
    the TLB" bug).
  - `tlb_incoherent` — a served translation that is neither the current
    page-table walk nor a legitimately-cached, non-invalidated entry (covers
    fabricated translations and ASID leakage).
  - Models a golden TLB keyed by (ASID, VPN) with global-page handling and
    **scoped `sfence.vma` invalidation** (full-flush handled precisely;
    operand-scoped flush applied when the register values are recoverable, else
    conservatively skipped). Staleness *before* a covering `sfence.vma` is
    correctly treated as architecturally permitted — no false positives.
  - Same conservative gating as the VM verifier (Sv32 + page-table image + S/U
    privilege + virtual-address-carrying access); a clean no-op otherwise.
  - `TLBVerifier.run()` (schema v2.1.0 report with band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_tlb` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `tlb_report.json`).
- 8 new pytest cases in `tests/test_agents.py::TestTLBVerifier`
  (fill → permitted stale → stale-after-sfence → correct refill → incoherent
  → gating → robustness → manifest).

### Verified
- Suite: **244 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all nine new agents wired.

---

## [2.8.0] — 2026-06-28

### Added
- **T30 — Sv32 Virtual-Memory Verifier** (`AGENT_H/vm_verifier.py`).
  The layer above privilege/PMP and the gate for Linux-class cores. Its core is
  a spec-faithful **golden Sv32 MMU** (`Sv32MMU`) — a two-level page-table
  walker that, given a physical page-table image and `satp`, translates a
  virtual address for a given access type and privilege and returns either a
  physical address or the exact page-fault cause. Handles 4 KB pages and 4 MB
  superpages, the reserved `W=1,R=0` encoding, invalid PTEs, R/W/X + U + SUM +
  MXR permission rules, and misaligned superpages.
  - `VMVerifier` runs the golden MMU against the trace: `vm_translation`
    (committed PA ≠ golden), `vm_missing_fault` (should page-fault but didn't),
    `vm_spurious_fault` (valid translation that faulted).
  - **Conservatively gated** — checks run only when `satp` selects Sv32, a
    physical page-table image is available, the access carries a virtual
    address, and privilege is S/U (M-mode skipped). A clean no-op on
    bare-metal / no-MMU traces, with no schema-breaking changes (all trace
    fields are additive/optional).
  - `Sv32MMU`, `VMVerifier.run()` (schema v2.1.0 report with band),
    `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_vm` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `vm_report.json`).
- 18 new pytest cases in `tests/test_agents.py::TestVMVerifier` (golden MMU
  validated against hand-built page tables + checker + gating + robustness).

### Verified
- Suite: **236 passed, 1 skipped**; `compileall` clean; orchestrator self-test
  passes with all eight new agents wired.

---

## [2.7.1] — 2026-06-28

### Hardening
- All seven new commit-log verifiers (atomics, CSR, RVC, FP, bit-manip,
  privilege, peripheral) now guard against malformed log records: a non-dict
  record is skipped rather than crashing the run. The FP verifier additionally
  guards its constructor-time FLEN auto-detection and FP-register collection.
- Added a cross-agent **robustness battery** (`TestRobustness`): every new agent
  is exercised against empty logs, non-dict records, empty/`None`-field records,
  and a 300-record bulk log — 42 cases asserting no crash and a well-formed
  report.
- Added **report-schema consistency** tests (`TestReportSchemaConsistency`):
  every agent report carries the common keys, `schema_version == "2.1.0"`, a
  valid band, and correctly-typed fields.
- Added a **cross-agent clean-log** test (`TestCrossAgentCleanLog`): one mixed
  realistic commit log must pass every commit-log verifier simultaneously.
- Verified the full pipeline end-to-end: `python ava_patched.py` self-test
  passes with all seven agents wired into `_run_extended_pipeline`.
- Suite: **218 passed, 1 skipped**; `compileall` clean across all AGENT_* dirs.

---

## [2.7.0] — 2026-06-26

### Added
- **T29 — Privilege & PMP Verifier** (`AGENT_H/privilege_verifier.py`).
  Verifies the RISC-V privileged architecture and Physical Memory Protection —
  the gating capabilities for secure and Linux-class cores:
  - `priv_xret_illegal` — MRET/SRET from too low a privilege without an
    illegal-instruction trap.
  - `priv_csr_access` — accessing a CSR above the current privilege without a
    trap (reuses the `csr_verifier` address table).
  - `priv_ecall_cause` — ECALL trap cause must be 8/9/11 for U/S/M.
  - `priv_mret_target` — privilege after MRET/SRET must equal mstatus.MPP /
    sstatus.SPP.
  - `pmp_missing_fault` / `pmp_spurious_fault` — full PMP region model
    (OFF/TOR/NA4/NAPOT decode, R/W/X + lock bit, M-mode bypass) enforcing
    access-fault correctness.
  - All checks gated on available trace fields (privilege field, configured PMP)
    so the agent degrades to a no-op rather than producing false positives.
  - `parse_priv()`, `PMPModel`, `PrivilegeVerifier.run()` (schema v2.1.0 report
    with band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_privilege` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `privilege_report.json`).
- 12 new pytest cases in `tests/test_agents.py::TestPrivilegeVerifier`.

---

## [2.6.0] — 2026-06-26

### Added
- **T28 — RV32B Bit-Manipulation Verifier** (`AGENT_H/bitmanip_verifier.py`).
  Golden checker for the scalar bit-manipulation extensions:
  - **Zba**: sh1add, sh2add, sh3add
  - **Zbb**: andn, orn, xnor, clz, ctz, cpop, min, max, minu, maxu, sext.b,
    sext.h, zext.h, rol, ror, rori, orc.b, rev8
  - **Zbc**: clmul, clmulh, clmulr (carry-less multiply)
  - **Zbs**: bclr, bclri, bext, bexti, binv, binvi, bset, bseti
  Each instruction is recomputed exactly from a shadow register file and
  compared bit-for-bit against the committed `rd` (`bitmanip_result`). Writes
  to `x0` are ignored; checks are skipped (not failed) when an operand is
  unavailable.
  - `decode_bitmanip()`, `BitmanipVerifier.run()` (schema v2.1.0 report with
    band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_bitmanip` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `bitmanip_report.json`).
- 34 new pytest cases in `tests/test_agents.py::TestBitmanipVerifier`
  (28 golden vectors + decode/bug/schema/manifest).

---

## [2.5.0] — 2026-06-26

### Added
- **T27 — RV32F / RV32D Floating-Point Verifier** (`AGENT_H/fp_verifier.py`).
  Golden IEEE-754 checker for the single- and double-precision FP extensions:
  - `fp_nan_boxing` — single results in a 64-bit register must be NaN-boxed.
  - `fp_result` — `fadd/fsub/fmul/fdiv/fsqrt` (`.s`/`.d`) recomputed with a
    correctly-rounded golden model (round-to-nearest-even); directed-rounding
    mismatches are reported at MEDIUM, never HIGH.
  - `fp_sgnj` (sign-injection), `fp_minmax` (incl. NaN/±0 rules),
    `fp_compare` (feq/flt/fle incl. NaN), `fp_class` (fclass mask),
    `fp_move` (fmv bit copies).
  - `fp_flag_missing` — mandatory fflags exceptions (NV invalid, DZ
    divide-by-zero) that were not raised.
  - Auto-detects FLEN (32/64); conservative — skips a check when an operand is
    unavailable; compares generated NaNs against the canonical NaN.
  - `decode_fp()`, `fclass_mask()`, `FPVerifier.run()` (schema v2.1.0 report
    with band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_fp` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `fp_report.json`).
- 14 new pytest cases in `tests/test_agents.py::TestFPVerifier`.

---

## [2.4.0] — 2026-06-26

### Added
- **T26 — RV32C Compressed Instruction Verifier** (`AGENT_H/rvc_verifier.py`).
  Verifies the compressed extension from the commit log:
  - `rvc_pc_stride` — a compressed instruction must advance the PC by 2; a
    +4 stride means a 16-bit instruction was mis-sized and an instruction was
    skipped (control-transfer forms are excluded).
  - `rvc_reserved` — reserved/illegal encodings (all-zero halfword,
    `c.addi4spn`/`c.lui`/`c.addi16sp` with zero immediate, `c.lwsp`/`c.jr` with
    `x0`) must raise an illegal-instruction trap.
  - `rvc_reg_constraint` — "prime" forms (`c.lw`, `c.sw`, `c.and`, …) may only
    name `x8`–`x15`.
  - `is_compressed()` heuristic (insn_len / compressed flag / encoding width /
    `c.` prefix), `RVCVerifier.run()` (schema v2.1.0 report with band),
    `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_rvc` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `rvc_report.json`).
- 11 new pytest cases in `tests/test_agents.py::TestRVCVerifier`.

---

## [2.3.0] — 2026-06-26

### Added
- **T25 — Zicsr / Zifencei Semantics Verifier** (`AGENT_H/csr_verifier.py`).
  Golden checker for control & status register access and the instruction-fetch
  fence:
  - Decodes CSRRW/RS/RC, the immediate variants, and common pseudos
    (`csrr`, `csrw`, `csrs`, `csrc`, `csrwi/si/ci`).
  - Recovers the *old* CSR value from the destination write-back and verifies
    the read-modify-write: `csr_rd_value`, `csr_writeback`,
    `csr_spurious_write` (set/clear with x0 source), and `csr_read_value`.
  - Enforces read-only CSRs (table + read-only-by-encoding) via
    `csr_readonly_write` (expects an illegal-instruction trap, cause 2).
  - Zifencei: `fencei_missing` flags execution of just-modified code without an
    intervening `FENCE.I`.
  - `decode_csr()`, `csr_is_readonly()`, `CSRVerifier.run()` (schema v2.1.0
    report with severity band), `run_from_manifest()`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_csr` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `csr_report.json`).
- 12 new pytest cases in `tests/test_agents.py::TestCSRVerifier`.

---

## [2.2.0] — 2026-06-26

### Added
- **T24 — SoC Peripheral Protocol Verifier** (`AGENT_H/peripheral_verifier.py`).
  Promotes the `cross_domain.py` DMA/UART/CRYPTO *adapters* from format shims
  into real **protocol checkers** with reference models + scoreboards:
  - **DMA** — per-channel FSM + byte-conservation scoreboard; null-pointer,
    non-positive length, write-underflow, src/dst overlap, use-after-error,
    spurious/dangling-channel checks.
  - **UART** — configure-before-use FSM, 8-bit data-integrity, baud/parity
    sanity, and parity-error-without-parity consistency.
  - **CRYPTO** — key-before-op, status/output consistency (no result on ERROR
    = leak detection), determinism scoreboard, AES encrypt→decrypt round-trip
    scoreboard, and a real **SHA-256 known-answer test** (golden via `hashlib`).
  - `get_checker()` / `register_checker()` factory; `PeripheralVerifier.run()`
    returns the standard schema v2.1.0 report with severity band;
    `run_from_manifest()` self-gates on `agent_config.dut_class`.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_peripheral` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `peripheral_report.json`).
- 15 new pytest cases in `tests/test_agents.py::TestPeripheralVerifier`.

---

## [2.1.0] — 2026-06-26

### Added
- **T23 — RV32A Atomics Verification Agent** (`AGENT_H/atomics_verifier.py`).
  Golden-reference checker for the RISC-V "A" extension: `LR.W`/`SC.W`
  reservation semantics and all nine `AMO*.W` operations. Replays the commit
  log against an in-process golden model (shadow register file + shadow memory
  + reservation set) and flags any record whose destination value, memory
  write-back, store-conditional success/fail outcome, alignment trap, or
  reservation handling disagrees with the specification. Pure-Python, no EDA
  tools required.
  - `amo_compute()` — golden AMO arithmetic (signed/unsigned min/max, 32-bit
    wrap, swap/add/and/or/xor).
  - `decode_atomic()` — disassembly parser incl. `.aq`/`.rl` ordering bits.
  - `AtomicsVerifier.run()` — schema v2.1.0 report with severity band.
  - `run_from_manifest()` — Phase 6 pipeline integration.
- Wired into `ava_patched.py::_run_extended_pipeline` (`_atomics` import,
  `EXTENDED_AGENTS_AVAILABLE`, per-run `atomics_report.json`).
- 11 new pytest cases in `tests/test_agents.py::TestAtomicsVerifier`.

### Fixed
- Completed the previously truncated `test_ava_generate_suite_smoke` smoke test.

---

## [2.0.0] — 2026-06-25

### Overview
Major release — AVA v2.0 introduces a full **Phase 6 Extended Verification Pipeline** with 14 specialised research-tier agents, a complete pytest test suite, GitHub Actions CI, multi-format report generation, and a formal Python package structure.

### New Agents

| Agent | Module | Capability |
|---|---|---|
| T9  | `AGENT_G/causal_engine.py` | Causal AI-guided test generation (mismatch-class bias, 5× improvement) |
| T10 | `AGENT_H/minimizer.py` | Delta-debug counterexample minimizer |
| T11 | `AGENT_H/agent_h_intent.py` | Architectural intent verification (7 built-in specs) |
| T12 | `AGENT_H/confidence_scorer.py` | Weighted verification confidence score [0,1] |
| T13 | `AGENT_H/formal_fuzzer.py` | SymbiYosys witness → assembly seed converter |
| T14 | `AGENT_H/digital_twin.py` | Python micro-ISS for fast test pre-screening |
| T15 | `AGENT_H/explainer.py` | Human-readable bug explanations |
| T16 | `AGENT_H/contract_dsl.py` | Design contract DSL (`@contract`, `@for_instruction`) |
| T17 | `AGENT_H/temporal_checker.py` | LTL-style temporal property monitors |
| T19 | `AGENT_H/security_intel.py` | Spectre/privilege/cache covert-channel detection |
| T21 | `AGENT_H/economics_engine.py` | Bugs/hour, ROI score, persistent ledger |
| T22 | `AGENT_H/cross_domain.py` | CRYPTO / DMA / UART DUT adapters |
| —   | `AGENT_H/knowledge_graph.py` | Cross-campaign bug knowledge graph (SQLite) |
| —   | `AGENT_H/root_cause_localizer.py` | RTL file-level root-cause localisation |

### Orchestrator (`ava_patched.py`)

- **Phase 6 Extended Verification** — `_run_extended_pipeline()` wires all 14 agents in order with graceful `try/except` degradation per agent
- **`_try_import()` pattern** — lazy optional imports; missing modules never crash the base pipeline
- **`VerificationReportWriter`** — new class handling JSON, CSV, and HTML output formats
- **`--no-extended` CLI flag** — skip Phase 6 for fast iteration
- **`--rtl-sources` CLI flag** — pass RTL files to Agent J/L and root-cause localiser
- **Confidence score in summary** — final `_print_summary()` shows score, band, security, ROI

### Report Formats

- **JSON** — full results dict (was already working)
- **CSV** *(new)* — one row per bug with severity, PC, disasm, confidence, security band, ROI
- **HTML** *(new)* — single-page report with coverage progress bars, colour-coded bug table, extended verification panel

### Testing & CI

- **`tests/test_agents.py`** — 46 pure-Python pytest tests covering all new modules; runs in ~0.5s with no EDA tools
- **`.github/workflows/ci.yml`** — GitHub Actions matrix on Python 3.10/3.11/3.12: syntax check, pytest, schema validation, import check, orchestrator smoke test
- **`Makefile`** — `make test`, `make lint`, `make smoke`, `make clean`

### Package Structure

- `__init__.py` added to all agent packages (AGENT_A through AGENT_L)
- `AGENT_H/__init__.py` exports all 14 classes at the package level
- `conftest.py` simplified — only project root needs to be on `sys.path`

### Documentation

- **`README.md`** — complete rewrite with 6-phase pipeline diagram, full agent table, capabilities matrix, quick-start examples
- **`CONTEXT.md`** — project context file with schema, architecture rules, key files, common task recipes

### Confidence Score Bands

| Band | Score | Meaning |
|---|---|---|
| VERIFIED | ≥ 0.90 | Ready for sign-off |
| HIGH | ≥ 0.70 | Strong evidence, minor gaps |
| MEDIUM | ≥ 0.50 | Partial coverage |
| LOW | ≥ 0.30 | Significant gaps |
| CRITICAL | < 0.30 | Do not tape out |

---

## [1.1.0] — 2026-06 (prior)

- Agents A–G: semantic analysis, testbench generation, Spike ISS tandem simulation, compliance runner, coverage adaptation, genetic test generation
- Core commit-log schema v2.1.0
- Agents I, J, K, L: RVWMO validator, CDC checker, performance collector, equivalence checker

---

## [1.0.0] — Initial release

- Proof-of-concept multi-agent RISC-V verification pipeline
- Basic RTL execution, ISS comparison, commitlog analysis
