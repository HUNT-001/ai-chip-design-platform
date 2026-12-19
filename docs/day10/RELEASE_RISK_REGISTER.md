# Release risk register

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Likelihood and impact are for the release candidate as scoped: a local, single-team engineering tool demonstrated on synthetic data. Owner "laptop" means the step needs Pavan's Windows/WSL machine.

| ID | Risk | Likelihood | Impact | Mitigation now | Next step | Owner |
|---|---|---|---|---|---|---|
| RR1 | Untrusted RTL or patches run with host file and network access (F1) | medium if shared, low if solo | critical | env allow-list, rlimits, `sandbox: false` recorded honestly | container worker (backlog item 2) | platform |
| RR2 | No real RTL bug has been caught end to end; the RTL bug harness (#217) has never run on real tools | certain (it is the current state) | high for any capability claim | every report says so | run `run_rtl_bugs.sh` under a pre-registered round | laptop |
| RR3 | No passing Ibex baseline, so no real regression result exists | certain | high | the workflow refuses to call failures regressions without a baseline | pre-registered round 3 with a clean Ibex run | laptop |
| RR4 | Synthetic results are read as silicon or simulator results | medium | high | `data_kind`, banners, `hardware_executed: false`, labels in every record and report | keep the labels when quoting results | everyone |
| RR5 | No project isolation (F2) | low (one user) | high (multi-team) | one workspace per project | per-project tokens | platform |
| RR6 | Approval names are not identities (F3) | low | medium | audit chain timestamps | per-person identity | platform |
| RR7 | Atlassian Forge app and this workspace drift apart | medium | medium | both read the same panel functions; contract tests against Forge's own logic | Forge panels after 22 Dec (handoff) | Forge chat |
| RR8 | Two separate merges into `main` before review (direct `make push`) | low | medium | none in code | remove or change the `push` target (F9) | Pavan |
| RR9 | Comparator blind spots (#159: 13 of 15 single-field divergences pass) undermine verdicts on real runs | high on real runs | high | open issue; offline replay 76/76 on its own fault set | fix #159/#160 before real campaigns | platform |
| RR10 | Single-threaded API and a global lock limit concurrent use | low | low | measured: planning 1.8 s at 8,000 executions | reader/writer lock (backlog item 3) | platform |
| RR11 | Dependencies unpinned by hash, no CVE scan (F7) | low | medium | demo path is stdlib only | `pip-audit` + hashes in CI | platform |
| RR12 | Fixture nondeterminism (`t-mul` jitter) confuses a reviewer | low | low | documented in the dataset spec | — | — |
| RR13 | `pytest-asyncio` and `httpx` are absent here, so two test files never run in this environment | certain | low | CI installs pytest-asyncio; `release_check.sh` lists what it skipped | install on the laptop (needs his yes) | laptop |
