"""Executable phase checks (`docs/phase-checks.md`).

`run_checks` runs every check the phase contract declares for one phase of one
video and returns one `CheckResult` per check, in contract order. Thresholds come
only from `channel.yaml`: a missing one fails the check before anything runs.

Media checks read the phase deliverables listed in `video.yaml` with external
tools (`ffprobe`, `ffmpeg`) through a `Tools` callable; a tool that is not
installed fails the check with `tool not found: <tool>`. Asset resolution asks an
`AssetLibrary` (life-os provides the vault implementation). The other checks
read the deliverable formats of contract v4 (`formats`); a missing or malformed
deliverable fails the check with its reason.

Media checks run in the mode `channel.yaml` selects with `media_checks`
(ADR-0003): `manual` takes the owner's verdicts, which the caller must read
only from an in-force approval (`verify_approvals`), and a check with
no verdict is pending; `tool` is disabled for now; no mode fails. The tool
path stays behind `tools_enabled` until a later issue enables it.
"""

import json
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Final, Protocol

from channel_format import formats
from channel_format.contract import (
    CheckResult,
    CheckSpec,
    channel_contract,
    checks_for,
    fixed_files,
    thresholds,
)
from channel_format.repo import (
    VIDEO_FILE,
    VIDEOS_DIR,
    Channel,
    ManualCheck,
    Phase,
    ThresholdValue,
    Video,
)

__all__ = [
    "MEDIA_MODE_MISSING",
    "NO_TOOL_CHECK",
    "PENDING_VERDICT",
    "TOOL_MODE_DISABLED",
    "AssetLibrary",
    "ToolError",
    "ToolMissingError",
    "Tools",
    "bound_files",
    "read_paths",
    "run_checks",
    "run_tool",
]

NO_TOOL_CHECK: Final = "no tool implementation for this check"
TOPIC: Final = "topic.md"
TOPIC_FIELDS: Final = ("topic", "angle", "audience")
RESEARCH: Final = "research.md"
SCRIPT: Final = "script.md"
SCRIPT_JSON: Final = "script.json"
SCRIPT_MD_MISMATCH: Final = (
    f"{SCRIPT} does not match `channel-format script-md` output; "
    "regenerate it, never edit it by hand"
)
REVIEW: Final = "review.md"
MUSIC: Final = "music.yaml"
POST_VIDEO: Final = "post/final.mp4"
MARKETING: Final = "marketing.yaml"
THUMBNAIL: Final = "thumbnail.png"
PUBLICATION: Final = "publication.yaml"
YOUTUBE_ID: Final = re.compile(r"[A-Za-z0-9_-]{11}")
MEDIA_MODE_MISSING: Final = "missing media_checks in channel.yaml"
TOOL_MODE_DISABLED: Final = "tool mode is disabled"
PENDING_VERDICT: Final = "waiting for owner verdict"

type Tools = Callable[[Sequence[str]], str]
"""Runs a tool and returns its stdout plus stderr; raises `ToolError`."""


class AssetLibrary(Protocol):
    """Where asset IDs resolve; life-os implements it over its vault."""

    def resolves(self, asset_id: str) -> bool: ...


class ToolError(Exception):
    """A tool failed; the message is the check's reason."""


class ToolMissingError(ToolError):
    def __init__(self, tool: str) -> None:
        super().__init__(f"tool not found: {tool}")


def run_tool(argv: Sequence[str]) -> str:
    """The default `Tools`: runs an installed tool from PATH."""
    if shutil.which(argv[0]) is None:
        raise ToolMissingError(argv[0])
    try:
        done = subprocess.run(
            list(argv), capture_output=True, text=True, check=False, timeout=600
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ToolError(f"{argv[0]} failed") from error
    if done.returncode != 0:
        raise ToolError(f"{argv[0]} failed")
    return done.stdout + done.stderr


def _number(value: ThresholdValue) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ToolError(f"threshold must be a number: {value}")
    return float(value)


def _names(value: ThresholdValue) -> tuple[str, ...]:
    if not isinstance(value, tuple) or not value:
        raise ToolError(f"threshold must be a list of names: {value}")
    return value


def _size(value: ThresholdValue) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)x(\d+)", str(value))
    if match is None:
        raise ToolError(f"threshold must be WIDTHxHEIGHT: {value}")
    return int(match.group(1)), int(match.group(2))


def _fmt(value: float) -> str:
    return f"{value:g}"


def _mss(seconds: float) -> str:
    """`m:ss`, rounded to the nearest second."""
    total = round(seconds)
    return f"{total // 60}:{total % 60:02d}"


class _Run:
    def __init__(
        self,
        folder: Path,
        video: Video,
        phase: Phase,
        library: AssetLibrary | None,
        tools: Tools,
        others: Sequence[Video],
        version: int = 3,
    ) -> None:
        self.version = version
        self.others = others
        self.folder = folder
        self.video = video
        self.phase = phase
        self.library = library
        self.tools = tools

    def files(self) -> list[Path]:
        names = self.video.deliverables.get(self.phase, ())
        if not names:
            raise ToolError(f"no deliverables for {self.phase.value} in video.yaml")
        return [formats.media_path(self.folder, name) for name in names]

    def single(self) -> Path:
        files = self.files()
        if len(files) != 1:
            raise ToolError(
                f"{self.phase.value} needs exactly one deliverable, found {len(files)}"
            )
        return files[0]

    def probe(self, path: Path) -> dict[str, object]:
        out = self.tools(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height",
                "-of",
                "json",
                str(path),
            ]
        )
        try:
            data: object = json.loads(out)
        except ValueError as error:
            raise ToolError("ffprobe failed") from error
        if not isinstance(data, dict):
            raise ToolError("ffprobe failed")
        return data  # type: ignore[return-value]

    def duration(self, path: Path) -> float:
        fmt = self.probe(path).get("format")
        try:
            return float(fmt["duration"])  # type: ignore[index]
        except (KeyError, TypeError, ValueError) as error:
            raise ToolError(f"no duration for {path.name}") from error

    def video_stream(self, path: Path) -> dict[str, object]:
        streams = self.probe(path).get("streams")
        for stream in streams if isinstance(streams, list) else []:  # type: ignore[union-attr]
            if isinstance(stream, dict) and stream.get("codec_type") == "video":  # type: ignore[union-attr]
                return stream  # type: ignore[return-value]
        raise ToolError(f"no video stream in {path.name}")

    def in_range(self, values: dict[str, ThresholdValue], seconds: float) -> str:
        low = _number(values["min_duration_s"])
        high = _number(values["max_duration_s"])
        if low <= seconds <= high:
            return ""
        return f"duration {seconds:.1f}s outside {_fmt(low)}-{_fmt(high)}s"

    def in_range_mss(self, values: dict[str, ThresholdValue], seconds: float) -> str:
        low = _number(values["min_duration_s"])
        high = _number(values["max_duration_s"])
        if low <= seconds <= high:
            return ""
        return f"duration {_mss(seconds)} outside {_mss(low)}-{_mss(high)}"

    def beats(self) -> list[formats.Beat]:
        return formats.beats(formats.read_text(self.folder, SCRIPT_JSON))

    def script_structure(self) -> list[str]:
        if self.version >= 5:
            return list(dict.fromkeys(b.block for b in self.beats()))
        return formats.script_blocks(formats.read_text(self.folder, SCRIPT))

    def storyboard(self) -> list[formats.Scene]:
        return formats.scenes(formats.read_text(self.folder, "storyboard.md"))

    def panels(self) -> list[formats.Panel]:
        data = formats.read_capped(
            self.folder, "storyboard.json", formats.MAX_STORYBOARD_JSON_BYTES
        )
        return formats.panels(data)

    def panels_match(self) -> str:
        scenes = self.storyboard()
        found = self.panels()
        if len(found) != len(scenes):
            return (
                f"storyboard.json has {len(found)} panels, "
                f"storyboard.md has {len(scenes)} scenes"
            )
        for n, (p, s) in enumerate(zip(found, scenes, strict=True), start=1):
            if (p.id, p.block) != (s.id, s.block):
                return (
                    f"panel {n} is {p.id} ({p.block}), "
                    f"storyboard.md has {s.id} ({s.block})"
                )
            if p.assets != s.assets:
                return (
                    f"panel {p.id} assets {', '.join(p.assets)} differ from "
                    f"storyboard.md: {', '.join(s.assets)}"
                )
        return ""

    def panel_images(self) -> str:
        for item in self.panels():
            if item.image:
                data = formats.read_capped(
                    self.folder, item.image, formats.MAX_PANEL_IMAGE_BYTES
                )
                formats.png_size(data, item.image)
        return ""

    def unresolved(self, assets: Iterable[str]) -> str:
        if self.library is None:
            return "no asset library provided"
        library = self.library
        missing = [a for a in dict.fromkeys(assets) if not library.resolves(a)]
        return f"unresolved assets: {', '.join(missing)}" if missing else ""

    def topic_key(self, folder: Path, name: str = TOPIC) -> tuple[str, str]:
        data = formats.frontmatter(formats.read_text(folder, name), TOPIC)
        return (
            formats.normalize(str(data.get("topic") or "")),
            formats.normalize(str(data.get("angle") or "")),
        )

    def check(self, check: CheckSpec, values: dict[str, ThresholdValue]) -> str:
        """The failure reason, or "" when the check passes."""
        key = (self.phase, check.id)
        if key == (Phase.TOPIC_SELECTION, "required_fields"):
            data = formats.frontmatter(formats.read_text(self.folder, TOPIC), TOPIC)
            missing = [
                name
                for name in TOPIC_FIELDS
                if not isinstance(data.get(name), str | int | float)
                or not str(data.get(name)).strip()
            ]
            return f"missing fields in {TOPIC}: {', '.join(missing)}" if missing else ""
        if key == (Phase.TOPIC_SELECTION, "not_duplicate"):
            own = self.topic_key(self.folder)
            for other in self.others:
                if other.id == self.video.id:
                    continue
                try:
                    theirs = self.topic_key(self.folder.parent, f"{other.id}/{TOPIC}")
                except formats.FormatError:
                    continue
                if theirs == own:
                    return f"same topic and angle as {other.id}"
            return ""
        if key == (Phase.RESEARCH, "min_sources"):
            found = len(formats.sources(formats.read_text(self.folder, RESEARCH)))
            need = _number(values["min_sources"])
            return (
                "" if found >= need else f"{found} sources, need at least {_fmt(need)}"
            )
        if key == (Phase.RESEARCH, "claims_cited"):
            text = formats.read_text(self.folder, RESEARCH)
            known = formats.sources(text)
            found = formats.claims(text)
            if not found:
                return f"no claims in {RESEARCH}"
            uncited = [c for c, ids in found if not ids & known]
            return f"claims without a source: {'; '.join(uncited)}" if uncited else ""
        if key == (Phase.SCRIPT, "follows_structure"):
            structure = _names(values["structure"])
            blocks = self.script_structure()
            missing = [b for b in structure if b not in blocks]
            if missing:
                return f"missing blocks: {', '.join(missing)}"
            positions = [blocks.index(b) for b in structure]
            if positions != sorted(positions):
                return f"blocks out of order, expected {', '.join(structure)}"
            return ""
        if key == (Phase.SCRIPT, "duration_in_range") and self.version >= 5:
            seconds = formats.estimated_duration_s(
                self.beats(), values["words_per_minute"]
            )
            reason = self.in_range_mss(values, seconds)
            return f"estimated {reason}" if reason else ""
        if key == (Phase.SCRIPT, "script_md_matches"):
            expected = formats.script_markdown(self.beats())
            found = formats.read_text(self.folder, SCRIPT)
            return "" if found == expected else SCRIPT_MD_MISMATCH
        if key == (Phase.SCRIPT, "duration_in_range"):
            words = formats.script_words(formats.read_text(self.folder, SCRIPT))
            per_minute = _number(values["words_per_minute"])
            if per_minute <= 0:
                raise ToolError("threshold must be positive: words_per_minute")
            reason = self.in_range(values, words / per_minute * 60)
            return f"estimated {reason}" if reason else ""
        if key == (Phase.SCRIPT_REVIEW, "no_blocking_findings"):
            found = formats.findings(formats.read_text(self.folder, REVIEW))
            blocking = found.count("blocking")
            return f"{blocking} blocking findings" if blocking else ""
        if key == (Phase.STORYBOARD, "script_coverage"):
            blocks = formats.script_blocks(formats.read_text(self.folder, SCRIPT))
            scenes = self.storyboard()
            unknown = [s.id for s in scenes if s.block not in blocks]
            if unknown:
                return f"scenes for unknown blocks: {', '.join(unknown)}"
            covered = {s.block for s in scenes}
            bare = [b for b in blocks if b not in covered]
            if bare:
                return f"blocks without a scene: {', '.join(bare)}"
            order = [blocks.index(s.block) for s in scenes]
            if order != sorted(order):
                return "scenes do not follow the script order"
            return ""
        if key == (Phase.STORYBOARD, "scene_assets"):
            return self.unresolved(a for s in self.storyboard() for a in s.assets)
        if key == (Phase.STORYBOARD, "panels_match"):
            return self.panels_match()
        if key == (Phase.STORYBOARD, "panel_images"):
            return self.panel_images()
        if key == (Phase.STORYBOARD, "duration_in_range"):
            return self.in_range(values, sum(p.duration_s for p in self.panels()))
        if key == (Phase.MEDIA, "assets_resolve"):
            named = [a for s in self.storyboard() for a in s.assets]
            return self.unresolved([*named, *self.video.assets])
        if key == (Phase.NARRATION, "scenes_covered"):
            bare = [
                s.id
                for s in self.storyboard()
                if not any(
                    formats.exists(self.folder, f"narration/{s.id}.{ext}")
                    for ext in ("wav", "mp3")
                )
            ]
            return f"scenes without narration: {', '.join(bare)}" if bare else ""
        if key == (Phase.NARRATION, "duration_in_range"):
            total = sum(self.duration(path) for path in self.files())
            return self.in_range(values, total)
        if key == (Phase.NARRATION, "no_long_silences"):
            limit = _fmt(_number(values["max_silence_s"]))
            noise = _fmt(_number(values["silence_threshold_db"]))
            for path in self.files():
                out = self.tools(
                    [
                        "ffmpeg",
                        "-hide_banner",
                        "-nostats",
                        "-i",
                        str(path),
                        "-af",
                        f"silencedetect=noise={noise}dB:d={limit}",
                        "-f",
                        "null",
                        "-",
                    ]
                )
                if "silence_start" in out:
                    return f"silence longer than {limit}s in {path.name}"
            return ""
        if key == (Phase.EXPORT, "duration_in_range"):
            return self.in_range(values, self.duration(self.single()))
        if key == (Phase.EXPORT, "resolution"):
            stream = self.video_stream(self.single())
            actual = f"{stream.get('width')}x{stream.get('height')}"
            expected = str(values["resolution"])
            return (
                ""
                if actual == expected
                else (f"resolution {actual}, expected {expected}")
            )
        if key == (Phase.EXPORT, "codec"):
            actual = str(self.video_stream(self.single()).get("codec_name"))
            expected = str(values["codec"])
            return "" if actual == expected else f"codec {actual}, expected {expected}"
        if key == (Phase.POST_PRODUCTION, "music_licensed"):
            tracks = formats.read_yaml(self.folder, MUSIC).get("tracks")
            if not isinstance(tracks, list) or not tracks:
                return f"no tracks in {MUSIC}"
            unlicensed = [
                str(t.get("title") or f"#{n}") if isinstance(t, dict) else f"#{n}"
                for n, t in enumerate(tracks, start=1)
                if not (isinstance(t, dict) and str(t.get("license") or "").strip())
            ]
            return (
                f"tracks without a license: {', '.join(unlicensed)}"
                if unlicensed
                else ""
            )
        if key == (Phase.POST_PRODUCTION, "audio_levels"):
            target = _number(values["target_lufs"])
            tolerance = _number(values["lufs_tolerance"])
            if not formats.exists(self.folder, POST_VIDEO):
                raise formats.FormatError(f"missing {POST_VIDEO}")
            path = self.folder / POST_VIDEO
            out = self.tools(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-nostats",
                    "-i",
                    str(path),
                    "-af",
                    "ebur128",
                    "-f",
                    "null",
                    "-",
                ]
            )
            found = re.findall(r"I:\s*(-?[\d.]+) LUFS", out)
            if not found:
                raise ToolError("ffmpeg reported no loudness")
            lufs = float(found[-1])
            if abs(lufs - target) <= tolerance:
                return ""
            return (
                f"loudness {lufs:.1f} LUFS, target {_fmt(target)} ±{_fmt(tolerance)} LU"
            )
        if key == (Phase.MARKETING, "length_limits"):
            data = formats.read_yaml(self.folder, MARKETING)
            title, description, tags = (
                data.get("title"),
                data.get("description"),
                data.get("tags"),
            )
            if not isinstance(title, str) or not isinstance(description, str):
                return f"{MARKETING} needs title and description"
            if not isinstance(tags, list):
                return f"{MARKETING} needs a tags list"
            over = [
                f"{name} {size}, max {_fmt(limit)}"
                for name, size, limit in (
                    ("title chars", len(title), _number(values["max_title_chars"])),
                    (
                        "description chars",
                        len(description),
                        _number(values["max_description_chars"]),
                    ),
                    ("tags", len(tags), _number(values["max_tags"])),
                )
                if size > limit
            ]
            return "; ".join(over)
        if key == (Phase.MARKETING, "valid_thumbnail"):
            name = formats.read_yaml(self.folder, MARKETING).get("thumbnail")
            name = name if isinstance(name, str) and name else THUMBNAIL
            width, height = formats.png_size(
                formats.read_bytes(self.folder, name), name
            )
            low_w, low_h = _size(values["thumbnail"])
            if width < low_w or height < low_h:
                return f"thumbnail {width}x{height} smaller than {low_w}x{low_h}"
            if width * 9 != height * 16:
                return f"thumbnail {width}x{height} is not 16:9"
            return ""
        if key == (Phase.PUBLICATION, "video_id_recorded"):
            youtube_id = formats.read_yaml(self.folder, PUBLICATION).get("youtube_id")
            if youtube_id is None or youtube_id == "":
                return f"no youtube_id in {PUBLICATION}"
            if not isinstance(youtube_id, str) or not YOUTUBE_ID.fullmatch(youtube_id):
                return f"malformed youtube_id in {PUBLICATION}"
            return ""
        return NO_TOOL_CHECK


def bound_files(
    folder: Path, video: Video, phase: Phase, version: int
) -> tuple[str, ...]:
    """Every file an approval of `phase` binds, relative to `folder`: the
    listed deliverables, the fixed files the phase's checks read on contract
    `version` (`contract.fixed_files`) and the thumbnail
    `marketing.yaml` names. The listing adds bound files but never removes
    one, so what the checks read is always bound (ADR-0005). The other videos'
    `topic.md`, read by `not_duplicate`, belong to their own videos."""
    names = [*video.deliverables.get(phase, ()), *fixed_files(phase, version)]
    if phase is Phase.MARKETING:
        try:
            named = formats.read_yaml(folder, MARKETING).get("thumbnail")
        except formats.FormatError:
            named = None
        if isinstance(named, str) and named:
            names.append(named)
    return tuple(dict.fromkeys(names))


def read_paths(
    root: Path,
    video: Video,
    phase: Phase,
    version: int,
    others: Sequence[Video] = (),
) -> tuple[str, ...]:
    """Repo-relative paths `check` reads for `phase` of `video` in the repo at
    `root`: its `video.yaml` (read, though not bound), its `bound_files` and,
    for `not_duplicate`, the other videos' `topic.md`."""
    folder = f"{VIDEOS_DIR}/{video.id}"
    names = [VIDEO_FILE, *bound_files(root / folder, video, phase, version)]
    paths = [f"{folder}/{name}" for name in names]
    if phase is Phase.TOPIC_SELECTION:
        paths += [f"{VIDEOS_DIR}/{o.id}/{TOPIC}" for o in others if o.id != video.id]
    return tuple(dict.fromkeys(paths))


def _media_result(
    check: CheckSpec, mode: str | None, verdicts: Mapping[str, ManualCheck]
) -> CheckResult:
    if mode is None:
        return CheckResult(check.id, False, MEDIA_MODE_MISSING)
    if mode != "manual":
        return CheckResult(check.id, False, TOOL_MODE_DISABLED)
    given = verdicts.get(check.id)
    if given is None:
        return CheckResult(check.id, False, PENDING_VERDICT, pending=True)
    if given.verdict == "pass":
        return CheckResult(check.id, True)
    note = f": {given.note}" if given.note else ""
    return CheckResult(check.id, False, f"owner verdict: fail{note}")


def run_checks(
    folder: Path,
    channel: Channel | None,
    video: Video,
    phase: Phase,
    *,
    library: AssetLibrary | None = None,
    tools: Tools = run_tool,
    verdicts: Mapping[str, ManualCheck] | None = None,
    tools_enabled: bool = False,
    others: Sequence[Video] = (),
) -> tuple[CheckResult, ...]:
    """One result per check of `phase`, for the video stored in `folder`.

    `others` are the channel's videos, stored next to `folder`; `not_duplicate`
    compares against their `topic.md`.

    `verdicts` must come from the phase's in-force approval only (`verify`).
    """
    run = _Run(folder, video, phase, library, tools, others, channel_contract(channel))
    mode = channel.media_checks if channel else None
    results: list[CheckResult] = []
    for check in checks_for(phase, channel):
        values = thresholds(channel, phase, check)
        if isinstance(values, CheckResult):
            results.append(values)
            continue
        if check.media and not (mode == "tool" and tools_enabled):
            results.append(_media_result(check, mode, verdicts or {}))
            continue
        try:
            reason = run.check(check, values)
        except (ToolError, formats.FormatError) as error:
            reason = str(error)
        results.append(CheckResult(check.id, not reason, reason))
    return tuple(results)
