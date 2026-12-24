# Root-cause confidence and limitations

What the tiers mean, and what they do not:

- **CONFIRMED** means: restoring one region made every failing test of the group pass, at the same revision, seed, tools and configuration, and the unchanged failure reproduced. It shows the region is sufficient to cause the observed failures in this environment. It does not prove the original bytes were the intended behaviour, and it does not rule out a second defect the tests do not reach.
- **STRONGLY_SUPPORTED** means two independent kinds of evidence point at one hypothesis with a clear lead and no strong contradiction. No intervention ran.
- **WEAK**, **UNRESOLVED**, **MULTIPLE_PLAUSIBLE** are abstentions for repair purposes: no patch is generated below strongly_supported.

Limits I know of:

1. The score weights are hand-set and uncalibrated. There are 19 controlled scenarios, not enough labelled failures to fit or validate probabilities.
2. Operation decode works when a testbench prints the failing operation and a header defines its encoding. Testbenches that print nothing structured give module-level localization only.
3. "Changed since baseline" is a strong cue in a regression; with no passing baseline (pre-existing defects) the engine has less to go on and abstains more (S11).
4. REVERT_REGION tests one region at a time. Two defects in two regions each leave the other failing, so neither is confirmed (S12). Multi-region interventions are a Day 17 item.
5. A region restore that fixes the failure while the change was intended still reverts that intent. The assessment says so.
6. All evaluation data is synthetic faults on one six-module fixture (`DAY_16_THREATS_TO_VALIDITY.md`).
