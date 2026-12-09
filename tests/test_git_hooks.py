"""The versioned hooks enforce the branch policy documented in AGENTS.md."""

import os
import subprocess
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / ".githooks"
# Hooks run with GIT_DIR and friends set; isolate the scratch repositories.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, env=ENV, check=True, capture_output=True)


def _repo(tmp_path: Path, branch: str) -> Path:
    _git(tmp_path, "init", "-q", "-b", branch)
    return tmp_path


def _run(hook: str, repo: Path, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(HOOKS / hook)],
        cwd=repo,
        env=ENV,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def test_pre_commit_blocks_develop(tmp_path: Path) -> None:
    result = _run("pre-commit", _repo(tmp_path, "develop"))
    assert result.returncode == 1
    assert result.stderr == (
        "pre-commit: direct commits to develop are blocked; use a feature branch.\n"
    )


def test_pre_commit_blocks_main(tmp_path: Path) -> None:
    result = _run("pre-commit", _repo(tmp_path, "main"))
    assert result.returncode == 1
    assert "direct commits to main are blocked" in result.stderr


def test_pre_commit_allows_feature_branch(tmp_path: Path) -> None:
    result = _run("pre-commit", _repo(tmp_path, "chore/2-scaffold"))
    assert result.returncode == 0, result.stderr


def test_pre_push_blocks_protected_destinations(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "chore/x")
    sha = "1" * 40
    for target in ("develop", "main"):
        line = f"refs/heads/chore/x {sha} refs/heads/{target} {sha}\n"
        result = _run("pre-push", repo, line)
        assert result.returncode == 1
        assert result.stderr == (
            f"pre-push: direct updates to refs/heads/{target} are blocked;"
            " use a pull request.\n"
        )
