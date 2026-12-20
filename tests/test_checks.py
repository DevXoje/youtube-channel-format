"""Executable phase checks: pass, fail, missing threshold and missing tool."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from channel_format import Channel, Phase, Video, VideoState
from channel_format.checks import (
    NO_TOOL_CHECK,
    ToolError,
    ToolMissingError,
    run_checks,
)
from channel_format.cli import main
from channel_format.contract import CONTRACT, CheckResult, checks_for

IMPLEMENTED = {
    (Phase.MEDIA, "assets_resolve"),
    (Phase.NARRATION, "duration_in_range"),
    (Phase.NARRATION, "no_long_silences"),
    (Phase.EXPORT, "resolution"),
    (Phase.EXPORT, "codec"),
    (Phase.EXPORT, "duration_in_range"),
    (Phase.POST_PRODUCTION, "audio_levels"),
}

FULL_THRESHOLDS: dict[str, dict[str, object]] = {
    "narration": {
        "min_duration_s": 10,
        "max_duration_s": 20,
        "max_silence_s": 2,
        "silence_threshold_db": -50,
    },
    "export": {
        "min_duration_s": 10,
        "max_duration_s": 20,
        "resolution": "1920x1080",
        "codec": "h264",
    },
    "post_production": {"target_lufs": -14, "lufs_tolerance": 1},
    "animation": {"max_sync_offset_ms": 100},
}


def channel(thresholds: dict[str, dict[str, object]] | None = None) -> Channel:
    return Channel.model_validate(
        {
            "format": 1,
            "prefix": "c",
            "id": "c",
            "name": "C",
            "media_checks": "tool",
            "contract": 4,
            "thresholds": FULL_THRESHOLDS if thresholds is None else thresholds,
        }
    )


def video(phase: Phase, files: tuple[str, ...] = ("a.wav",)) -> Video:
    return Video(
        id="v",
        title="V",
        phase=phase,
        state=VideoState.IN_PROGRESS,
        deliverables={phase: files},
        assets=("logo", "diagram"),
        approvals=(),
    )


def probe(duration: float, width: int = 1920, height: int = 1080, codec: str = "h264"):
    return json.dumps(
        {
            "streams": [
                {"codec_type": "audio", "codec_name": "aac"},
                {
                    "codec_type": "video",
                    "codec_name": codec,
                    "width": width,
                    "height": height,
                },
            ],
            "format": {"duration": str(duration)},
        }
    )


class FakeTools:
    """Canned ffprobe/ffmpeg output; `missing` names tools not installed."""

    def __init__(
        self,
        durations: dict[str, float] | None = None,
        silence: bool = False,
        lufs: float = -14.0,
        missing: tuple[str, ...] = (),
        **stream: object,
    ) -> None:
        self.durations = durations or {}
        self.silence = silence
        self.lufs = lufs
        self.missing = missing
        self.stream = stream
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> str:
        self.calls.append(list(argv))
        if argv[0] in self.missing:
            raise ToolMissingError(argv[0])
        target = Path(argv[argv.index("-i") + 1]).name if "-i" in argv else ""
        if argv[0] == "ffprobe":
            target = Path(argv[-1]).name
            return probe(self.durations.get(target, 15.0), **self.stream)  # type: ignore[arg-type]
        if any("silencedetect" in arg for arg in argv):
            return (
                f"[silencedetect] silence_start: 1.0\n"
                f"[silencedetect] silence_end: 4.5 | silence_duration: 3.5 {target}\n"
                if self.silence
                else "size=N/A\n"
            )
        return (
            "[Parsed_ebur128_0] Summary:\n\n  Integrated loudness:\n"
            f"    I:         {self.lufs:.1f} LUFS\n    Threshold: -24.0 LUFS\n"
        )


class Library:
    def __init__(self, *known: str) -> None:
        self.known = set(known)

    def resolves(self, asset_id: str) -> bool:
        return asset_id in self.known


def result(
    phase: Phase,
    check: str,
    tools: FakeTools | None = None,
    thresholds: dict[str, dict[str, object]] | None = None,
    files: tuple[str, ...] = ("a.wav",),
    library: Library | None = None,
    folder: Path = Path("/repo/videos/v"),
) -> CheckResult:
    results = run_checks(
        folder,
        channel(thresholds),
        video(phase, files),
        phase,
        library=library,
        tools=tools or FakeTools(),
        tools_enabled=True,
    )
    return next(r for r in results if r.check == check)


def without(phase: str, name: str) -> dict[str, dict[str, object]]:
    values = {p: dict(v) for p, v in FULL_THRESHOLDS.items()}
    del values[phase][name]
    return values


# assets_resolve


@pytest.fixture
def board(tmp_path: Path) -> Path:
    (tmp_path / "storyboard.md").write_text(
        "# Storyboard\n\n## s1 (Hook)\nassets: logo, chart\n"
    )
    return tmp_path


def test_assets_resolve_passes_when_every_asset_is_in_the_library(
    board: Path,
) -> None:
    library = Library("logo", "diagram", "chart")
    r = result(Phase.MEDIA, "assets_resolve", library=library, folder=board)
    assert r == CheckResult("assets_resolve", True, "")


def test_assets_resolve_checks_storyboard_and_video_assets(board: Path) -> None:
    r = result(Phase.MEDIA, "assets_resolve", library=Library("logo"), folder=board)
    assert r == CheckResult(
        "assets_resolve", False, "unresolved assets: chart, diagram"
    )


def test_assets_resolve_fails_without_a_storyboard(tmp_path: Path) -> None:
    r = result(Phase.MEDIA, "assets_resolve", library=Library("logo"), folder=tmp_path)
    assert r == CheckResult("assets_resolve", False, "missing storyboard.md")


def test_assets_resolve_fails_without_an_asset_library(board: Path) -> None:
    r = result(Phase.MEDIA, "assets_resolve", folder=board)
    assert r == CheckResult("assets_resolve", False, "no asset library provided")


# narration


def test_narration_duration_sums_every_audio_file() -> None:
    tools = FakeTools(durations={"a.wav": 6, "b.wav": 6})
    r = result(Phase.NARRATION, "duration_in_range", tools, files=("a.wav", "b.wav"))
    assert r == CheckResult("duration_in_range", True, "")


def test_narration_duration_fails_out_of_range() -> None:
    tools = FakeTools(durations={"a.wav": 25})
    r = result(Phase.NARRATION, "duration_in_range", tools)
    assert r == CheckResult("duration_in_range", False, "duration 25.0s outside 10-20s")


def test_narration_duration_missing_threshold() -> None:
    r = result(
        Phase.NARRATION,
        "duration_in_range",
        thresholds=without("narration", "max_duration_s"),
    )
    assert r == CheckResult(
        "duration_in_range",
        False,
        "missing threshold in channel.yaml: narration.max_duration_s",
    )


def test_narration_duration_missing_tool() -> None:
    r = result(Phase.NARRATION, "duration_in_range", FakeTools(missing=("ffprobe",)))
    assert r == CheckResult("duration_in_range", False, "tool not found: ffprobe")


def test_narration_without_deliverables_fails() -> None:
    r = result(Phase.NARRATION, "duration_in_range", files=())
    assert r == CheckResult(
        "duration_in_range", False, "no deliverables for narration in video.yaml"
    )


def test_no_long_silences_passes() -> None:
    tools = FakeTools()
    r = result(Phase.NARRATION, "no_long_silences", tools)
    assert r == CheckResult("no_long_silences", True, "")
    assert any("silencedetect=noise=-50dB:d=2" in a for a in tools.calls[-1])


def test_no_long_silences_fails() -> None:
    r = result(Phase.NARRATION, "no_long_silences", FakeTools(silence=True))
    assert r == CheckResult(
        "no_long_silences", False, "silence longer than 2s in a.wav"
    )


def test_no_long_silences_missing_threshold() -> None:
    r = result(
        Phase.NARRATION,
        "no_long_silences",
        thresholds=without("narration", "max_silence_s"),
    )
    assert r.reason == "missing threshold in channel.yaml: narration.max_silence_s"
    assert not r.passed


def test_no_long_silences_uses_the_silence_threshold() -> None:
    values = {p: dict(v) for p, v in FULL_THRESHOLDS.items()}
    values["narration"]["silence_threshold_db"] = -60
    tools = FakeTools()
    result(Phase.NARRATION, "no_long_silences", tools, thresholds=values)
    assert any("silencedetect=noise=-60dB:d=2" in a for a in tools.calls[-1])


def test_no_long_silences_missing_silence_threshold() -> None:
    r = result(
        Phase.NARRATION,
        "no_long_silences",
        thresholds=without("narration", "silence_threshold_db"),
    )
    assert r == CheckResult(
        "no_long_silences",
        False,
        "missing threshold in channel.yaml: narration.silence_threshold_db",
    )


def test_no_long_silences_missing_tool() -> None:
    r = result(Phase.NARRATION, "no_long_silences", FakeTools(missing=("ffmpeg",)))
    assert r == CheckResult("no_long_silences", False, "tool not found: ffmpeg")


# export


def test_export_checks_pass() -> None:
    results = run_checks(
        Path("/r"),
        channel(),
        video(Phase.EXPORT, ("final.mp4",)),
        Phase.EXPORT,
        tools=FakeTools(),
        tools_enabled=True,
    )
    assert results == (
        CheckResult("resolution", True, ""),
        CheckResult("codec", True, ""),
        CheckResult("duration_in_range", True, ""),
    )


def test_export_resolution_fails() -> None:
    r = result(
        Phase.EXPORT, "resolution", FakeTools(width=1280, height=720), files=("f.mp4",)
    )
    assert r == CheckResult(
        "resolution", False, "resolution 1280x720, expected 1920x1080"
    )


def test_export_codec_fails() -> None:
    r = result(Phase.EXPORT, "codec", FakeTools(codec="vp9"), files=("f.mp4",))
    assert r == CheckResult("codec", False, "codec vp9, expected h264")


def test_export_duration_fails() -> None:
    r = result(
        Phase.EXPORT,
        "duration_in_range",
        FakeTools(durations={"f.mp4": 5}),
        files=("f.mp4",),
    )
    assert r == CheckResult("duration_in_range", False, "duration 5.0s outside 10-20s")


@pytest.mark.parametrize("name", ["resolution", "codec"])
def test_export_missing_threshold(name: str) -> None:
    r = result(Phase.EXPORT, name, thresholds=without("export", name), files=("f",))
    assert r == CheckResult(
        name, False, f"missing threshold in channel.yaml: export.{name}"
    )


@pytest.mark.parametrize("name", ["resolution", "codec", "duration_in_range"])
def test_export_missing_tool(name: str) -> None:
    r = result(Phase.EXPORT, name, FakeTools(missing=("ffprobe",)), files=("f",))
    assert r == CheckResult(name, False, "tool not found: ffprobe")


def test_export_needs_exactly_one_video_file() -> None:
    r = result(Phase.EXPORT, "codec", files=("a.mp4", "b.mp4"))
    assert r == CheckResult(
        "codec", False, "export needs exactly one deliverable, found 2"
    )


def test_tool_failure_is_a_failing_check() -> None:
    def broken(argv: Sequence[str]) -> str:
        raise ToolError(f"{argv[0]} failed")

    results = run_checks(
        Path("/r"),
        channel(),
        video(Phase.EXPORT, ("f",)),
        Phase.EXPORT,
        tools=broken,
        tools_enabled=True,
    )
    assert {r.reason for r in results} == {"ffprobe failed"}


# post_production


@pytest.fixture
def post(tmp_path: Path) -> Path:
    (tmp_path / "post").mkdir()
    (tmp_path / "post" / "final.mp4").write_bytes(b"")
    return tmp_path


def test_audio_levels_pass_within_one_lu(post: Path) -> None:
    r = result(
        Phase.POST_PRODUCTION, "audio_levels", FakeTools(lufs=-14.8), folder=post
    )
    assert r == CheckResult("audio_levels", True, "")


def test_audio_levels_fail(post: Path) -> None:
    r = result(
        Phase.POST_PRODUCTION, "audio_levels", FakeTools(lufs=-18.0), folder=post
    )
    assert r == CheckResult(
        "audio_levels", False, "loudness -18.0 LUFS, target -14 ±1 LU"
    )


def test_audio_levels_missing_threshold(post: Path) -> None:
    r = result(
        Phase.POST_PRODUCTION,
        "audio_levels",
        thresholds={},
        folder=post,
    )
    assert r == CheckResult(
        "audio_levels",
        False,
        "missing threshold in channel.yaml: post_production.target_lufs, "
        "post_production.lufs_tolerance",
    )


def test_audio_levels_missing_tool(post: Path) -> None:
    r = result(
        Phase.POST_PRODUCTION,
        "audio_levels",
        FakeTools(missing=("ffmpeg",)),
        folder=post,
    )
    assert r == CheckResult("audio_levels", False, "tool not found: ffmpeg")


def test_audio_levels_reads_post_final_mp4(post: Path) -> None:
    tools = FakeTools()
    result(Phase.POST_PRODUCTION, "audio_levels", tools, folder=post)
    assert tools.calls[0][tools.calls[0].index("-i") + 1] == str(
        post / "post/final.mp4"
    )


def test_audio_levels_uses_the_lufs_tolerance(post: Path) -> None:
    values = {p: dict(v) for p, v in FULL_THRESHOLDS.items()}
    values["post_production"]["lufs_tolerance"] = 0.5
    r = result(
        Phase.POST_PRODUCTION,
        "audio_levels",
        FakeTools(lufs=-14.8),
        thresholds=values,
        folder=post,
    )
    assert r == CheckResult(
        "audio_levels", False, "loudness -14.8 LUFS, target -14 ±0.5 LU"
    )


def test_audio_levels_missing_tolerance(post: Path) -> None:
    r = result(
        Phase.POST_PRODUCTION,
        "audio_levels",
        thresholds=without("post_production", "lufs_tolerance"),
        folder=post,
    )
    assert r == CheckResult(
        "audio_levels",
        False,
        "missing threshold in channel.yaml: post_production.lufs_tolerance",
    )


def test_audio_levels_fails_without_post_final_mp4(tmp_path: Path) -> None:
    r = result(Phase.POST_PRODUCTION, "audio_levels", folder=tmp_path)
    assert r == CheckResult("audio_levels", False, "missing post/final.mp4")


# animation (manual only)


def test_synced_to_narration_has_no_tool_implementation() -> None:
    r = result(Phase.ANIMATION, "synced_to_narration")
    assert r == CheckResult("synced_to_narration", False, NO_TOOL_CHECK)


def test_synced_to_narration_missing_threshold() -> None:
    r = result(Phase.ANIMATION, "synced_to_narration", thresholds={})
    assert r == CheckResult(
        "synced_to_narration",
        False,
        "missing threshold in channel.yaml: animation.max_sync_offset_ms",
    )


def test_every_contract_check_reports_a_result() -> None:
    for item in CONTRACT:
        results = run_checks(
            Path("/r"),
            channel(),
            video(item.phase),
            item.phase,
            tools=FakeTools(),
            tools_enabled=True,
        )
        expected = checks_for(item.phase, channel())
        assert [r.check for r in results] == [c.id for c in expected]


def test_tools_run_on_files_inside_the_video_folder() -> None:
    tools = FakeTools()
    result(Phase.EXPORT, "codec", tools, files=("final.mp4",))
    assert tools.calls[0][-1] == "/repo/videos/v/final.mp4"


# CLI

FIXTURE = Path(__file__).parent / "fixtures" / "channel-repo"


def test_cli_check_prints_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["check", str(FIXTURE), "--video", "why-primes-matter"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0
    assert out == {
        "results": [
            {
                "video": "why-primes-matter",
                "phase": "script_review",
                "passed": True,
                "checks": [
                    {
                        "check": "no_blocking_findings",
                        "passed": True,
                        "pending": False,
                        "reason": "",
                    }
                ],
            }
        ],
        "issues": [],
    }


def test_cli_check_all_videos_and_explicit_phase(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["check", str(FIXTURE), "--phase", "post_publication"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [(r["video"], r["phase"], r["passed"]) for r in out["results"]] == [
        ("counting-infinity", "post_publication", True),
        ("why-primes-matter", "post_publication", True),
    ]


def test_cli_check_unknown_video(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["check", str(FIXTURE), "--video", "nope"])
    captured = capsys.readouterr()
    assert (code, captured.out, captured.err) == (1, "", "unknown video: nope\n")


def test_cli_check_rejects_unknown_phase(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["check", str(FIXTURE), "--phase", "nope"])
    assert exit_info.value.code == 2
    assert "invalid choice: 'nope'" in capsys.readouterr().err


def test_cli_check_export_without_deliverables_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(
        ["check", str(FIXTURE), "--video", "why-primes-matter", "--phase", "export"]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 1
    assert [c["reason"] for c in out["results"][0]["checks"]] == [
        "missing media_checks in channel.yaml",
        "missing media_checks in channel.yaml",
        "missing threshold in channel.yaml: export.min_duration_s, "
        "export.max_duration_s",
    ]


def test_default_tools_report_a_tool_missing_from_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    results = run_checks(
        tmp_path,
        channel(),
        video(Phase.EXPORT, ("f.mp4",)),
        Phase.EXPORT,
        tools_enabled=True,
    )
    assert {r.reason for r in results} == {"tool not found: ffprobe"}
