# EDA tool execution security

**This is process hygiene, not a sandbox.** Tools run as the calling user and can read the file system and use the network. Untrusted projects should not be run here without a container or VM around the runner.

| Requirement (brief) | Status | Test |
|---|---|---|
| 1 safe subprocess, argument separation | argv lists, no shell anywhere in the runner | (by construction; `expand_command` only resolves `{python}` and `{repo}/path`) |
| 2 validate paths and working directories | repo paths relative, normalised, no `..`, no leading `-`, resolved inside the repo (symlinks too); artifacts via `resolve_inside`; one fresh work dir per execution | `test_spec_refuses_option_and_path_injection`, `test_symlink_source_out_of_repo_is_refused` |
| 3 timeouts | per stage; Day 13 kills the whole process group | `test_timeout_kills_the_whole_process_group`, real hang fixture |
| 4 resource limits | RLIMIT_CPU, RLIMIT_AS, RLIMIT_FSIZE on POSIX; recorded as applied or not | `test_interrupted_and_resource_limit` |
| 5 environment | allow-list (PATH, locale, TZ, tool roots); tokens and credentials not passed; reproduction replays the same names | `safe_env`; cocotb reproduction |
| 6 uncontrolled artifact writes | outputs are only what the kind names; logs are bounded by RLIMIT_FSIZE and no longer held in memory; writes outside the work dir are **not** prevented | |
| 7 sensitive directories | not restricted (no sandbox) | |
| 8 audit records | sealed record per execution, including refusals; campaign audit log (Day 14) | |
| 9 untrusted projects | FuseSoC cores are resolved with isolation but `.core` hooks are refused, not run | `test_fusesoc_refuses_what_stages_cannot_pass_on` |
| 10 limitations | this page | |

Windows: no rlimits, no process groups; timeouts kill only the direct child there.
