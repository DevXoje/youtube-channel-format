"""Git subprocesses for channel repos: no user/system config, no prompts.

Nothing here reads the caller's Git configuration or inherited `GIT_*`
variables, so a host `~/.gitconfig` or hook environment never changes the
outcome of a signature check.
"""

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

TIMEOUT_SECONDS: Final = 30


class GitError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class GitRun:
    returncode: int
    stdout: str
    stderr: str


def base_env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "HOME": "/nonexistent",
        "LC_ALL": "C",
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "GIT_NO_LAZY_FETCH": "1",
    }


def run_git(
    repo: Path,
    *args: str,
    config: Sequence[str] = (),
    timeout: float = TIMEOUT_SECONDS,
    errors: str = "strict",
) -> GitRun:
    """Run git in `repo`; never raises for a non-zero exit, only for no process.

    `errors` decodes the output (`surrogateescape` keeps file names that are
    not UTF-8 instead of failing)."""
    command = [
        "git",
        *("-c", f"safe.directory={repo}"),
        *("-c", "core.fsmonitor=false"),
        *("-c", "log.showSignature=false"),
        *(item for setting in config for item in ("-c", setting)),
        *("-C", str(repo), "--no-pager", *args),
    ]
    try:
        done = subprocess.run(
            command,
            env=base_env(),
            capture_output=True,
            text=True,
            errors=errors,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitError(f"git {args[0]} failed: {type(error).__name__}") from error
    return GitRun(done.returncode, done.stdout, done.stderr)


def _last_line(text: str) -> str:
    return (text.strip().splitlines()[-1:] or ["no output"])[0]


def git_output(repo: Path, *args: str, errors: str = "strict") -> str:
    """Read-only git that must succeed; its stdout."""
    done = run_git(repo, *args, errors=errors)
    if done.returncode != 0:
        raise GitError(f"git {args[0]} failed: {_last_line(done.stderr)}")
    return done.stdout
