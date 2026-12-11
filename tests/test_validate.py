"""Conformance validator: `channel-format validate <repo>` against spec v1."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from channel_format import PHASES
from channel_format.cli import main
from channel_format.validate import validate_repo

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "template"
FIXTURE = ROOT / "tests" / "fixtures" / "channel-repo"
PRIMES = "videos/why-primes-matter"


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


@pytest.mark.parametrize("repo", [TEMPLATE, FIXTURE], ids=["template", "fixture"])
def test_template_and_fixture_pass(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert validate_repo(repo) == []
    code = main(["validate", str(repo)])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"valid": True, "problems": []}


def _missing_prompt(repo: Path) -> None:
    (repo / "prompts" / "export.md").unlink()


def _missing_rework(repo: Path) -> None:
    (repo / "prompts" / "rework.md").unlink()


def _bad_prefix(repo: Path) -> None:
    _replace(repo / "channel.yaml", "prefix: math", "prefix: toolongprefix")


def _bad_channel_format(repo: Path) -> None:
    _replace(repo / "channel.yaml", "format: 1", "format: 2")


def _missing_channel(repo: Path) -> None:
    (repo / "channel.yaml").unlink()


def _bad_video_id(repo: Path) -> None:
    (repo / "videos" / "bad.id").mkdir()


def _id_mismatch(repo: Path) -> None:
    _replace(repo / PRIMES / "video.yaml", "id: why-primes-matter", "id: other")


def _bad_video_schema(repo: Path) -> None:
    _replace(repo / PRIMES / "video.yaml", "phase: script_review", "phase: nope")


def _missing_video_format(repo: Path) -> None:
    _replace(repo / PRIMES / "video.yaml", "format: 1\n", "")


def _missing_deliverable(repo: Path) -> None:
    (repo / PRIMES / "script.md").unlink()


def _bad_approvals(repo: Path) -> None:
    _replace(repo / PRIMES / "approvals.yaml", "format: 1", "format: 3")


def _stray_file(repo: Path) -> None:
    (repo / "videos" / "notes.txt").write_text("x", encoding="utf-8")


BROKEN: dict[str, tuple[Callable[[Path], None], list[str]]] = {
    "missing phase prompt": (_missing_prompt, ["prompts/export.md"]),
    "missing rework prompt": (_missing_rework, ["prompts/rework.md"]),
    "bad prefix": (_bad_prefix, ["channel.yaml"]),
    "unsupported channel format": (_bad_channel_format, ["channel.yaml"]),
    "missing channel.yaml": (_missing_channel, ["channel.yaml"]),
    "invalid video id": (_bad_video_id, ["videos/bad.id"]),
    "id does not match folder": (_id_mismatch, [f"{PRIMES}/video.yaml"]),
    "bad video schema": (_bad_video_schema, [f"{PRIMES}/video.yaml"]),
    "missing video format": (_missing_video_format, [f"{PRIMES}/video.yaml"]),
    "missing deliverable": (_missing_deliverable, [f"{PRIMES}/video.yaml"]),
    "bad approvals format": (_bad_approvals, [f"{PRIMES}/approvals.yaml"]),
    "not a folder": (_stray_file, ["videos/notes.txt"]),
}


@pytest.mark.parametrize("name", list(BROKEN))
def test_broken_fixture_reports_problem_with_path(
    name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    breaker, paths = BROKEN[name]
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo)
    breaker(repo)
    problems = validate_repo(repo)
    assert [p.where for p in problems] == paths
    assert all(p.reason for p in problems)
    code = main(["validate", str(repo)])
    out = json.loads(capsys.readouterr().out)
    assert code == 1
    assert out["valid"] is False
    assert [p["where"] for p in out["problems"]] == paths


def test_every_problem_is_reported(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo)
    _bad_prefix(repo)
    _missing_prompt(repo)
    _missing_rework(repo)
    _id_mismatch(repo)
    _stray_file(repo)
    where = sorted(p.where for p in validate_repo(repo))
    assert where == sorted(
        [
            "channel.yaml",
            "prompts/export.md",
            "prompts/rework.md",
            f"{PRIMES}/video.yaml",
            "videos/notes.txt",
        ]
    )


def test_prompts_required_for_every_phase(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo)
    shutil.rmtree(repo / "prompts")
    where = [p.where for p in validate_repo(repo)]
    assert where == [f"prompts/{p.value}.md" for p in PHASES] + ["prompts/rework.md"]


def test_prompt_folder_is_not_a_file(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo)
    (repo / "prompts" / "media.md").unlink()
    (repo / "prompts" / "media.md").mkdir()
    assert [p.where for p in validate_repo(repo)] == ["prompts/media.md"]


def test_not_a_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["validate", str(tmp_path / "nope")])
    out = json.loads(capsys.readouterr().out)
    assert code == 1
    assert out == {
        "valid": False,
        "problems": [{"where": ".", "reason": "not a directory"}],
    }
