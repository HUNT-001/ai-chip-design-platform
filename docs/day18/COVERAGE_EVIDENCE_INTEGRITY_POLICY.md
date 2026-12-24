# Coverage evidence integrity policy

| Check | Finding | Effect |
|---|---|---|
| record lists no coverage.dat for a coverage-enabled run | MISSING_REPORT | no observation from that run |
| file absent or bytes differ from the record | MISSING_REPORT / HASH_MISMATCH | no observation; the artifact problem also fails G06 (evidence integrity) |
| file does not parse (truncated, wrong header, key without value) | MALFORMED | no observation, so the metric stays NOT_MEASURED |
| two runs produced identical bytes | DUPLICATE | counted once |
| a point's file was not read by the run or its build | REVISION_MISMATCH | point dropped |
| a module name its file does not declare | NO_MODULE_MAPPING | reported |
| a group with no points | INCOMPLETE_DENOMINATOR | observation not VALID |
| the module file changed since the run | STALE | kept, shown, not counted |

A metric nobody measured is UNKNOWN to the gates (G08 INCOMPLETE), never 0% and never 100%. Coverage values are only ever read from a hash-checked tool output; there is no API op or file that writes a coverage figure directly. Tested: scenarios S06 (missing), S07 (stale), S08 (malformed), S25 (tampered); `test_malformed_coverage_files_are_refused`.
