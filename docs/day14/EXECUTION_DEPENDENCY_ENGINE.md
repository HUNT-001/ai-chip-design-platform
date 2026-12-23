# Execution dependencies

Dependencies are `requires` lists between stages, validated as a DAG before anything is stored (`spec.find_cycle` returns the cycle as a path, for example `vl-build -> vl-sim -> vl-build`). The scheduler runs a stage only when every prerequisite reached PASS; if one fails or errors, the dependents are recorded as `blocked` without running.

What a failed build means is kept separate from what a failed check means: the results downstream of a failed build are NOT_RUN, and the assessment adds a `NO_VERIFICATION_REACHED` note naming the build, because the design was never checked there (`test_s13_*`).

A stage that consumes a build (`verilator_run`, `icarus_run`, `cocotb_test`) must name exactly one build of the right kind; the runner refuses to start it otherwise.
