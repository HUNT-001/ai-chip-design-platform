# Autonomous debugging evaluation (E7)

> Scope: synthetic tinysoc design with one-line injected faults and a Python stand-in simulator. This is a demo, not validation. There is no sandbox and no project isolation. Category: synthetic controlled fixture.

**Command.** `python -m research.day11.exp_patch --out docs/day11/raw --seeds 601-606`. Raw output is in `raw/e7_patch.json`. The harness takes one failing run for each distinct fault commit (24 faults: 6 each of regression, dependent_module, multiple and unrelated_module) and runs the Day 7 chain unchanged. Truth is read only after the engine finishes.

## Four conditions on the same 24 faults

| Condition | Result |
|---|---|
| 1. No automated debugging | 0 hypotheses, 0 patches. An engineer starts from the failing run. |
| 2. Hypothesis only | The investigated commit was the injected one, at a decisive tier, for **24/24** (95% CI 0.86–1.00). |
| 3. Patch without validation | 24/24 proposed, 24/24 correct. Accepting all of them unvalidated would have been right **here**. |
| 4. Patch with validation | 24/24 VALIDATED_IN_AVAILABLE_ENVIRONMENT, 0 false fix acceptances, 0 false rejections. Median 2.3 s per validation. |

Each validation ran the patch and an unpatched control in isolated git worktrees, on the failing test and on every test, and compared the two.

## Why "24/24" is a weak result

- **The proposer reverts the suspect commit's hunks.** On a one-line fault in a one-file commit, a correct commit attribution makes the revert correct by construction. Conditions 2, 3 and 4 measure one decision, and all three were bound to agree.
- **The faults are of the kinds the engine was written for.** On a real bug, where the fix is not the inverse of the introducing change, the revert proposer has nothing to offer. It refuses whenever the conclusion is not a decisive commit.
- **Validation's real value shows up only on bad patches** (next section and `PATCH_VALIDATION_EXPERIMENTS.md`).

## Engineering review still needed

Every patch ends in a state that waits for a named engineer's accept, and nothing is merged automatically. Day 11 did not change or apply any patch to the release candidate.
