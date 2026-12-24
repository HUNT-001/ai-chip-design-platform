# Patch execution security policy

1. A candidate is only ever applied inside a worktree created for one experiment or validation, at the failing revision, on a local branch that is deleted afterwards.
2. Before applying: Day 7 `check_diff` and Day 16 `static_check` on the stored bytes, and the diff digest against the candidate record.
3. Only design sources named in the request may change. Tests, testbenches, harnesses, scripts, build files and CI definitions may not.
4. Removing or weakening an assertion, and adding synthesis or lint escapes, rejects the candidate.
5. Tool runs go through the Day 14 runner with its environment allow-list, resource limits and timeouts. No generated script is executed.
6. Every subprocess gets an argument list; nothing goes through a shell.
7. Repository hooks never run.
8. Refs and the main worktree are compared before and after every run; a difference stops the run with an error.
9. Raw evidence, failed and inconclusive results are kept: case files, campaign directories and candidate directories are never deleted by the loop, and a candidate directory is never overwritten (the same diff on the same revision is the same candidate).
10. Running a validation and approving a candidate need a named engineer. Nothing is pushed, merged, tagged or released.
