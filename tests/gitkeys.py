"""SSH signing keys and Git helpers for the signature tests (#6)."""

import os
import subprocess
from pathlib import Path

from channel_format.verify import PRINCIPAL

# Hooks and callers may set GIT_DIR and friends; never let them leak in.
_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def make_key(directory: Path, name: str) -> Path:
    """An ed25519 key pair `<name>` / `<name>.pub`; returns the private key."""
    directory.mkdir(parents=True, exist_ok=True)
    key = directory / name
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)],
        check=True,
        capture_output=True,
    )
    return key


def allowed_signers(path: Path, *keys: Path, principal: str = PRINCIPAL) -> Path:
    """An allowed-signers file with each key for `principal`."""
    lines = [
        f'{principal} namespaces="git" {key.with_suffix(".pub").read_text().strip()}'
        for key in keys
    ]
    path.write_text("\n".join(lines) + "\n")
    return path


def git(repo: Path, *args: str, when: str = "2026-12-01T09:00:00+00:00") -> str:
    env = {
        **_ENV,
        "GIT_AUTHOR_NAME": "Agent",
        "GIT_AUTHOR_EMAIL": "agent@example.invalid",
        "GIT_COMMITTER_NAME": "Agent",
        "GIT_COMMITTER_EMAIL": "agent@example.invalid",
        "GIT_AUTHOR_DATE": when,
        "GIT_COMMITTER_DATE": when,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout


def signed_commit(repo: Path, key: Path, message: str, *, when: str) -> str:
    """Commit everything staged, signed with `key`; returns the commit hash."""
    git(
        repo,
        *("-c", "gpg.format=ssh", "-c", f"user.signingkey={key}"),
        *("commit", "-q", "-S", "-m", message),
        when=when,
    )
    return git(repo, "rev-parse", "HEAD").strip()
