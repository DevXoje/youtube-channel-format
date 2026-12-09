"""Channel repo layout: channel.yaml, videos/<id>/video.yaml and approvals.yaml."""

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from channel_format import (
    PHASES,
    Decision,
    Phase,
    ReadIssue,
    VideoState,
    load_channel_repo,
)

EXAMPLE_REPO = Path(__file__).resolve().parent / "fixtures" / "channel-repo"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    target = tmp_path / "math-shorts"
    shutil.copytree(EXAMPLE_REPO, target)
    return target


def test_example_repo_is_valid() -> None:
    loaded = load_channel_repo(EXAMPLE_REPO)

    assert loaded.issues == []
    channel = loaded.channel
    assert channel is not None
    assert channel.format == 1
    assert channel.prefix == "math"
    assert channel.id == "math-shorts"
    assert channel.name == "Math Shorts"
    assert channel.brand["logo"] == "brand-logo-main"
    assert channel.thresholds[Phase.RESEARCH] == {"min_sources": 3}
    assert channel.thresholds[Phase.EXPORT]["codec"] == "h264"

    assert [video.id for video in loaded.videos] == [
        "counting-infinity",
        "why-primes-matter",
    ]
    primes = loaded.videos[1]
    assert primes.phase is Phase.SCRIPT_REVIEW
    assert primes.state is VideoState.AWAITING_APPROVAL
    assert primes.deliverables[Phase.SCRIPT] == ("script.md",)
    assert primes.assets == ("brand-logo-main", "diagram-prime-sieve")
    (approval,) = primes.approvals
    assert approval.phase is Phase.TOPIC_SELECTION
    assert approval.decision is Decision.APPROVED
    assert approval.commit == "3f1c2a9d4b5e6f708192a3b4c5d6e7f809a1b2c3"
    assert approval.at == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    assert approval.return_to is None

    rejected = loaded.videos[0].approvals[0]
    assert rejected.decision is Decision.REJECTED
    assert rejected.return_to is Phase.TOPIC_SELECTION


def test_phases_are_the_thirteen_of_the_epic_in_order() -> None:
    assert [phase.value for phase in PHASES] == [
        "topic_selection",
        "research",
        "script",
        "script_review",
        "storyboard",
        "media",
        "narration",
        "animation",
        "export",
        "post_production",
        "marketing",
        "publication",
        "post_publication",
    ]
    assert [state.value for state in VideoState] == [
        "pending",
        "in_progress",
        "checks_failing",
        "awaiting_approval",
        "approved",
        "rejected",
    ]


def test_missing_approvals_file_means_no_records(repo: Path) -> None:
    (repo / "videos/why-primes-matter/approvals.yaml").unlink()

    loaded = load_channel_repo(repo)

    assert loaded.issues == []
    assert loaded.videos[1].approvals == ()


def test_missing_channel_file_is_an_issue_not_a_crash(repo: Path) -> None:
    (repo / "channel.yaml").unlink()

    loaded = load_channel_repo(repo)

    assert loaded.channel is None
    assert loaded.issues == [ReadIssue("channel.yaml", "No such file or directory")]
    assert len(loaded.videos) == 2


def _set(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("format: 1\n", "", "format: Field required"),
        ("format: 1", "format: one", "format: Input should be 1"),
        ("prefix: math\n", "", "prefix: Field required"),
        ("prefix: math", "prefix: Math", "prefix: String should match pattern"),
        ("prefix: math", "prefix: ma-th", "prefix: String should match pattern"),
        ("prefix: math", "prefix: ma.th", "prefix: String should match pattern"),
        ("prefix: math", "prefix: abcdefghi", "prefix: String should have"),
        ("id: math-shorts", "id: math shorts", "id: String should match pattern"),
        ("name: Math Shorts\n", "", "name: Field required"),
        ("  research:\n", "  researching:\n", "thresholds.researching.[key]: Input"),
        ("min_sources: 3", "min_sources:", "thresholds.research.min_sources"),
        ("  logo: brand-logo-main", "  logo: assets/logo.png", "brand.logo: String"),
        ("codec: h264", "codec: h264\n    extra:\n      x: 1", "thresholds.export"),
    ],
)
def test_invalid_channel_file_is_an_issue(
    repo: Path, old: str, new: str, reason: str
) -> None:
    _set(repo / "channel.yaml", old, new)

    loaded = load_channel_repo(repo)

    assert loaded.channel is None
    (issue,) = loaded.issues
    assert issue.where == "channel.yaml"
    assert issue.reason.startswith(reason), issue.reason
    assert len(loaded.videos) == 2


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("phase: script_review", "phase: editing", "phase: Input should be"),
        ("state: awaiting_approval", "state: done", "state: Input should be"),
        ("id: why-primes-matter", "id: other", "id does not match the folder name"),
        ("    - script.md", "    - ../script.md", "deliverables.script.0: Value"),
        ("    - script.md", "    - /etc/passwd", "deliverables.script.0: Value"),
        ("    - script.md", "    - missing.md", "deliverable not found: missing.md"),
        ("  - diagram-prime-sieve", "  - media/x.png", "assets.1: String should"),
        ("title: Why prime numbers matter\n", "", "title: Field required"),
    ],
)
def test_invalid_video_file_skips_only_that_video(
    repo: Path, old: str, new: str, reason: str
) -> None:
    _set(repo / "videos/why-primes-matter/video.yaml", old, new)

    loaded = load_channel_repo(repo)

    assert [video.id for video in loaded.videos] == ["counting-infinity"]
    (issue,) = loaded.issues
    assert issue.where == "videos/why-primes-matter/video.yaml"
    assert issue.reason.startswith(reason), issue.reason
    assert loaded.channel is not None


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("decision: approved", "decision: maybe", "records.0.decision: Input"),
        ("commit: 3f1c2a9d", "commit: zz1c2a9d", "records.0.commit: String"),
        ('at: "2026-12-01T10:00:00Z"', 'at: "2026-12-01T10:00:00"', "records.0.at"),
        ("    approver: owner@example.test\n", "", "records.0.approver: Field"),
        (
            "    decision: approved",
            "    decision: rejected",
            "records.0: Value error, a rejection needs return_to",
        ),
        (
            "    decision: approved",
            "    decision: approved\n    return_to: research",
            "records.0: Value error, only a rejection has return_to",
        ),
    ],
)
def test_invalid_approvals_file_skips_only_that_video(
    repo: Path, old: str, new: str, reason: str
) -> None:
    _set(repo / "videos/why-primes-matter/approvals.yaml", old, new)

    loaded = load_channel_repo(repo)

    assert [video.id for video in loaded.videos] == ["counting-infinity"]
    (issue,) = loaded.issues
    assert issue.where == "videos/why-primes-matter/approvals.yaml"
    assert issue.reason.startswith(reason), issue.reason


def test_bad_video_folders_are_issues(repo: Path) -> None:
    (repo / "videos/no-video-file").mkdir()
    (repo / "videos/bad name").mkdir()
    (repo / "videos/stray.md").write_text("x", encoding="utf-8")
    (repo / "videos/.hidden").mkdir()

    loaded = load_channel_repo(repo)

    assert len(loaded.videos) == 2
    assert loaded.issues == [
        ReadIssue("videos/bad name", "invalid video id"),
        ReadIssue("videos/no-video-file/video.yaml", "No such file or directory"),
        ReadIssue("videos/stray.md", "not a folder"),
    ]


def test_deliverable_symlink_outside_the_video_folder_is_refused(
    repo: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "secret.md"
    outside.write_text("x", encoding="utf-8")
    script = repo / "videos/why-primes-matter/script.md"
    script.unlink()
    script.symlink_to(outside)

    loaded = load_channel_repo(repo)

    (issue,) = loaded.issues
    assert issue == ReadIssue(
        "videos/why-primes-matter/video.yaml",
        "deliverable not found: script.md",
    )


def test_missing_videos_folder_is_empty(repo: Path) -> None:
    shutil.rmtree(repo / "videos")

    loaded = load_channel_repo(repo)

    assert loaded.videos == []
    assert loaded.issues == []


@pytest.mark.parametrize("version", ["2", "0", "1.5"])
def test_unsupported_format_is_reported_and_nothing_is_guessed(
    repo: Path, version: str
) -> None:
    _set(repo / "channel.yaml", "format: 1", f"format: {version}")

    loaded = load_channel_repo(repo)

    assert loaded.channel is None
    assert loaded.videos == []
    assert loaded.issues == [
        ReadIssue("channel.yaml", f"unsupported format version: {version}")
    ]


def test_longest_prefix_is_accepted(repo: Path) -> None:
    _set(repo / "channel.yaml", "prefix: math", "prefix: abcdefgh")

    loaded = load_channel_repo(repo)

    assert loaded.issues == []
    assert loaded.channel is not None
    assert loaded.channel.prefix == "abcdefgh"


@pytest.mark.parametrize("name", ["video.yaml", "approvals.yaml"])
@pytest.mark.parametrize("version", ["2", "0", "1.5"])
def test_unsupported_video_file_format_skips_only_that_video(
    repo: Path, name: str, version: str
) -> None:
    _set(repo / f"videos/why-primes-matter/{name}", "format: 1", f"format: {version}")

    loaded = load_channel_repo(repo)

    assert [video.id for video in loaded.videos] == ["counting-infinity"]
    assert loaded.issues == [
        ReadIssue(
            f"videos/why-primes-matter/{name}",
            f"unsupported format version: {version}",
        )
    ]


@pytest.mark.parametrize("name", ["video.yaml", "approvals.yaml"])
def test_missing_video_file_format_is_an_issue(repo: Path, name: str) -> None:
    _set(repo / f"videos/why-primes-matter/{name}", "format: 1\n", "")

    loaded = load_channel_repo(repo)

    assert [video.id for video in loaded.videos] == ["counting-infinity"]
    (issue,) = loaded.issues
    assert issue == ReadIssue(
        f"videos/why-primes-matter/{name}", "format: Field required"
    )
