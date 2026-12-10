"""Executable phase checks (`docs/phase-checks.md`).

`run_checks` runs every check the phase contract declares for one phase of one
video and returns one `CheckResult` per check, in contract order. Thresholds come
only from `channel.yaml`: a missing one fails the check before anything runs.

Media checks read the phase deliverables listed in `video.yaml` with external
tools (`ffprobe`, `ffmpeg`) through a `Tools` callable; a tool that is not
installed fails the check with `tool not found: <tool>`. Asset resolution asks an
`AssetLibrary` (life-os provides the vault implementation). Checks that need a
deliverable format v1 does not define fail with `NOT_DEFINED` (issue #15).

Media checks run in the mode `channel.yaml` selects with `media_checks`
(ADR-0003): `manual` takes the owner's verdicts, which the caller must read
only from a signed, in-force approval (`verify_approvals`), and a check with
no verdict is pending; `tool` is disabled for now; no mode fails. The tool
path stays behind `tools_enabled` until a later issue enables it.
"""

import json
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final, Protocol

from channel_format.contract import CheckResult, CheckSpec, spec, thresholds
from channel_format.repo import Channel, ManualCheck, Phase, ThresholdValue, Video

__all__ = [
    "LOUDNESS_TOLERANCE_LU",
    "MEDIA_MODE_MISSING",
    "NOT_DEFINED",
    "PENDING_VERDICT",
    "SILENCE_NOISE_DB",
    "TOOL_MODE_DISABLED",
    "AssetLibrary",
    "ToolError",
    "ToolMissingError",
    "Tools",
    "run_checks",
    "run_tool",
]

NOT_DEFINED: Final = "not defined by format v1"
MEDIA_MODE_MISSING: Final = "missing media_checks in channel.yaml"
TOOL_MODE_DISABLED: Final = "tool mode is disabled"
PENDING_VERDICT: Final = "waiting for owner verdict"
SILENCE_NOISE_DB: Final = -50
"""Audio below this level counts as silence (ffmpeg `silencedetect`)."""
LOUDNESS_TOLERANCE_LU: Final = 1.0
"""Integrated loudness passes within this distance of `target_lufs`."""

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


def _fmt(value: float) -> str:
    return f"{value:g}"


class _Run:
    def __init__(
        self,
        folder: Path,
        video: Video,
        phase: Phase,
        library: AssetLibrary | None,
        tools: Tools,
    ) -> None:
        self.folder = folder
        self.video = video
        self.phase = phase
        self.library = library
        self.tools = tools

    def files(self) -> list[Path]:
        names = self.video.deliverables.get(self.phase, ())
        if not names:
            raise ToolError(f"no deliverables for {self.phase.value} in video.yaml")
        return [self.folder / name for name in names]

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

    def check(self, check: CheckSpec, values: dict[str, ThresholdValue]) -> str:
        """The failure reason, or "" when the check passes."""
        key = (self.phase, check.id)
        if key == (Phase.MEDIA, "assets_resolve"):
            if self.library is None:
                return "no asset library provided"
            library = self.library
            missing = [a for a in self.video.assets if not library.resolves(a)]
            return f"unresolved assets: {', '.join(missing)}" if missing else ""
        if key == (Phase.NARRATION, "duration_in_range"):
            total = sum(self.duration(path) for path in self.files())
            return self.in_range(values, total)
        if key == (Phase.NARRATION, "no_long_silences"):
            limit = _fmt(_number(values["max_silence_s"]))
            for path in self.files():
                out = self.tools(
                    [
                        "ffmpeg",
                        "-hide_banner",
                        "-nostats",
                        "-i",
                        str(path),
                        "-af",
                        f"silencedetect=noise={SILENCE_NOISE_DB}dB:d={limit}",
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
        if key == (Phase.POST_PRODUCTION, "audio_levels"):
            target = _number(values["target_lufs"])
            out = self.tools(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-nostats",
                    "-i",
                    str(self.single()),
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
            if abs(lufs - target) <= LOUDNESS_TOLERANCE_LU:
                return ""
            return (
                f"loudness {lufs:.1f} LUFS, target {_fmt(target)} "
                f"±{_fmt(LOUDNESS_TOLERANCE_LU)} LU"
            )
        return NOT_DEFINED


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
) -> tuple[CheckResult, ...]:
    """One result per check of `phase`, for the video stored in `folder`.

    `verdicts` must come from the phase's signed, in-force approval only.
    """
    run = _Run(folder, video, phase, library, tools)
    mode = channel.media_checks if channel else None
    results: list[CheckResult] = []
    for check in spec(phase).checks:
        values = thresholds(channel, phase, check)
        if isinstance(values, CheckResult):
            results.append(values)
            continue
        if check.media and not (mode == "tool" and tools_enabled):
            results.append(_media_result(check, mode, verdicts or {}))
            continue
        try:
            reason = run.check(check, values)
        except ToolError as error:
            reason = str(error)
        results.append(CheckResult(check.id, not reason, reason))
    return tuple(results)
