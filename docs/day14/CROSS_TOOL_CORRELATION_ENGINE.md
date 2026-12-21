# Cross-tool correlation

`ava_graph/vcampaign/correlate.py`. Every rule is a function of the normalized results.

| Rule | Output | Strength |
|---|---|---|
| C1 same check and design digest, both verdicts | conflict (see the conflict model) | derived |
| C2 tool output and exit status disagree, or exit 0 but VOE finds the evidence incomplete | conflict `EVIDENCE_DISAGREES` | derived |
| C3 a build that did not pass | note `NO_VERIFICATION_REACHED` on its dependents | derived |
| C4 the same failure signature (check + failing `a` operand) from different stages | correlation `SHARED_FAILURE_INPUT`, with score, supporting and contradicting results | inferred |
| C5 PASS of the same check and design from different tools | correlation `AGREES`, listing what the runs share | derived |
| C6 the same check, PASS at one design digest and FAIL at another, across campaigns | `REGRESSION_CANDIDATE` (PASS first) or `FIX_CANDIDATE`, listing what differs | inferred |

Nothing infers causation. C4 says one failing operand shows up in two tools, not that one defect causes both. C6 says where to look (commit, RTL bytes or parameters, configuration, tool versions), not why. C5 says what is shared: Verilator and Icarus run the same `tb_alu.sv` and its golden model, so their agreement does not independently confirm that golden.

On the real bug-injected campaign, C4 linked the cocotb `corner_vectors` failure and the formal counterexample through `a = deadbeef`; the formal operand was read from `cex.vcd`.
