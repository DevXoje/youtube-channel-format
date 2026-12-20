"""Channel repo reader: `channel.yaml` plus one `videos/<video-id>/` per video.

See `docs/spec-v1.md`. Each video folder holds `video.yaml` (current phase,
state, deliverables per phase, asset IDs), the deliverable files themselves
and, optionally, `approvals.yaml`. This module only checks the shape of the
files; phase rules and checks belong to the phase contract.
"""

import errno
import os
import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Annotated, Final, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    StringConstraints,
    ValidationError,
    model_validator,
)

from channel_format.files import FileRuleError, find_exact
from channel_format.ids import ID_PATTERN, PREFIX_MAX_LENGTH, PREFIX_PATTERN
from channel_format.yaml_subset import YamlValue, parse_yaml

CHANNEL_FILE: Final = "channel.yaml"
VIDEOS_DIR: Final = "videos"
VIDEO_FILE: Final = "video.yaml"
APPROVALS_FILE: Final = "approvals.yaml"

FORMAT_VERSION: Final = 1
"""The only `format` of `channel.yaml` this reader understands."""

READ_ERRORS: Final = (OSError, UnicodeDecodeError, ValidationError, ValueError)
"""Expected failures while reading one file; its entity is skipped."""

_ID_RE: Final = re.compile(ID_PATTERN)
_NAME_PATTERN: Final = r"^[a-z][a-z0-9_]*$"

type _Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
type _Prefix = Annotated[
    str,
    StringConstraints(pattern=PREFIX_PATTERN, max_length=PREFIX_MAX_LENGTH),
]
type _Id = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
type AssetId = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
"""A stable asset library ID; channel repos never reference asset paths."""
REASON_MAX_LENGTH: Final = 500
"""Longest owner reason of a rejection, in characters (#28)."""

_CONTROL: Final = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _no_control(value: str) -> str:
    """Keep newline and tab; refuse other control characters (ANSI escapes)."""
    if _CONTROL.search(value):
        raise ValueError("control characters are not allowed")
    return value


type _Reason = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=REASON_MAX_LENGTH
    ),
    AfterValidator(_no_control),
]
type _Name = Annotated[str, StringConstraints(pattern=_NAME_PATTERN)]
type _Commit = Annotated[
    str, StringConstraints(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")
]
type ThresholdValue = bool | int | float | str | tuple[str, ...]
type MediaMode = Literal["manual", "tool"]
"""How media checks run: `manual` (signed owner verdict) or `tool` (disabled)."""


@dataclass(frozen=True, slots=True)
class ReadIssue:
    """A file that could not be read; `where` is repo-relative."""

    where: str
    reason: str


def describe(error: Exception) -> str:
    """A short, value-free reason for a read failure."""
    if isinstance(error, ValidationError):
        first = error.errors(include_url=False, include_input=False)[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"{where}: {first['msg']}" if where else first["msg"]
    if isinstance(error, UnicodeDecodeError):
        return "not valid UTF-8"
    if isinstance(error, OSError):
        return error.strerror or type(error).__name__
    return str(error) or type(error).__name__


class UnsupportedFormatError(ValueError):
    """`channel.yaml` declares a `format` this reader does not understand."""


class Phase(StrEnum):
    """The 13 phases of a video, in order."""

    TOPIC_SELECTION = "topic_selection"
    RESEARCH = "research"
    SCRIPT = "script"
    SCRIPT_REVIEW = "script_review"
    STORYBOARD = "storyboard"
    MEDIA = "media"
    NARRATION = "narration"
    ANIMATION = "animation"
    EXPORT = "export"
    POST_PRODUCTION = "post_production"
    MARKETING = "marketing"
    PUBLICATION = "publication"
    POST_PUBLICATION = "post_publication"


PHASES: Final = tuple(Phase)


class VideoState(StrEnum):
    """The state of a video's current phase."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    CHECKS_FAILING = "checks_failing"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"


class Decision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


def _inside_folder(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or "\\" in value
        or path.is_absolute()
        or any(part in ("..", "") for part in value.split("/"))
    ):
        raise ValueError("must be a relative path inside the video folder")
    return value


type _DeliverablePath = Annotated[str, AfterValidator(_inside_folder)]


ContractVersion = Literal[3, 4, 5]
"""Phase contract versions a channel can declare in `channel.yaml` (ADR-0005)."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Channel(_Strict):
    """`channel.yaml`: format, identity, brand asset IDs and check thresholds.

    Thresholds are grouped by phase; their names and meaning are defined by the
    phase contract. There are no defaults here: a missing value is a
    check failure there.
    """

    format: Literal[1]
    prefix: _Prefix
    id: _Id
    name: _Text
    brand: dict[_Name, AssetId] = {}
    thresholds: dict[Phase, dict[_Name, ThresholdValue]] = {}
    media_checks: MediaMode | None = None
    contract: ContractVersion = 3
    """Phase contract the channel opts in to; absent means 3 (ADR-0005)."""


MEDIA_CHECKS: Final[dict[Phase, tuple[str, ...]]] = {
    Phase.NARRATION: ("duration_in_range", "no_long_silences"),
    Phase.ANIMATION: ("synced_to_narration",),
    Phase.EXPORT: ("resolution", "codec", "duration_in_range"),
    Phase.POST_PRODUCTION: ("audio_levels",),
}
"""Checks that read media files; their mode comes from `media_checks` (ADR-0003)."""

MEDIA_FOLDERS: Final[dict[Phase, str]] = {
    Phase.ANIMATION: "renders",
    Phase.EXPORT: "export",
}
"""The folder every approval of these phases binds, listed or not (#48); each
listed deliverable of the phase lives below it."""


class ManualCheck(_Strict):
    """The owner's verdict on one media check, signed with the approval."""

    verdict: Literal["pass", "fail"]
    note: _Text | None = None


class Approval(_Strict):
    """One record of `approvals.yaml`, bound to the approved deliverable commit.

    `checks` holds the owner's verdicts on the phase's media checks; they count
    only as part of a signed, in-force approval (ADR-0003). `reason` is the
    owner's reason for a rejection, signed with it (#28). Rejections written
    before it existed are read without one and reported, never given one.
    """

    phase: Phase
    decision: Decision
    approver: _Text
    commit: _Commit
    at: AwareDatetime
    return_to: Phase | None = None
    checks: dict[_Name, ManualCheck] = {}
    reason: _Reason | None = None

    @model_validator(mode="after")
    def _return_to_only_on_rejection(self) -> Self:
        if self.decision is Decision.REJECTED and self.return_to is None:
            raise ValueError("a rejection needs return_to")
        if self.decision is Decision.APPROVED and self.return_to is not None:
            raise ValueError("only a rejection has return_to")
        if self.decision is Decision.APPROVED and self.reason is not None:
            raise ValueError("only a rejection has reason")
        if self.checks and self.decision is not Decision.APPROVED:
            raise ValueError("only an approval has checks")
        allowed = MEDIA_CHECKS.get(self.phase, ())
        unknown = sorted(set(self.checks) - set(allowed))
        if unknown:
            raise ValueError(
                f"not media checks of {self.phase.value}: {', '.join(unknown)}"
            )
        return self

    def __hash__(self) -> int:
        # Every field, verdicts included, is the record's identity: history
        # splitting counts a record only if a trusted commit introduced it whole.
        return hash(
            (
                self.phase,
                self.decision,
                self.approver,
                self.commit,
                self.at,
                self.return_to,
                tuple(sorted(self.checks.items())),
                self.reason,
            )
        )


class ApprovalsFile(_Strict):
    """The whole `approvals.yaml` file."""

    format: Literal[1]
    records: tuple[Approval, ...] = ()


class _VideoFile(_Strict):
    format: Literal[1]
    id: _Id
    title: _Text
    phase: Phase
    state: VideoState
    deliverables: dict[Phase, tuple[_DeliverablePath, ...]] = {}
    assets: tuple[AssetId, ...] = ()


@dataclass(frozen=True, slots=True)
class Video:
    id: str
    title: str
    phase: Phase
    state: VideoState
    deliverables: dict[Phase, tuple[str, ...]]
    assets: tuple[str, ...]
    approvals: tuple[Approval, ...]


@dataclass(slots=True)
class ChannelRepo:
    """A read channel repo; unreadable files become `issues`, never exceptions."""

    channel: Channel | None = None
    videos: list[Video] = field(default_factory=lambda: [])
    issues: list[ReadIssue] = field(default_factory=lambda: [])


def _channel_path(root: Path) -> Path:
    """`channel.yaml` as a regular file with exactly that name: verify reads
    `contract` from Git history at this exact path, so a symlink or a case
    variant is refused (ADR-0005)."""
    path = find_exact(root, CHANNEL_FILE)
    if path is None:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT))
    return path


def load_channel_repo(root: Path) -> ChannelRepo:
    """Read a local clone of a channel repo. Paths in issues are repo-relative."""
    repo = ChannelRepo()
    try:
        repo.channel = _read_channel(_channel_path(root))
    except UnsupportedFormatError as error:
        # Another format may lay videos out differently: read nothing more.
        repo.issues.append(ReadIssue(CHANNEL_FILE, describe(error)))
        return repo
    except READ_ERRORS as error:
        repo.issues.append(ReadIssue(CHANNEL_FILE, describe(error)))
    videos = root / VIDEOS_DIR
    if not videos.is_dir():
        return repo
    try:
        entries = sorted(videos.iterdir())
    except OSError as error:
        repo.issues.append(ReadIssue(VIDEOS_DIR, describe(error)))
        return repo
    for folder in entries:
        where = f"{VIDEOS_DIR}/{folder.name}"
        if folder.name.startswith("."):
            continue
        if not folder.is_dir():
            repo.issues.append(ReadIssue(where, "not a folder"))
        elif not _ID_RE.match(folder.name):
            repo.issues.append(ReadIssue(where, "invalid video id"))
        else:
            _load_video(folder, where, repo)
    return repo


def _read_channel(path: Path) -> Channel:
    return Channel.model_validate(_read_versioned(path))


def _read_versioned(path: Path) -> dict[str, YamlValue]:
    """Read a format file; another declared `format` raises, never guessed."""
    data = _read_yaml(path)
    version = data.get("format")
    is_number = isinstance(version, int | float) and not isinstance(version, bool)
    if is_number and version != FORMAT_VERSION:
        raise UnsupportedFormatError(f"unsupported format version: {version}")
    return data


def _load_video(folder: Path, where: str, repo: ChannelRepo) -> None:
    video_where = f"{where}/{VIDEO_FILE}"
    try:
        video = _VideoFile.model_validate(_read_versioned(folder / VIDEO_FILE))
        if video.id != folder.name:
            raise ValueError("id does not match the folder name")
        _check_deliverables(folder, video)
    except READ_ERRORS as error:
        repo.issues.append(ReadIssue(video_where, describe(error)))
        return
    approvals: tuple[Approval, ...] = ()
    approvals_path = folder / APPROVALS_FILE
    if approvals_path.exists():
        try:
            data = _read_versioned(approvals_path)
            approvals = ApprovalsFile.model_validate(data).records
        except READ_ERRORS as error:
            repo.issues.append(ReadIssue(f"{where}/{APPROVALS_FILE}", describe(error)))
            return
        for index, record in enumerate(approvals):
            if record.decision is Decision.REJECTED and record.reason is None:
                repo.issues.append(
                    ReadIssue(
                        f"{where}/{APPROVALS_FILE}",
                        f"records.{index}: a rejection needs reason",
                    )
                )
    repo.videos.append(
        Video(
            id=video.id,
            title=video.title,
            phase=video.phase,
            state=video.state,
            deliverables=dict(video.deliverables),
            assets=video.assets,
            approvals=approvals,
        )
    )


def _check_deliverables(folder: Path, video: _VideoFile) -> None:
    """Every listed deliverable is an exact, regular file inside the folder,
    the same rule the checks read by and verify binds by (`files`); one of
    animation or export lives below its bound folder (`MEDIA_FOLDERS`)."""
    real_folder = folder.resolve()
    for phase, paths in video.deliverables.items():
        media = MEDIA_FOLDERS.get(phase)
        for name in paths:
            parts = PurePosixPath(name).parts
            if media and (len(parts) < 2 or parts[0] != media):
                raise ValueError(f"deliverable {name} is outside {media}/")
            if not (folder / name).resolve().is_relative_to(real_folder):
                raise ValueError(f"deliverable not found: {name}")
            try:
                found = find_exact(folder, name)
            except FileRuleError as error:
                raise ValueError(f"deliverable {error}") from error
            if found is None:
                raise ValueError(f"deliverable not found: {name}")


def _read_yaml(path: Path) -> dict[str, YamlValue]:
    return parse_yaml(path.read_text(encoding="utf-8"))
