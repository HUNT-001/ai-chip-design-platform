"""Does a repository's own git configuration run commands?

    problems = commands_in_config(repo)     # ["core.fsmonitor", "filter.evil.clean", ...]

A repository's ``.git/config`` (and any file it includes, and the worktree config) can
name commands that git runs by itself: ``core.fsmonitor`` on every ``git status``, a
``filter.<x>.clean`` driver whenever a changed file is examined, ``diff.<x>.textconv`` and
``diff.external`` on a diff, a pager, an editor, a credential helper.  Overriding the known
keys with ``-c`` is not enough, because a filter or diff driver's name is chosen by the
repository.  So the service reads that configuration (``git config --list``, which runs
none of it) and refuses to run git in a repository that names a command there.

Only the repository's own scopes (``local``, ``worktree``) are checked.  The global and
system configuration belong to whoever runs the service.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import List

RUNS_A_COMMAND = re.compile(
    r"^(core\.(fsmonitor|pager|editor|sshcommand|askpass|gitproxy|hookspath)"
    r"|diff\.external|diff\.[^=]+\.(command|textconv)|filter\.[^=]+\.(clean|smudge|process)"
    r"|merge\.[^=]+\.driver|gpg\.(?:[^=.]+\.)?program|credential\.(?:[^=]+\.)?helper|sequence\.editor"
    r"|uploadpack\.packobjectshook|remote\.[^=]+\.(uploadpack|receivepack))$", re.I)
# values that name no command: the built-in fsmonitor, or hooks pointed at nothing
HARMLESS = {"core.fsmonitor": {"true", "false", "yes", "no", "on", "off", "1", "0", ""},
            "core.hookspath": {"/dev/null"}}


def commands_in_config(repo: Path) -> List[str]:
    """The keys in ``repo``'s own git configuration that make git run a command."""
    try:
        p = subprocess.run(["git", "-C", str(repo), "config", "--list", "--show-scope", "--includes"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"(git config could not be read: {exc})"]
    if p.returncode != 0:        # unreadable is not the same as clean: refuse (an old git has no --show-scope)
        return [f"(git config could not be read: {p.stderr.strip()[-200:]})"]
    out = []
    for line in p.stdout.splitlines():
        scope, _, kv = line.partition("\t")
        if scope not in ("local", "worktree"):
            continue
        key, _, value = kv.partition("=")
        if RUNS_A_COMMAND.match(key) and value.strip().lower() not in HARMLESS.get(key.lower(), set()):
            out.append(key)
    return sorted(set(out))
