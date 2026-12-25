<div align="center">

<img src="assets/AI_CHIP_SYMBOL.png" alt="AVA" width="180"/>

# AVA — Autonomic Verification Agent

**A multi-agent RISC-V RTL verification platform, and a research track studying whether verification agents can be trusted.**

[![CI](https://github.com/HUNT-001/ai-chip-design-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/HUNT-001/ai-chip-design-platform/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20|%203.11%20|%203.12-blue)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/tests-2237%20passing-brightgreen)](#testing)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![Verilator](https://img.shields.io/badge/verilator-5.x-orange)](https://verilator.org)
[![SymbiYosys](https://img.shields.io/badge/formal-SymbiYosys%20%2B%20z3-purple)](https://symbiyosys.readthedocs.io)

[Quick Start](#quick-start) · [Architecture](#part-i--ava-the-verification-pipeline) · [VOE Research](#part-ii--voe-the-verification-operating-environment) · [Reproducing Results](#reproducibility) · [Contributing](#contributing)

</div>

---

## The verdict

- `completed` / exit 0: verified.
- `failed` / exit 1: a violation was found.
- `incomplete` / exit 3: it could not verify (a tool was missing, or a stage could not run).

The exit code is the verdict, and it does not depend on the console encoding. Current release: [v4.0.1](https://github.com/HUNT-001/ai-chip-design-platform/releases/tag/v4.0.1). It supersedes v4.0.0, whose `completed` compared only instruction PCs on real Spike logs.

### What `completed` means today

`completed` means: every instruction the core retired matches Spike's from the ELF entry through the program's end (its terminal self-loop; a core whose testbench halts on a store never retires it, and may declare that, see the table). Matching means the same PC, the same instruction word and the same register writes (a write on one side only fails; x0 written with zero is ignored, and x0 written non-zero fails on either side). When both logs report them, it also means the same stores, explicit CSR writes, privilege level and traps. A field that one log reports and the other does not makes the run `incomplete`, not `completed` (#164), except between two headerless logs (see the table). The simulators ran to the end, and nothing else that gates the verdict objected. It does not mean the core is correct beyond that: the rows marked "no" below are not compared. [docs/dut_commit_log.md](docs/dut_commit_log.md) is the field-by-field reference, [tests/test_comparator_mutation_table.py](tests/test_comparator_mutation_table.py) checks the PC, instruction, register, CSR, privilege, trap-cause, store and program-end rows on recorded Spike logs, and [tests/test_comparator_differential.py](tests/test_comparator_differential.py) checks trap cause, tval, epc and tvec.

| | Compared by the verdict | Tracked in |
|---|---|---|
| PC of every retired instruction | yes | |
| Register writes of each instruction: the same registers, the same values (x0 written with zero ignored; x0 written non-zero fails, on either side) | yes | |
| Program end (both logs reach the terminal self-loop at the same index; or the RTL log declares it stopped on a halt write, ends on a store to that address, and Spike has only the loop left; an early end that is not declared, or that the log does not bear out, fails) | yes | |
| Instruction word, as a hex number once the PCs agree (a record with no readable word on one side is `incomplete`) | yes | #201 |
| Explicit CSR writes, by address and value (an unknown CSR name is `incomplete`, never another CSR) | yes, except on a record where either side traps (counted as `csrs_on_trap`, not compared) | #202 |
| Privilege level | yes | #215 |
| Traps: a trap on one side only fails; when both trap, cause, tval, epc and tvec must match (a value one side does not give is `incomplete`) | yes | #215 |
| Stores: address and data, and size when both sides give it (Spike prints none). A store on one side only fails when both logs report stores (under a header, `"mem_writes": null` reads as "no store", #192); `mem_writes` reported by one side only gives `field_not_reported:stores:<side>` and an `incomplete` verdict, no longer a silent pass | yes | #164 |
| AGENT_H verifiers: they are handed the commit logs; a skipped report is "not observed", not clean, and a run where no gating verifier observed anything is `incomplete` | yes, when they run | #161, #220 |
| Test coverage of the comparator rows: 25 single-field mutants of recorded Spike logs, all detected by both comparators, no known gaps (tests/test_comparator_mutation_table.py). The differential test's 23 privilege and trap cases hold the two comparators equal, but its original 8 cases still vary only `mem_writes` | yes (mutation table) | #160 |
| Interrupt timing: the ISS is not interrupt-injected, so nothing after the core's first interrupt record is compared, and the run is `incomplete` (`interrupt_timing_not_modelled`) | no | |
| Implicit CSR updates: the writes a trap entry performs (`mepc`, `mcause`, `mtval`, `mstatus`) and the `mstatus`/`mstatush` writes of an `mret` | no, by decision: `csrs` holds explicit CSR-instruction writes only, on both sides, and Spike's `mret` `mstatus` writes are dropped (see docs/dut_commit_log.md) | #190 |
| Loads (`mem_reads`) | no | |
| Perf counters and `cycle`: ignored by design, and not yet named as not compared in the report | no | #159, #177 |
| Two headerless logs are compared less: `priv` on one side only stays quiet in the orchestrator, and a record that lacks the `trap` key on either side has no trap compared (named `undeclared (legacy)`), so a core that misses a trap passes the orchestrator with such a log; `csrs` on one side only also stays quiet there | weaker | #214 |
| ISS log when `AGENT_F/coverage_pipeline.py` is absent (stale fallback parser) | PC only | #167 |

Two limits come from Spike itself and no comparator change removes them: its commit log prints no access size for memory accesses, and it does not log the CSR writes a trap entry performs.

```mermaid
flowchart TD
    IN["Inputs<br/>RTL file · seed"] --> CLI["ava_patched.py main()"]
    CLI --> P1

    subgraph P1 ["Phase 1 · semantic analysis"]
        SA["AVA._semantic_analysis<br/>(in ava_patched.py)"]
    end
    P1 --> P2

    subgraph P2 ["Phase 2 · testbench generation"]
        TB["AVA._generate_tb_suite<br/>RV32IMTestGenerator (in ava_patched.py)"]
    end
    P2 --> P3

    subgraph P3 ["Phase 3 · tandem simulation (SpikeISS.run_tandem)"]
        RTL["RTL sim<br/>Verilator subprocess"]
        ISS["ISS<br/>Spike subprocess"]
        COV["AGENT_F coverage_pipeline<br/>coverage backend"]
        CMP["CommitLogComparator<br/>(in ava_patched.py)"]
        RTL --> CMP
        ISS --> CMP
        RTL --> COV
    end
    RTL -->|"no commit log<br/>(tool missing or stubbed)"| UNOBS(["unobserved"])
    ISS -->|"no commit log<br/>(tool missing or stubbed)"| UNOBS
    CMP -->|"any mismatch"| BUGS(["results.bugs<br/>comparator:KIND"])
    P3 --> P4

    subgraph P4 ["Phase 4 · analysis"]
        AN["AVA._performance_cop<br/>AVA._security_injector"]
    end
    P4 --> P5

    subgraph P5 ["Phase 5 · coverage adaptation"]
        CA["UCB1CoverageDirector.adapt_cold_paths<br/>(in ava_patched.py)"]
    end
    P5 --> P6

    subgraph P6 ["Phase 6 · extended verification (optional: only if self.enable_extended)"]
        EXT["_run_extended_pipeline<br/>AGENT_I memory model · AGENT_J CDC<br/>AGENT_K perf · AGENT_L equivalence<br/>AGENT_H verifiers · AGENT_G causal engine<br/>AGENT_B testbench_generator"]
    end

    EXT -->|"verifier exits 1"| VIOL(["violations"])
    EXT -->|"verifier reports pass:false"| VIOL
    EXT -->|"verifier exits 3, or a stage hits an<br/>OSError / timeout (run_stage)"| INC(["incomplete list"])
    UNOBS --> INC
    P5 -.->|"extended off"| V

    BUGS --> V
    VIOL --> V
    INC --> V
    V{{"verdict_from_reports"}}

    V -->|"any finding<br/>(a finding outranks could-not-check)"| F(["failed · exit 1"])
    V -->|"no finding, something could not verify"| I(["incomplete · exit 3"])
    V -->|"no finding, nothing missing"| C(["completed · exit 0"])

    style UNOBS fill:#3a2d1d,stroke:#d29922,color:#fff
    style INC fill:#3a2d1d,stroke:#d29922,color:#fff
    style I fill:#3a2d1d,stroke:#d29922,color:#fff
    style BUGS fill:#3a1d1d,stroke:#f85149,color:#fff
    style VIOL fill:#3a1d1d,stroke:#f85149,color:#fff
    style F fill:#3a1d1d,stroke:#f85149,color:#fff
    style C fill:#0d2818,stroke:#3fb950,color:#fff
```

Boxes are placed by their call site in `ava_patched.py`; [the notes](docs/ava-run-path.md) say what each edge means.

---

## What this is

This repository contains two related things.

**AVA** is a verification pipeline. Give it RTL and it runs semantic analysis,
generates a testbench, executes the design against a golden ISS, compares the
two commit logs instruction by instruction, analyses coverage, and generates new
tests aimed at what the campaign has not yet reached. Twelve agents, most of
which run with no EDA toolchain at all.

**VOE** is the research track underneath it, and it asks a harder question: when
an automated agent reports that a design is verified, *why should anyone believe
it?* VOE is built on a small frozen kernel in which a claim cannot exist without
a witness — a real artifact, produced by a real tool, that can be re-checked
later. Every policy change is pre-registered before data is collected and
recorded in an append-only ledger, including the ones that failed.

The two halves share a conviction that the interesting failure in verification
is not the crash. It is the green result that means nothing.

> **Worked example, from this repository's own history.** Four bugs
> ([#1](../../issues/1)–[#4](../../issues/4)) were reported against AVA. None
> was a crash. One made the commit-log comparator — documented as "the sole
> arbiter of pass/fail" — return **PASS** on runs containing real store-data
> corruption. All four had passing tests, because the fixtures were built from
> the implementations rather than the schemas. And CI never ran those tests
> anyway. See [What went wrong, and what it changed](#what-went-wrong-and-what-it-changed).

---

## At a glance

| | |
|---|---|
| **Pipeline agents** | 12 (`AGENT_A` … `AGENT_L`) + 66 `AGENT_H` modules imported by the orchestrator (73 files in `AGENT_H/`) |
| **Runs without EDA tools** | Yes — core loop and most agents are pure Python |
| **Real tools when present** | Verilator, Spike ISS, Yosys, SymbiYosys + z3, RISC-V GCC |
| **Test suite** | see the [Tests badge](#testing) (`./run_tests.sh`; CI has no toolchain and skips more) |
| **VOE experiments** | 17 ledger records — 9 promoted, 4 rejected, 2 underpowered, 1 not evaluable, 1 not met |
| **Verification corpus** | 10 design boards, incl. cv32e40p FIFO, Ibex ALU, and two stochastic benchmarks |
| **Python** | 3.10, 3.11, 3.12 |

---

## Demo

**Full pipeline** — the six phases running on a sample core.

![AVA pipeline](docs/media/ava-pipeline.gif)

**Bug detection** — the comparator catching store-data corruption that used to read as PASS.

![Bug detection](docs/media/bug-detect.gif)

**Verdict exit code** — the verdict is carried in the process exit code, so CI can gate on it.

![Verdict exit code](docs/media/verdict-exit-code.gif)

**Eligibility gate** — VOE refusing to report a result because the board cannot exhibit the effect.

![VOE eligibility gate](docs/media/voe-eligibility.gif)

Each GIF is regenerated from a driver script in [`docs/media/drivers/`](docs/media/drivers),
so a demo can be re-rendered when behaviour changes instead of quietly becoming
a screenshot of a version nobody runs (see [Recording the demos](#recording-the-demos)).

---

## Table of contents

- [Quick Start](#quick-start)
- [Installation](#installation)
- [Part I — AVA: the verification pipeline](#part-i--ava-the-verification-pipeline)
  - [Pipeline architecture](#pipeline-architecture)
  - [Agent map](#agent-map)
  - [Verification confidence score](#verification-confidence-score)
  - [Command reference](#command-reference)
- [Part II — VOE: the Verification Operating Environment](#part-ii--voe-the-verification-operating-environment)
  - [The kernel](#the-kernel-a-claim-needs-a-witness)
  - [The controls](#the-controls)
  - [The capability ledger](#the-capability-ledger)
  - [Stochastic benchmarks](#stochastic-benchmarks)
- [Part III — The engineering platform: evidence, graph, intelligence, campaigns, workspace](#part-iii--the-engineering-platform-evidence-graph-intelligence-campaigns-workspace)
- [Reproducibility](#reproducibility)
- [Testing](#testing)
- [What went wrong, and what it changed](#what-went-wrong-and-what-it-changed)
- [Repository layout](#repository-layout)
- [Contributing](#contributing)
- [License](#license)

---

## Quick Start

No EDA toolchain required for any of these.

```bash
git clone https://github.com/HUNT-001/ai-chip-design-platform.git
cd ai-chip-design-platform
python3 -m venv .venv && . .venv/bin/activate   # Ubuntu 24.04 refuses pip into the system Python (PEP 668)
pip install -r requirements.txt

# 1. Run the pipeline against an RTL file (any .sv; this one is in the repository)
python ava_patched.py --rtl phase15/rtl/mc_top.sv --microarch in_order

# 2. Run the test suite
bash run_tests.sh

# 3. Run a VOE experiment in mock mode (no tools needed)
cd voe_bench && python3 run_default_cached.py --mock
```

Expected: the pipeline writes a JSON report under `sim_runs/`, the suite reports
a clean pass with zero failures (the count is on the Tests badge), and the VOE runner prints a pre-registration digest
followed by a verdict against the committed rule.

Here is what those steps give on a machine without EDA tools. I measured it from a fresh clone on Ubuntu 24.04 (#279).

- Step 1 exits 3 and prints `Status: incomplete`. No simulator ran, so no verifier observed anything; that is the correct verdict, not a broken install. The report is still written to `sim_runs/<run>/`.
- Step 2 uses the first Python that has both pytest and pytest-asyncio, trying `/usr/bin/python3` first. In a fresh venv that is the venv's Python. The suite takes about 10 minutes.
- If Verilator is installed, install bubblewrap too (`sudo apt install bubblewrap`). Tool stages refuse to run without a sandbox (#265), so two real-Verilator tests fail.
- If the Ibex fusesoc venv is set up, `test_ibex_rvfi_tracer.py::test_end_to_end_on_the_real_simulator` fails until you run `bash validation/ibex/build_ibex.sh`. That is on purpose: it does not skip when the tools are there.

---

## Installation

### Core (pure Python)

```bash
pip install -r requirements.txt
```

That is enough for AGENT_A, D, F, I, K, every `AGENT_H` module, the whole test
suite, and VOE in `--mock` mode.

### Optional EDA tools

Each unlocks specific agents; none is required for the core loop.

| Tool | Unlocks | Install |
|---|---|---|
| **Verilator** ≥ 5.0 | RTL simulation, coverage, the stochastic benchmarks | [verilator.org](https://verilator.org/guide/latest/install.html) |
| **Spike ISS** | Golden-model tandem simulation (AGENT_C) | [riscv-isa-sim](https://github.com/riscv-software-src/riscv-isa-sim) |
| **Yosys + SymbiYosys + z3** | Formal proofs, equivalence checking (AGENT_J, L, VOE formal channel) | [SymbiYosys docs](https://symbiyosys.readthedocs.io) |
| **RISC-V GCC** | Compliance suite, compiled test generation (AGENT_E, G) | `riscv32-unknown-elf-gcc` |

The easiest way to get Verilator, Yosys, SymbiYosys and z3 together is the
[OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build), which is what
this project's results were produced with.

**Graceful degradation is a design property, not an accident.** An agent whose
tool is absent reports that it did not run. It does not silently substitute a
weaker check and report success — that distinction is enforced by the positive
controls described in [The controls](#the-controls).

---

## Part I — AVA: the verification pipeline

### Pipeline architecture

The run path is drawn at the top of this README. Phases 1 to 5 run in
`ava_patched.py` itself (`AVA._semantic_analysis`, `_generate_tb_suite`,
`SpikeISS.run_tandem`, `_performance_cop` and `_security_injector`,
`UCB1CoverageDirector`); phase 6 is the extended pipeline and is optional.

Phases 1–5 are the core loop. Phase 6 runs when `enable_extended` is set and the
extended modules are importable (`--no-extended` turns it off).

### The comparator is the arbiter

```mermaid
flowchart LR
    subgraph Golden
        S[Spike ISS] --> SL[iss_commit.jsonl]
    end
    subgraph DUT
        V[Verilator RTL] --> VL[rtl_commit.jsonl]
    end
    SL --> CMP{{"AGENT_D<br/>_FieldComparator"}}
    VL --> CMP
    CMP -->|per instruction| CHK["pc · instr · regs · csrs<br/>mem_writes · mem_reads<br/>trap cause/tval/epc"]
    CHK -->|match| PASS([EXIT_PASS])
    CHK -->|divergence| BUG["bug report<br/>+ hypothesis<br/>+ repro command"]
    BUG --> MIN["AGENT_H minimizer<br/>delta-debug"]

    style PASS fill:#0d2818,stroke:#3fb950,color:#fff
    style BUG fill:#3a1d1d,stroke:#f85149,color:#fff
```

[`AGENT_A/interfaces.md`](AGENT_A/interfaces.md) P1 states: *the comparator is the sole arbiter of pass/fail. No
other signal overrides a comparison result.* That makes every field it fails to
read a silent false PASS — which is exactly what [#1](../../issues/1) turned out
to be.

### Agent map

Every module below exists in this tree. `ava_patched.py` imports B, F, G, H, I, J, K
and L. It does not import A, C, D or E: those are standalone CLIs, and the
orchestrator carries its own `CommitLogComparator`, a copy of AGENT_D's.

| Agent | Module | Task | EDA needed |
|---|---|---|---|
| A | `AGENT_A/` | Schema validation, DUT semantic parsing | — |
| B | `AGENT_B/` | RTL/ISS backend wiring, Verilator build | Verilator |
| C | `AGENT_C/` | Spike ISS execution, commit-log capture | Spike |
| D | `AGENT_D/` | Commit-log comparison, bug hypothesis | — |
| E | `AGENT_E/` | RISC-V compliance test runner | GCC + Spike |
| F | `AGENT_F/` | Coverage analysis, cold-path ranking, trend DB | — |
| G | `AGENT_G/` | Genetic + causal test generation | GCC (optional) |
| I | `AGENT_I/` | RVWMO memory-model validator (litmus tests) | — |
| J | `AGENT_J/` | CDC / reset / power checks | Yosys (optional) |
| K | `AGENT_K/` | Microarchitectural performance collector | — |
| L | `AGENT_L/` | RTL→netlist equivalence checking | Yosys + sby |

<details>
<summary><b>Selected extended modules</b> (the orchestrator imports 66 from <code>AGENT_H</code>)</summary>

| Module | File | Task |
|---|---|---|
| intent | `AGENT_H/agent_h_intent.py` | Architectural intent verification |
| contract | `AGENT_H/contract_dsl.py` | Design contract DSL (`@contract`) |
| temporal | `AGENT_H/temporal_checker.py` | LTL-style temporal property monitors |
| security | `AGENT_H/security_intel.py` | Spectre / privilege / covert-channel detection |
| causal | `AGENT_G/causal_engine.py` | Causal-AI guided test generation |
| minimizer | `AGENT_H/minimizer.py` | Delta-debug counterexample minimisation |
| formal-fuzz | `AGENT_H/formal_fuzzer.py` | SymbiYosys witness → assembly seeds |
| twin | `AGENT_H/digital_twin.py` | Python micro-ISS for fast pre-screening |
| explainer | `AGENT_H/explainer.py` | Human-readable bug explanations |
| root-cause | `AGENT_H/root_cause_localizer.py` | RTL root-cause localisation |
| knowledge-graph | `AGENT_H/knowledge_graph.py` | Cross-campaign verification knowledge graph |
| economics | `AGENT_H/economics_engine.py` | Verification ROI / bugs-per-hour ledger |
| confidence | `AGENT_H/confidence_scorer.py` | Weighted confidence score ∈ [0,1] |
| cross-domain | `AGENT_H/cross_domain.py` | CRYPTO / DMA / UART DUT adapters |
| rtl-graph | `AGENT_H/rtl_graph.py` | RTL netlist graph (also VOE's static channel) |

</details>

### Verification confidence score

The confidence score summarises how much evidence a run produced and how good
it was. It is not a sign-off: the run's verdict (exit 0 / 1 / 3) is the gate,
and the band never claims more than the verdict.

| Band | Score | Meaning |
|---|---|---|
| **VERIFIED** | ≥ 0.90 | Strong evidence, every active source near clean |
| **HIGH** | ≥ 0.70 | Good evidence, minor gaps |
| **MEDIUM** | ≥ 0.50 | Partial evidence, more testing advised |
| **LOW** | ≥ 0.30 | Significant gaps |
| **CRITICAL** | < 0.30, or the run failed | Major functional issues present |
| **INCOMPLETE** | any | A check could not verify (exit 3) |
| **INSUFFICIENT_EVIDENCE** | any | No source ran, or fewer than 3 ran for MEDIUM or better |

The score is a weighted mean over the evidence sources that actually ran.
Sources that could not run contribute nothing rather than contributing a
default; the mismatch rate counts only when commits were compared. The weights
are hand-set and not yet calibrated. `confidence_report.json` keeps the band
the score alone earned as `evidence_band`, next to the capped `band`.

### Command reference

```bash
# Minimal — no EDA tools
python ava_patched.py --rtl core.sv --microarch in_order

# Disable the extended pipeline (phases 1–5 only)
python ava_patched.py --rtl core.sv --no-extended

# With RTL sources for root-cause localisation
python ava_patched.py --rtl core.sv --rtl-sources src/

# Custom coverage target and timeout
python ava_patched.py --rtl core.sv --target-cov 95 --timeout 3600

# Reproducible run
python ava_patched.py --rtl core.sv --seed 42 --run-dir sim_runs/exp1

# Report formats
python ava_patched.py --rtl core.sv --formats json,csv,html
```

| Flag | Meaning |
|---|---|
| `--rtl` | Path to the RTL file under test |
| `--rtl-sources` | Directory of sources for root-cause analysis |
| `--microarch` | `in_order` \| `out_of_order` |
| `--isa` | RISC-V ISA string (default `rv32im`) |
| `--seed` | Campaign seed — same seed, same campaign |
| `--target-cov` | Coverage target percentage |
| `--timeout` | Wall-clock budget in seconds |
| `--run-dir` | Output directory |
| `--formats` | `json`, `csv`, `html` |
| `--no-llm` | Disable the LLM layer |
| `--no-extended` | Skip Phase 6 |
| `--spike` | Path to the Spike binary |
| `--log-commits` | Emit commit logs |

---

## Part II — VOE: the Verification Operating Environment

> *"The agent isn't the product any more. The organisation is."*

AVA answers *how do we verify this design?* VOE asks the question one level up:
**how do we know the verification itself is sound?** It is built on a frozen
kernel (VSA v1.0) that has not changed while everything above it has.

### The kernel: a claim needs a witness

```mermaid
flowchart TD
    subgraph CH [Evidence channels · real tools only]
        FC["FormalChannel<br/>SymbiYosys + z3"]
        SC["SimChannel<br/>Verilator"]
        STC["StaticChannel<br/>rtl_graph"]
    end

    FC & SC & STC --> EV["Evidence<br/>status · witness path · n"]
    EV --> J{{"Judgment(φ, warrant, evidence, witness)"}}
    J -->|witness is None| ERR[["ValueError — Wit-1<br/>no claim without provenance"]]
    J -->|witness present| W{warrant type}
    W -->|proof| DED["DEDUCTIVE<br/>risk fully discharged"]
    W -->|samples| IND["INDUCTIVE<br/>residual risk R() via<br/>Clopper-Pearson on n_eff"]
    DED & IND --> KS[(KnowledgeState)]
    KS --> LAW["check_laws()<br/>Wit-1 · Struct-2 · Sem-2′ · Safe-1"]
    LAW --> AUD["witness audit<br/>re-hash every artifact"]

    style ERR fill:#3a1d1d,stroke:#f85149,color:#fff
    style J fill:#1d2b3a,stroke:#4a9eff,color:#fff
```

Three properties do the work:

1. **A witness is mandatory.** `Judgment(φ, warrant, evidence, witness=None)`
   raises. Every claim cites a real file produced by a real tool.
2. **Witnesses are re-hashed, not merely recorded.** A stamp nothing verifies is
   decoration. `audit_knowledge()` re-checks that the artifact cited is still
   the artifact that was cited.
3. **Warrants are typed.** A formal proof discharges risk unboundedly. A
   simulation pass does not — it carries residual risk computed from the
   effective sample count. A bounded model check that passes is strong evidence
   and is *not* labelled a proof.

### The controls

Each control exists because something got past the previous ones.

```mermaid
flowchart LR
    Q[Question] --> EL{{"Eligibility gate<br/>can this board exhibit<br/>the phenomenon at all?"}}
    EL -->|no| NE[["NOT EVALUABLE<br/>no metric computed"]]
    EL -->|yes| PR["Pre-registration<br/>criteria hashed<br/>BEFORE data"]
    PR --> VG{{"Vacuity gate<br/>negative control<br/>MUST fail"}}
    VG -->|passes when it should fail| VAC[["assertions not binding<br/>refuse to certify"]]
    VG -->|fails correctly| PC{{"Positive control<br/>known-good DUT<br/>MUST pass"}}
    PC -->|fails| BAD[["checker unvalidated<br/>refutations rejected"]]
    PC -->|passes| RUN[Run campaigns]
    RUN --> DEC["Apply the committed rule"]
    DEC --> V{{MET · NOT MET<br/>UNDERPOWERED}}
    V --> LED[(Append-only<br/>capability ledger)]

    style NE fill:#3a2d1d,stroke:#d29922,color:#fff
    style VAC fill:#3a1d1d,stroke:#f85149,color:#fff
    style BAD fill:#3a1d1d,stroke:#f85149,color:#fff
```

| Control | Refuses to let you… |
|---|---|
| **Vacuity gate** | issue proofs from assertions that cannot fail |
| **Positive control** | accept refutations from a checker that fails spuriously |
| **Negative control** | trust a reference model that passes on broken RTL |
| **Witness audit** | keep a claim whose evidence has changed |
| **Pre-registration** | choose the success criteria after seeing the data |
| **Eligibility gate** | compute a metric on a board that cannot exhibit the effect |

**`NOT EVALUABLE` is a first-class verdict.** It is not a weak `NOT MET`.
A `NOT MET` says the effect is absent or too small; `NOT EVALUABLE` says the
question was never asked, because the environment could not exhibit the
phenomenon. Conflating them is how a benchmark mismatch gets recorded as a
scientific finding. See [`voe/eligibility.py`](voe/eligibility.py).

### The capability ledger

Append-only, and the failures are the point. A ledger containing only successes
is a marketing document.

| # | Decision | Subject |
|---|---|---|
| 1 | `REJECTED` | H-uncertainty (posteriors + priced value-of-data) |
| 2 | `PROMOTED` | K-multistep |
| 3 | `UNDERPOWERED` | K-multistep |
| 4 | `REJECTED` | L-static-onestep |
| 5 | `PROMOTED` | **M-static-cached** — the current default policy |
| 6 | `REJECTED` | H-uncertainty (reconsideration) |
| 7 | `PROMOTED` | Lemma-decomposed proof |
| 8 | `PROMOTED` | N-lemmafirst |
| 9 | `REJECTED` | H-uncertainty (reconsideration) |
| 10 | `PROMOTED` | mv_filter coupling probe |
| 11 | `PROMOTED` | N-lemmafirst (second design family) |
| 12 | `UNDERPOWERED` | N-lemmafirst on a mixed sim+formal board |
| 13 | `NOT EVALUABLE` | Experiment 15 — no stochastic effect existed in the corpus |
| 14 | `PROMOTED` | sat_mac stochastic benchmark |
| 15 | `PROMOTED` | sat_mac, corrected stimulus |
| 16 | `PROMOTED` | pfifo — second stochastic benchmark |
| 17 | `NOT MET` | Stochastic Generalization Gate |

**9 promoted · 4 rejected · 2 underpowered · 1 not evaluable · 1 not met**

Five attempts to add machinery lost to rules that remove it. The current default
policy, `M-static-cached`, is the simplest thing that ever beat the incumbent:
read each design's structure once, then commit. No posterior, no lookahead, no
learned model.

Record 17 is worth reading in full. It is a **negative result with a
quantitative cause**: a stateful FIFO was expected to produce a
non-memoryless detection curve and did not, because its occupancy chain mixes in
~12 cycles while its rare corner arrives once in ~1556 — a ratio of ~130, so the
state is forgotten many times over between opportunities. Statefulness is not
the variable that produces a distinct stochastic regime; the ratio of mixing
time to rare-event interval is.

### Stochastic benchmarks

Two designs where the same action genuinely *sometimes* catches a bug:

| Board | Design | Mutant | Rarity mechanism |
|---|---|---|---|
| [`voe_stoch/`](voe_stoch) | `sat_mac` — saturating signed MAC | one line: the `(-128)×(-128)` product | memoryless; 1 input pair in 65 536 |
| [`voe_stoch2/`](voe_stoch2) | `pfifo` — depth-6 FIFO with flush-but-first | one line: missing pointer wrap | occupancy walk must sit at the last slot when a rare control event arrives |

Both admitted under a configuration hashed before any campaign ran. `pfifo`'s
measured curve:

| cycles | detections | P(detect) | 95% CI (Clopper-Pearson) |
|---:|---:|---:|---|
| 64 | 0/24 | 0.000 | [0.000, 0.142] |
| 128 | 0/24 | 0.000 | [0.000, 0.142] |
| 256 | 2/24 | 0.083 | [0.010, 0.270] |
| 512 | 8/24 | 0.333 | [0.156, 0.553] |
| 1024 | 11/24 | 0.458 | [0.256, 0.672] |
| 2048 | 15/24 | 0.625 | [0.406, 0.812] |
| 4096 | 21/24 | 0.875 | [0.676, 0.973] |

A **grid** of campaign lengths is committed, not a single chosen length, and the
whole curve is published including the degenerate points. There is no post-hoc
selection available because there is nothing to select. Shrinking the vector
count until a bug is sometimes missed would tune the instrument until the
hypothesis became testable; it was considered, refused, and the refusal is in
the ledger.

---

## Part III — The engineering platform: evidence, graph, intelligence, campaigns, workspace

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

**Problem.** A verification run produces a verdict, but an engineer also needs to know whether to trust it, what changed since it last passed, which module and commit are likely at fault, which tests to run next, and whether a fix holds. **Users:** RTL and verification engineers on a small team, and reviewers who need to check a claim.

| Layer | What it does | Where |
|---|---|---|
| AVA | runs tandem RTL/ISS verification and writes bug reports | `ava_patched.py`, `AGENT_*` |
| Provenance | every run becomes a sealed `ava-evidence/1.0` record: commit, dirty flag, source hashes, tools, seed, configuration digest, observed exit status, artifacts | `ava_evidence/` |
| VOE checks | validation (COMPLETE … INVALID) and trust (VERIFIED needs a reproduction and an independent check; SUPPORTED is an observed pass with complete evidence) | `ava_evidence/validate.py`, `trust.py`; research kernel in `voe/` |
| Verification graph | links executions, tests, revisions, files, modules, failures and evidence, with edge strength and provenance | `ava_graph/` |
| Engineering intelligence | regressions against a recorded passing baseline, failure clusters, graded root-cause hypotheses, test recommendations, risk | `ava_graph/intel/`, `ava_graph/campaign/risk.py` |
| Debugging | nine-step investigation; a proposed patch validated in throwaway worktrees against a control | `ava_graph/intel/debug.py`, `patch.py`, `patch_validation.py` |
| Campaigns | risk-based plans, approval by a named engineer, scheduling with dependencies, resources and adaptive rules | `ava_graph/campaign/` |
| Workflow | the sixteen stages above in order, each with an explicit state; failures block their dependants visibly | `ava_graph/workflow.py` |
| Workspace | read-only browser view of projects, campaigns, evidence, failures, investigations, plans and audit | `ava_graph/workspace.py`, `ava_graph/web/` |

Forge: `ava_graph/forge.py` produces the event and panel data for the Atlassian Forge triage app, which lives in its own repository.

### Run the demonstration

```bash
make demo                         # fresh workspace in /tmp/ava-demo, four scenarios, prints a reader token once
make workspace                    # then open http://127.0.0.1:8765/ and paste the token
make demo-clean
```

The demonstration design (tinysoc-c) and its simulator are synthetic; the runs are real processes with sealed records. Nothing in it is a Verilator, Spike, Vivado or FPGA result. Step-by-step: [`docs/day10/DEMO_SCENARIO_GUIDE.md`](docs/day10/DEMO_SCENARIO_GUIDE.md).

### Run the tests

```bash
make release-check                # supported suite, raw output under release-check/
make test-platform                # graph, intelligence, campaigns, reliability, workflow, workspace
```

### Limits

No real RTL bug has been caught end to end yet, no real regression has been shown (the Ibex sample has no passing run), and untrusted RTL is not sandboxed. The full list is in [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md); component status is in [`docs/day10/FINAL_PLATFORM_STATUS_MATRIX.md`](docs/day10/FINAL_PLATFORM_STATUS_MATRIX.md).

More: [`ARCHITECTURE.md`](ARCHITECTURE.md), [`API_DOCUMENTATION.md`](API_DOCUMENTATION.md), [`DEVELOPMENT_SETUP.md`](DEVELOPMENT_SETUP.md), [`TESTING_GUIDE.md`](TESTING_GUIDE.md), [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md).

---

## Reproducibility

Every headline number above can be re-derived. Tool versions used to produce
them:

| Component | Version |
|---|---|
| Python | 3.10 / 3.11 / 3.12 |
| Verilator | 5.049 |
| Yosys / SymbiYosys | OSS CAD Suite |
| SMT solver | z3 |
| OS | Ubuntu 22.04 / WSL2 |

### Claims and how to check them

| Claim | Command | Expected | Tools |
|---|---|---|---|
| The suite passes | `./run_tests.sh` | zero failures; the count is on the Tests badge | none |
| `sat_mac` is a valid stochastic benchmark | `cd voe_stoch && python3 characterise.py --seeds 40` | `ELIGIBLE`, 0 < P(detect) < 1, controls pass | Verilator |
| `pfifo` is a valid stochastic benchmark | `cd voe_stoch2 && python3 characterise.py --seeds 24` | `ELIGIBLE` at 256–4096 cycles, table above | Verilator |
| The two boards are one regime, not two | `cd voe_bench && python3 run_stoch_transfer.py --real --seeds 24` | `ONE REGIME` — gate does not pass | Verilator |
| The shape statistic is calibrated | `cd voe_bench && python3 run_stoch_transfer.py --calibrate` | ~5% false alarm, ~99% power at 24 seeds | none |
| `M-static-cached` beats the incumbent | `cd voe_bench && python3 run_default_cached.py --real --seeds 24` | `MET`, +12.2% | Verilator + sby |
| Lemma-first ordering wins on 2 families | `cd voe_bench && python3 run_coupled_two.py --real --seeds 12` | `MET`, +22.2% | sby + z3 |
| The FIFO coupling is measured, not declared | `cd voe_fifo/formal && sby -f fifo_coupling.sby` | `state_match` PASS, `integrity` UNKNOWN, `integrity_mut` FAIL@7 | sby + z3 |

Every runner prints its pre-registration digest and whether it is `INTACT`
before reporting anything. A modified commitment invalidates the run.

### Things that will *not* reproduce, and why

- **`--mock` mode never characterises a benchmark.** Mock returns a fixed
  verdict by construction, so every curve is flat. The scripts say so and refuse
  to draw conclusions.
- **Seed counts are not sample counts on deterministic boards.** Experiments 13
  and 14 ran one campaign N times; their gains are exact arithmetic, not
  estimates. This is recorded as a limitation, not hidden.
- **The transfer statistic degrades with more seeds.** False-alarm rate rises
  from ~5% at 24 seeds to ~14% at 48, because exact intervals shrink faster than
  a one-parameter fit can track. "Run it with more seeds" is not an available
  response to an ambiguous verdict, and the seed count is committed in advance
  like any other configuration.

### Recording the demos

The GIFs are recorded with [asciinema](https://asciinema.org) and rendered
with [agg](https://github.com/asciinema/agg), via `docs/media/drivers/render_demo.sh`:

```bash
cd docs/media/drivers
./render_demo.sh ava-pipeline      driver_ava.sh      ..
./render_demo.sh bug-detect        driver_bug.sh      ..
./render_demo.sh verdict-exit-code driver_verdict.sh  ..
./render_demo.sh voe-eligibility   driver_voe.sh      ..
```

Check each output with `file`, not the exit code. The drivers are plain shell
scripts, so a demo can be regenerated when behaviour changes instead of quietly
becoming a screenshot of a version nobody runs.

---

## Testing

```bash
./run_tests.sh          # everything; zero failures expected
make test               # same, via make
make test-full          # includes integration tests
```

`run_tests.sh` disables pytest plugin autoloading and allow-lists what it needs,
then **exits non-zero if no interpreter has `pytest-asyncio`**. Without that,
`tests/test_agents.py`'s async tests degrade to warnings and the suite reports
success having checked nothing.

| Suite | Tests | Covers |
|---|---|---|
| `tests/test_agents.py` | 501 | Core orchestrator, agent wiring |
| `tests/test_extended_agents.py` | 206 | The extended modules |
| `tests/test_failure_memory.py` | 68 | **Permanent adversarial regressions** |
| `tests/test_voe_kernel.py` | 79 | Kernel laws, warrants, pre-registration |
| `tests/test_coverage_pipeline.py` | 6 | Coverage DB, error policy |
| `AGENT_C/test_spike_parser.py` | 67 | Spike log parsing |
| `AGENT_C/test_run_iss_integration.py` | 43 | ISS integration |
| `AGENT_D/test_comparator.py` | 94 | Commit-log comparison |
| `AGENT_E/test_compliance_runner.py` | 112 | RISC-V compliance |

The nine files above are 1176 of the suite; the rest are the other files under `tests/`.

`test_failure_memory.py` is unusual and worth explaining: it does not test what
the system is supposed to do. It tests **what previously worked and was wrong** —
every configuration that produced a confident, plausible, incorrect result. Each
case names its incident. All of them happened.

CI runs every suite on Python 3.10, 3.11 and 3.12, plus a guard step that fails
the build if a `test_*.py` exists which the pytest step does not execute.

---

## What went wrong, and what it changed

Four bugs were reported against this repository. Not one was a crash.

| Issue | Defect | Why CI was green |
|---|---|---|
| [#1](../../issues/1) | Comparator never read canonical `mem_writes` / nested `trap` — returned **PASS** on real store corruption | fixtures built in the flat layout the buggy parser expected |
| [#2](../../issues/2) | Spike parser labelled every store as a load | the test asserted `addr`, never `type` |
| [#3](../../issues/3) | `record()` called with a nonexistent kwarg; `TypeError` swallowed by `except Exception` | the crash *was* the swallowed exception |
| [#4](../../issues/4) | Validator and schema defined disjoint status vocabularies | the fixture used a status valid only under the wrong one |

The common cause: **the test suite agreed with the bug**, because fixtures were
written from the implementation rather than from the schema.

And beneath that, a simpler one — **CI ran a single test file.** 
`test_comparator.py`, `test_spike_parser.py`, `test_extended_agents.py` and four
others never executed on a pull request. All four bugs lived in code whose tests
CI was not running. "CI was green" was true and meaningless.

What changed: canonical-schema fixtures, invariant tests instead of
instance tests, an error policy that distinguishes environment failures from
programming errors, the full suite in CI, and a guard that fails the build if a
test file exists which CI does not run. Thanks to
[@Premchand006](https://github.com/Premchand006), who reported all four with
root causes and reproducers.

---

## Repository layout

```
ai-chip-design-platform/
├── ava_patched.py            # main entry point (AVA orchestrator)
├── run_tests.sh              # deterministic test entry point
│
├── AGENT_A/ … AGENT_L/       # the 12 pipeline agents
│   ├── AGENT_A/              #   schema validation, DUT extraction
│   │   ├── commitlog.schema.json
│   │   ├── run_manifest.schema.json
│   │   └── interfaces.md     #   the inter-agent contract
│   ├── AGENT_D/              #   the comparator — sole arbiter of pass/fail
│   └── AGENT_H/              #   extended verification modules
│
├── voe/                      # VOE kernel and policy layer
│   ├── eligibility.py        #   the gate before all other gates
│   ├── preregistration.py    #   hashed criteria, hashed commitments
│   ├── policy.py             #   policies as data
│   └── binomial.py           #   exact Clopper-Pearson intervals
├── phase3/
│   └── evidence_channels.py  # FormalChannel · SimChannel · StaticChannel
├── voe_bench/                # experiment runners
│   └── capability_ledger.json  #   append-only record of every verdict
├── voe_fifo/ voe_ibex/ …     # verification corpus (10 boards)
├── voe_stoch/ voe_stoch2/    # the two stochastic benchmarks
│
├── corpus/                   # vendored RISC-V cores (submodules)
├── tests/                    # test suites
├── docs/
│   ├── PLATFORM_OVERVIEW_AND_POC.md   # the full VOE record (1597 lines)
│   └── media/                # demo recording scripts
└── .github/workflows/ci.yml
```

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

**Bug fixes here follow a two-commit pattern:**

1. A commit adding a test that **fails**, written from the schema or
   specification — not from the code under test.
2. A commit with the fix, turning it green.

A reviewer can then check out the first commit and watch it go red. Given that
all four bugs above shipped with passing tests, "add a test" is not sufficient
on its own: the test has to be *demonstrated* to fail first.

Good places to start are issues labelled
[`good first issue`](../../issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).
Issues labelled `silent-failure` are the ones this project considers most
dangerous — they report success while broken.

---

## License

Apache-2.0 — see [LICENSE](LICENSE).

Vendored cores under `corpus/` retain their own licences (cv32e40p and
`cv32e40p_fifo` are Solderpad-0.51; Ibex, CVA6, BlackParrot and others carry
their upstream terms).
