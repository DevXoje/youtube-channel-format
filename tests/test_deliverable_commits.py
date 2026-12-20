"""`deliverable_commits` is the public binding `verify_approvals` uses (#44)."""

import inspect
from pathlib import Path

import pytest
from tests.gitkeys import git
from tests.test_exact_files import STORYBOARD_FILES, VIDEO, World
from tests.test_format_checks import write
from tests.test_storyboard_v4 import BOARD

from channel_format import verify
from channel_format.repo import Phase, load_channel_repo
from channel_format.verify import deliverable_commits, verify_approvals


def test_signature_is_public() -> None:
    assert "deliverable_commits" in verify.__all__
    assert not hasattr(verify, "_deliverable_commits")
    params = inspect.signature(deliverable_commits).parameters
    assert list(params) == ["clone", "repo", "video", "approved"]
    assert params["approved"].default == ()


def _bind(
    world: World, approved: tuple[Phase, ...] = ()
) -> tuple[dict[Phase, str], list[str]]:
    repo = load_channel_repo(world.clone)
    video = next(v for v in repo.videos if v.id == VIDEO)
    return deliverable_commits(world.clone, repo, video, approved)


def _last(world: World, *names: str) -> str:
    paths = [f"videos/{VIDEO}/{n}" for n in names]
    return git(world.clone, "log", "-1", "--format=%H", "HEAD", "--", *paths).strip()


@pytest.mark.parametrize("contract", [3, 4])
def test_same_commits_as_verify_on_v3_and_v4(tmp_path: Path, contract: int) -> None:
    world = World(tmp_path)
    if contract == 4:
        world.contract_4()
        write(world.folder, dict(STORYBOARD_FILES))
    else:
        write(world.folder, {"storyboard.md": BOARD})
    world.approve("storyboard")
    world.edit("storyboard.md")
    commits, problems = _bind(world, (Phase.STORYBOARD,))
    assert problems == []
    names = ["script.md", "storyboard.md"]
    if contract == 4:
        names += ["storyboard.json", "images"]
    assert commits[Phase.STORYBOARD] == _last(world, *names)
    assert commits[Phase.SCRIPT] == _last(world, "script.md")
    # Without the approved phase only the listed deliverables bind.
    unlisted, _ = _bind(world)
    assert Phase.STORYBOARD not in unlisted


def test_same_problems_as_verify(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.contract_4()
    write(world.folder, dict(STORYBOARD_FILES))
    world.list_deliverables("storyboard", ["storyboard.md"])
    world.approve("storyboard")
    world.inject(f"videos/{VIDEO}/Storyboard.md", b"injected\n")
    commits, problems = _bind(world, (Phase.STORYBOARD,))
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.STORYBOARD not in commits
    assert problems == verdict.problems != []


def test_without_git_binds_nothing(tmp_path: Path) -> None:
    world = World(tmp_path)
    (world.clone / ".git").rename(tmp_path / "git")
    assert _bind(world) == ({}, [])
