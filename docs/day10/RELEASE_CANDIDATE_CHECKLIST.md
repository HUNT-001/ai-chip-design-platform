# Release candidate checklist

> **Scope.** Everything shown here ran on the synthetic tinysoc-c design or the existing Ibex sample, so it is a demonstration, not validation. Untrusted RTL runs with no sandbox, and there is no project isolation. No real RTL bug has been caught yet, and no count of RTL bugs is claimed.

Checked on the Day 10 branch. ✓ done and shown, ✗ not done, ~ done with a stated limit.

## Definition of done (Day 10 brief, part 15)

| # | Item | State | Evidence |
|---|---|---|---|
| 1 | Previous work recovered and audited | ✓ | `DAY_10_PROJECT_RECOVERY_REPORT.md`; all local branches merged |
| 2 | Coherent, verified architecture | ✓ | `FINAL_SYSTEM_ARCHITECTURE.md`, ADR register; the workflow runs it |
| 3 | Components integrated through working interfaces | ~ | 16 stages call the existing engines; AVA's live tandem path and the Atlassian app are outside the workflow |
| 4 | Forge presents actual platform information | ~ | the in-repo workspace does (all panels from backend data); the Atlassian Forge app is not changed (X7, separate repository) |
| 5 | Core workflow demonstrated end to end | ✓ (synthetic) | `ENGINEERING_DEMO_REPORT.md` |
| 6 | Reproducible demo environment | ✓ | `demo setup/tour/clean`, three identical fresh runs |
| 7 | Tests documented and reproducible | ✓ | `TESTING_GUIDE.md`, `scripts/release_check.sh`, raw output |
| 8 | Security and reliability limits explicit | ✓ | `RELEASE_SECURITY_ASSESSMENT.md`, `RELEASE_RISK_REGISTER.md`, `KNOWN_LIMITATIONS.md` |
| 9 | Performance reproducible | ✓ | `RELEASE_PERFORMANCE_BASELINE.md`, `perf10`, `perf9` |
| 10 | Onboarding documented | ✓ | README Part III, `DEVELOPMENT_SETUP.md` and the other root guides |
| 11 | Component-level status | ✓ | `FINAL_PLATFORM_STATUS_MATRIX.md` |
| 12 | No fabricated execution, validation or benchmark claim | ✓ | every number links to raw output; synthetic data labelled; hardware never claimed |

## Before any release (all need Pavan)

| Item | State |
|---|---|
| Review and merge the Day 10 branch | ✗ waits on your yes to push |
| Container isolation for untrusted RTL (F1) | ✗ blocks external use |
| A real RTL bug caught on real tools (pre-registered round) | ✗ laptop |
| A passing Ibex baseline | ✗ laptop |
| Comparator gaps #159/#160 | ✗ |
| Per-person identity for approvals (F3) | ✗ |
| Remove or change `make push` (F9) | ✗ your call |
| Version bump, tag, GitHub release, packages | ✗ not done and not to be done without your explicit approval |
| Forge panels (H5) | ✗ after 22 Dec |

## Release hygiene

| Item | State |
|---|---|
| No secrets in the repository or records | ✓ (Day 9 search; Day 10 adds none; demo token stored as a hash) |
| No AI attribution in commits or docs | ✓ |
| CI unchanged and green on `main` | ✓ (no CI change in Day 10) |
| New scripts listed in the CLI encoding guard | ✓ |
| Text I/O has explicit encodings | ✓ (guard test passes) |
