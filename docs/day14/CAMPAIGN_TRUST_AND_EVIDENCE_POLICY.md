# Campaign trust and evidence policy

1. A verdict comes from a tool's own output, read from a file whose hash matches the record. An exit status alone is never a verdict, and a disagreement between the two is INVALID.
2. A result whose record is INVALID never counts toward an objective.
3. A missing tool is NOT_RUN, never a pass. A blocked stage is NOT_RUN, never a fail.
4. A bounded check is bounded: it can meet `any_strength`, never `exhaustive`.
5. A conflict is never resolved by choosing a side.
6. Agreement between runs that share RTL, a testbench or a golden is not independent confirmation; the correlation lists what they share.
7. Per-execution VERIFIED keeps its Day 3/12 meaning and needs reproduction and an independent different-program check; the campaign adds neither by itself.
8. No campaign state says the design is correct.
9. `analysis.json` and `vspec.json` are tied to the audit log by sha256; an edit makes them unreadable (`test_tampered_analysis_and_spec_are_refused`). A changed output file after the run makes the campaign INVALID on re-analysis (`test_s07_*`).
