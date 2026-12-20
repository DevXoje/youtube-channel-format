"""Phase contract: deliverables, checks, gates and transitions per phase.

The contract is data: `CONTRACT` declares, for each of the 13 phases, its
deliverables, its automated checks with the `channel.yaml` thresholds they
read, and whether it needs human approval. `contract_document()` renders it
as the versioned, machine-readable document in `docs/contracts/`
(`docs/phase-contract.md`).

The format declares the checks and the channel owns their values: a threshold the
channel does not define is a failing check, never a default. The transition
functions are pure; they take the current status and return the next one or
raise `TransitionError`. Clients write approvals; agents never do.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Final

from channel_format.repo import (
    MEDIA_CHECKS,
    MEDIA_FOLDERS,
    PHASES,
    Channel,
    Phase,
    ThresholdValue,
    VideoState,
)
from channel_format.signing import active_approvals

__all__ = [
    "CONTRACT",
    "CONTRACT_VERSION",
    "POST_PUBLICATION_METRICS",
    "CheckResult",
    "CheckSpec",
    "MetricSpec",
    "PhaseSpec",
    "Status",
    "TransitionError",
    "active_approvals",
    "advance",
    "approve",
    "channel_contract",
    "checks_for",
    "contract_document",
    "evaluate",
    "fixed_files",
    "gated",
    "reject",
    "spec",
    "start",
    "submit",
    "thresholds",
]

CONTRACT_VERSION: Final = 4
"""2: a phase with media checks is gated when the channel runs them `manual`.
3: deliverable formats per phase; `animation.synced_to_narration` is a media
check; new thresholds `script.structure`, `script.words_per_minute`,
`narration.silence_threshold_db` and `post_production.lufs_tolerance`.
4: storyboard deliverables `storyboard.json` and `images/<scene-id>.png`; new
storyboard checks `panels_match`, `panel_images` and `duration_in_range`
(thresholds `storyboard.min_duration_s`/`max_duration_s`); the storyboard
approval also binds `storyboard.json` and every file in `images/`.
Every phase approval binds the files its checks read (`CheckSpec.reads`),
listed in `video.yaml` or not; `video.yaml` itself is not bound (ADR-0005)."""


@dataclass(frozen=True, slots=True)
class CheckSpec:
    """An automated check; `thresholds` are names under the phase in channel.yaml."""

    id: str
    description: str
    thresholds: tuple[str, ...] = ()
    media: bool = False
    """Reads media files: manual (signed verdict) or tool mode (ADR-0003)."""
    since: int = 1
    """First contract version with this check; channels on an older contract
    (`channel.yaml` `contract`) skip it (ADR-0005)."""
    reads: tuple[str, ...] = ()
    """Fixed files of the video folder the check reads besides the phase's
    listed deliverables; a folder (such as `images`) covers every file below
    it. The phase approval binds them (`fixed_files`, ADR-0005)."""


@dataclass(frozen=True, slots=True)
class PhaseSpec:
    phase: Phase
    deliverables: str
    checks: tuple[CheckSpec, ...]
    gated: bool = False
    coming_soon: bool = False

    @property
    def gated_when_manual(self) -> bool:
        """Gated when the channel runs its media checks in `manual` mode."""
        return self.gated or any(check.media for check in self.checks)


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """A planned post-publication metric ; no data source collects it yet."""

    id: str
    label: str
    description: str


POST_PUBLICATION_METRICS: Final[tuple[MetricSpec, ...]] = (
    MetricSpec("views", "Views", "Times the video was watched"),
    MetricSpec(
        "impressions", "Impressions", "Times the thumbnail was shown on YouTube"
    ),
    MetricSpec(
        "ctr", "Click-through rate", "Views from impressions, divided by impressions"
    ),
    MetricSpec(
        "avg_view_duration", "Average view duration", "Watch time divided by views"
    ),
    MetricSpec(
        "avg_percentage_viewed",
        "Average percentage viewed",
        "Average view duration as a share of the video length (retention)",
    ),
    MetricSpec("watch_time", "Watch time", "Total hours watched"),
    MetricSpec(
        "subscribers_gained", "Subscribers gained", "New subscribers from this video"
    ),
)


def _check(
    id: str, description: str, *thresholds: str, reads: tuple[str, ...] = ()
) -> CheckSpec:
    return CheckSpec(id, description, thresholds, reads=reads)


def _v4(check: CheckSpec) -> CheckSpec:
    return replace(check, since=4)


def _mark_media(item: PhaseSpec) -> PhaseSpec:
    media = MEDIA_CHECKS.get(item.phase, ())
    checks = tuple(replace(c, media=c.id in media) for c in item.checks)
    return PhaseSpec(
        item.phase, item.deliverables, checks, item.gated, item.coming_soon
    )


_DURATION = ("min_duration_s", "max_duration_s")
_RESEARCH = ("research.md",)
_SCRIPT = ("script.md",)
_BOARD = ("storyboard.md",)
_PANELS = ("storyboard.json",)
_MARKETING = ("marketing.yaml",)
_RENDERS = (MEDIA_FOLDERS[Phase.ANIMATION],)
_EXPORT = (MEDIA_FOLDERS[Phase.EXPORT],)

_PHASES: Final[tuple[PhaseSpec, ...]] = (
    PhaseSpec(
        Phase.TOPIC_SELECTION,
        "topic.md: frontmatter topic, angle, audience",
        (
            _check(
                "required_fields",
                "topic, angle and audience are present",
                reads=("topic.md",),
            ),
            _check(
                "not_duplicate",
                "not a duplicate of an existing channel topic",
                reads=("topic.md",),
            ),
        ),
        gated=True,
    ),
    PhaseSpec(
        Phase.RESEARCH,
        "research.md: ## Sources [S<n>] and ## Claims citing them",
        (
            _check("min_sources", "at least N sources", "min_sources", reads=_RESEARCH),
            _check("claims_cited", "each claim cites a source", reads=_RESEARCH),
        ),
    ),
    PhaseSpec(
        Phase.SCRIPT,
        "script.md: one ## heading per block",
        (
            _check(
                "duration_in_range",
                "estimated duration in range",
                *_DURATION,
                "words_per_minute",
                reads=_SCRIPT,
            ),
            _check(
                "follows_structure",
                "follows the channel structure",
                "structure",
                reads=_SCRIPT,
            ),
        ),
    ),
    PhaseSpec(
        Phase.SCRIPT_REVIEW,
        "review.md: ## Findings [blocking|major|minor]",
        (
            _check(
                "no_blocking_findings",
                "no open blocking findings",
                reads=("review.md",),
            ),
        ),
        gated=True,
    ),
    PhaseSpec(
        Phase.STORYBOARD,
        "storyboard.md: ## <scene-id> (<script block>) plus assets line; "
        "storyboard.json: panels; images/<scene-id>.png (optional)",
        (
            _check(
                "script_coverage",
                "every script block has a scene",
                reads=(*_SCRIPT, *_BOARD),
            ),
            _check("scene_assets", "each scene lists its assets", reads=_BOARD),
            _v4(
                _check(
                    "panels_match",
                    "storyboard.json has the scenes of storyboard.md",
                    reads=(*_BOARD, *_PANELS),
                )
            ),
            _v4(
                _check(
                    "panel_images",
                    "every panel image is a PNG of at most 5 MB",
                    reads=(*_PANELS, "images"),
                )
            ),
            _v4(
                _check(
                    "duration_in_range",
                    "panel durations add up in range",
                    *_DURATION,
                    reads=_PANELS,
                )
            ),
        ),
        gated=True,
    ),
    PhaseSpec(
        Phase.MEDIA,
        "assets in the library",
        (
            _check(
                "assets_resolve",
                "every storyboard asset resolves by ID",
                reads=_BOARD,
            ),
        ),
    ),
    PhaseSpec(
        Phase.NARRATION,
        "narration/<scene-id>.(wav|mp3) per scene",
        (
            _check(
                "scenes_covered",
                "every scene has audio",
                reads=(*_BOARD, "narration"),
            ),
            _check("duration_in_range", "total duration in range", *_DURATION),
            _check(
                "no_long_silences",
                "no silence longer than N",
                "max_silence_s",
                "silence_threshold_db",
            ),
        ),
    ),
    PhaseSpec(
        Phase.ANIMATION,
        "renders/<scene-id>.mp4 per scene",
        (
            _check(
                "synced_to_narration",
                "renders stay in sync with the narration",
                "max_sync_offset_ms",
                reads=_RENDERS,
            ),
        ),
    ),
    PhaseSpec(
        Phase.EXPORT,
        "export/final.mp4",
        (
            _check("resolution", "expected resolution", "resolution", reads=_EXPORT),
            _check("codec", "expected codec", "codec", reads=_EXPORT),
            _check("duration_in_range", "duration in range", *_DURATION, reads=_EXPORT),
        ),
    ),
    PhaseSpec(
        Phase.POST_PRODUCTION,
        "post/final.mp4 plus music.yaml",
        (
            _check(
                "music_licensed",
                "every music track has a license",
                reads=("music.yaml",),
            ),
            _check(
                "audio_levels",
                "loudness at the target",
                "target_lufs",
                "lufs_tolerance",
                reads=("post/final.mp4",),
            ),
        ),
        gated=True,
    ),
    PhaseSpec(
        Phase.MARKETING,
        "marketing.yaml (title, description, tags, thumbnail)",
        (
            _check(
                "length_limits",
                "title, description and tags within limits",
                "max_title_chars",
                "max_description_chars",
                "max_tags",
                reads=_MARKETING,
            ),
            _check(
                "valid_thumbnail",
                "thumbnail has the expected size",
                "thumbnail",
                reads=(*_MARKETING, "thumbnail.png"),
            ),
        ),
        gated=True,
    ),
    PhaseSpec(
        Phase.PUBLICATION,
        "publication.yaml (youtube_id, published_at)",
        (
            _check(
                "video_id_recorded",
                "the YouTube video ID is recorded",
                reads=("publication.yaml",),
            ),
        ),
    ),
    PhaseSpec(Phase.POST_PUBLICATION, "metrics", (), coming_soon=True),
)

CONTRACT: Final[tuple[PhaseSpec, ...]] = tuple(_mark_media(p) for p in _PHASES)

_SPECS: Final = {spec.phase: spec for spec in CONTRACT}


def spec(phase: Phase) -> PhaseSpec:
    return _SPECS[phase]


def channel_contract(channel: Channel | None) -> int:
    """The contract version a channel opts in to; 3 when it declares none."""
    return channel.contract if channel else 3


def checks_for(phase: Phase, channel: Channel | None) -> tuple[CheckSpec, ...]:
    """The checks of `phase` that apply to this channel's contract version."""
    version = channel_contract(channel)
    return tuple(c for c in spec(phase).checks if c.since <= version)


def fixed_files(phase: Phase, version: int) -> tuple[str, ...]:
    """What every approval of `phase` binds on contract `version`, listed in
    `video.yaml` or not: the files its checks read (`CheckSpec.reads`), earlier
    phases' files included (owner decision on #32, ADR-0005). `video.yaml` is
    not bound, so advancing the phase expires nothing. Paths are relative to
    the video folder; a folder covers every file below it."""
    reads = [name for c in spec(phase).checks if c.since <= version for name in c.reads]
    return tuple(dict.fromkeys(reads))


def contract_document() -> dict[str, object]:
    """The machine-readable contract, as stored in docs/contracts/."""
    return {
        "version": CONTRACT_VERSION,
        "states": [state.value for state in VideoState],
        "phases": [
            {
                "order": index,
                "id": item.phase.value,
                "deliverables": item.deliverables,
                "gated": item.gated,
                "gated_when_manual": item.gated_when_manual,
                "coming_soon": item.coming_soon,
                "checks": [
                    {
                        "id": check.id,
                        "description": check.description,
                        "thresholds": list(check.thresholds),
                        "media": check.media,
                        "since": check.since,
                    }
                    for check in item.checks
                ],
            }
            for index, item in enumerate(CONTRACT, start=1)
        ],
    }


@dataclass(frozen=True, slots=True)
class CheckResult:
    check: str
    passed: bool
    reason: str = ""
    pending: bool = False
    """A manual check waiting for the owner's verdict; never passing."""


def thresholds(
    channel: Channel | None, phase: Phase, check: CheckSpec
) -> dict[str, ThresholdValue] | CheckResult:
    """The check's threshold values, or a failing result naming the missing ones."""
    defined = channel.thresholds.get(phase, {}) if channel else {}
    missing = [name for name in check.thresholds if name not in defined]
    if missing:
        names = ", ".join(f"{phase.value}.{name}" for name in missing)
        return CheckResult(
            check.id, False, f"missing threshold in channel.yaml: {names}"
        )
    return {name: defined[name] for name in check.thresholds}


def evaluate(
    channel: Channel | None, phase: Phase, results: Iterable[CheckResult]
) -> tuple[CheckResult, ...]:
    """One result per declared check: missing thresholds and unrun checks fail."""
    reported = {result.check: result for result in results}
    declared = checks_for(phase, channel)
    unknown = set(reported) - {check.id for check in declared}
    if unknown:
        raise TransitionError(f"unknown checks for {phase.value}: {sorted(unknown)}")
    outcome: list[CheckResult] = []
    for check in declared:
        values = thresholds(channel, phase, check)
        if isinstance(values, CheckResult):
            outcome.append(values)
        else:
            outcome.append(
                reported.get(check.id, CheckResult(check.id, False, "not run"))
            )
    return tuple(outcome)


def gated(phase: Phase, channel: Channel | None) -> bool:
    """Whether `phase` needs human approval for this channel (contract v2)."""
    item = spec(phase)
    manual = channel is not None and channel.media_checks == "manual"
    return item.gated_when_manual if manual else item.gated


class TransitionError(ValueError):
    """A transition the contract does not allow."""


@dataclass(frozen=True, slots=True)
class Status:
    phase: Phase
    state: VideoState


def _require(status: Status, *states: VideoState) -> None:
    if status.state not in states:
        allowed = ", ".join(state.value for state in states)
        raise TransitionError(
            f"{status.phase.value} is {status.state.value}; expected {allowed}"
        )


def start(status: Status) -> Status:
    """Begin (or resume) work on the current phase."""
    _require(status, VideoState.PENDING, VideoState.REJECTED, VideoState.CHECKS_FAILING)
    return Status(status.phase, VideoState.IN_PROGRESS)


def submit(
    status: Status, channel: Channel | None, results: Iterable[CheckResult]
) -> Status:
    """Report check results: failing, awaiting approval (gated) or done.

    A pending manual check does not fail the submission of a gated phase: the
    owner answers it when approving. Without a gate, pending is failing.
    """
    _require(status, VideoState.IN_PROGRESS)
    outcome = evaluate(channel, status.phase, results)
    is_gated = gated(status.phase, channel)
    if not all(r.passed or (r.pending and is_gated) for r in outcome):
        return Status(status.phase, VideoState.CHECKS_FAILING)
    if is_gated:
        return Status(status.phase, VideoState.AWAITING_APPROVAL)
    return Status(status.phase, VideoState.APPROVED)


def approve(
    status: Status, channel: Channel | None, results: Iterable[CheckResult]
) -> Status:
    """Approve a gated phase; refused while any check fails or is pending."""
    if not gated(status.phase, channel):
        raise TransitionError(f"{status.phase.value} has no human gate")
    _require(status, VideoState.AWAITING_APPROVAL)
    failing = [
        r.check for r in evaluate(channel, status.phase, results) if not r.passed
    ]
    if failing:
        raise TransitionError(f"checks failing: {', '.join(failing)}")
    return Status(status.phase, VideoState.APPROVED)


def reject(status: Status, return_to: Phase, channel: Channel | None = None) -> Status:
    """Reject a gated phase and send the video back to `return_to` or earlier."""
    if not gated(status.phase, channel):
        raise TransitionError(f"{status.phase.value} has no human gate")
    _require(status, VideoState.AWAITING_APPROVAL)
    if PHASES.index(return_to) > PHASES.index(status.phase):
        raise TransitionError(f"cannot return to a later phase: {return_to.value}")
    return Status(return_to, VideoState.REJECTED)


def advance(status: Status) -> Status:
    """Move to the next phase once the current one is approved."""
    _require(status, VideoState.APPROVED)
    index = PHASES.index(status.phase)
    if index + 1 == len(PHASES):
        raise TransitionError(f"{status.phase.value} is the last phase")
    return Status(PHASES[index + 1], VideoState.PENDING)
