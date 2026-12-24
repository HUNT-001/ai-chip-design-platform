# Coverage and evidence ingestion security

- Coverage files are read only from an execution's own work directory, at the path the sealed record lists, and only if the bytes hash to the recorded sha256.
- The parser accepts one line format (`C '<k\x02v\x01...>' <count>`), a fixed header, integer counts; anything else raises and the file is not used (MALFORMED).
- Paths inside coverage points are never opened; they are matched against repository paths the records already list.
- The readiness API accepts no coverage data and no file paths except the three `phase18/*.json` inputs, matched by regex. Waiver, requirement and gap ids are matched by pattern; names by the platform's name pattern.
- The mutation runner writes only under its output directory and refuses one inside the checkout; each mutant runs in its own copy.
- No external coverage file format (UCDB, XML from commercial tools) is accepted: there is no adapter for one, so nothing outside Verilator's file can enter.
