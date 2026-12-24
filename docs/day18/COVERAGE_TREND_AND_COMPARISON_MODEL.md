# Coverage trend and comparison model

A trend is a sequence of assessments of one design, each with its own observations. Observations of different file revisions never merge: the file sha256 is part of the observation identity, so a new revision starts a new observation and the old one turns STALE. Comparisons follow COVERAGE_REGRESSION_DETECTION.md. Differences caused by a tool change land in NOT_COMPARABLE because the tool version is part of the identity; instrumentation changes change the stage configuration and so the record's config (evidence under another configuration is STALE_CONFIG).

What is not built: a stored time series or chart. Assessments are files (and graph nodes); the API op `readiness_compare` compares two.
