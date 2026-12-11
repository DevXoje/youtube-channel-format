"""Checks that read the deliverable formats of contract v3 (issue #15).

Each check gets pass, fail and missing threshold (when it reads one). None of
them runs an external tool, so "missing tool" does not apply; a missing
deliverable takes its place.
"""

import struct
import zlib
from pathlib import Path

import pytest

from channel_format import Channel, Phase, Video, VideoState
from channel_format.checks import run_checks
from channel_format.contract import CheckResult

THRESHOLDS: dict[str, dict[str, object]] = {
    "research": {"min_sources": 2},
    "script": {
        "min_duration_s": 10,
        "max_duration_s": 20,
        "words_per_minute": 60,
        "structure": ["hook", "body", "outro"],
    },
    "marketing": {
        "max_title_chars": 10,
        "max_description_chars": 20,
        "max_tags": 2,
        "thumbnail": "1280x720",
    },
}


def channel(thresholds: dict[str, dict[str, object]] | None = None) -> Channel:
    return Channel.model_validate(
        {
            "format": 1,
            "prefix": "c",
            "id": "c",
            "name": "C",
            "media_checks": "manual",
            "thresholds": THRESHOLDS if thresholds is None else thresholds,
        }
    )


def video(id: str = "v", phase: Phase = Phase.TOPIC_SELECTION) -> Video:
    return Video(
        id=id,
        title=id,
        phase=phase,
        state=VideoState.IN_PROGRESS,
        deliverables={},
        assets=("logo",),
        approvals=(),
    )


class Library:
    def __init__(self, *known: str) -> None:
        self.known = set(known)

    def resolves(self, asset_id: str) -> bool:
        return asset_id in self.known


def write(folder: Path, files: dict[str, str | bytes]) -> Path:
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)
    return folder


def check(
    folder: Path,
    phase: Phase,
    name: str,
    thresholds: dict[str, dict[str, object]] | None = None,
    library: Library | None = None,
    others: tuple[Video, ...] = (),
) -> CheckResult:
    results = run_checks(
        folder,
        channel(thresholds),
        video(folder.name, phase),
        phase,
        library=library,
        others=others,
    )
    return next(r for r in results if r.check == name)


def without(phase: str, name: str) -> dict[str, dict[str, object]]:
    values = {p: dict(v) for p, v in THRESHOLDS.items()}
    del values[phase][name]
    return values


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "videos" / "v"
    path.mkdir(parents=True)
    return path


# topic_selection

TOPIC = "---\ntopic: Primes\nangle: Why they matter\naudience: Teens\n---\nNotes.\n"


def test_required_fields_pass(folder: Path) -> None:
    write(folder, {"topic.md": TOPIC})
    r = check(folder, Phase.TOPIC_SELECTION, "required_fields")
    assert r == CheckResult("required_fields", True, "")


def test_required_fields_fail_on_missing_or_empty(folder: Path) -> None:
    write(folder, {"topic.md": "---\ntopic: Primes\nangle: ''\n---\n"})
    r = check(folder, Phase.TOPIC_SELECTION, "required_fields")
    assert r == CheckResult(
        "required_fields", False, "missing fields in topic.md: angle, audience"
    )


def test_required_fields_fail_without_frontmatter(folder: Path) -> None:
    write(folder, {"topic.md": "# Topic\n"})
    r = check(folder, Phase.TOPIC_SELECTION, "required_fields")
    assert r == CheckResult("required_fields", False, "topic.md has no frontmatter")


def test_required_fields_fail_without_topic_md(folder: Path) -> None:
    r = check(folder, Phase.TOPIC_SELECTION, "required_fields")
    assert r == CheckResult("required_fields", False, "missing topic.md")


def test_not_duplicate_passes_with_same_topic_and_other_angle(folder: Path) -> None:
    write(folder, {"topic.md": TOPIC})
    other = write(
        folder.parent / "w",
        {"topic.md": "---\ntopic: Primes\nangle: History\naudience: All\n---\n"},
    )
    r = check(
        folder,
        Phase.TOPIC_SELECTION,
        "not_duplicate",
        others=(video("v"), video(other.name)),
    )
    assert r == CheckResult("not_duplicate", True, "")


def test_not_duplicate_fails_on_same_topic_and_angle_normalized(folder: Path) -> None:
    write(folder, {"topic.md": TOPIC})
    write(
        folder.parent / "w",
        {"topic.md": "---\ntopic: '  PRIMES '\nangle: why   they Matter\n---\n"},
    )
    r = check(folder, Phase.TOPIC_SELECTION, "not_duplicate", others=(video("w"),))
    assert r == CheckResult("not_duplicate", False, "same topic and angle as w")


def test_not_duplicate_fails_without_topic_md(folder: Path) -> None:
    r = check(folder, Phase.TOPIC_SELECTION, "not_duplicate")
    assert r == CheckResult("not_duplicate", False, "missing topic.md")


# research

RESEARCH = (
    "# Research\n\n## Sources\n\n- [S1] https://example.test/a\n"
    "- [S2] Hardy, A Course of Pure Mathematics\n\n"
    "## Claims\n\n- claim: Primes are infinite [S1]\n- claim: Euclid knew [S1] [S2]\n"
)


def test_min_sources_passes(folder: Path) -> None:
    write(folder, {"research.md": RESEARCH})
    assert check(folder, Phase.RESEARCH, "min_sources").passed


def test_min_sources_fails(folder: Path) -> None:
    write(folder, {"research.md": RESEARCH})
    r = check(folder, Phase.RESEARCH, "min_sources", {"research": {"min_sources": 3}})
    assert r == CheckResult("min_sources", False, "2 sources, need at least 3")


def test_min_sources_counts_distinct_ids(folder: Path) -> None:
    write(folder, {"research.md": "## Sources\n- [S1] a\n- [S1] b\n"})
    r = check(folder, Phase.RESEARCH, "min_sources")
    assert r == CheckResult("min_sources", False, "1 sources, need at least 2")


def test_min_sources_missing_threshold(folder: Path) -> None:
    write(folder, {"research.md": RESEARCH})
    r = check(folder, Phase.RESEARCH, "min_sources", {})
    assert r == CheckResult(
        "min_sources", False, "missing threshold in channel.yaml: research.min_sources"
    )


def test_claims_cited_passes(folder: Path) -> None:
    write(folder, {"research.md": RESEARCH})
    assert check(folder, Phase.RESEARCH, "claims_cited").passed


def test_claims_cited_fails_on_missing_or_unknown_source(folder: Path) -> None:
    text = RESEARCH + "- claim: Uncited\n- claim: Ghost [S9]\n"
    write(folder, {"research.md": text})
    r = check(folder, Phase.RESEARCH, "claims_cited")
    assert r == CheckResult(
        "claims_cited", False, "claims without a source: Uncited; Ghost"
    )


@pytest.mark.parametrize(
    "text", ["## Sources\n- [S1] a\n", "## Sources\n- [S1] a\n## Claims\n\n"]
)
def test_claims_cited_fails_without_claims(folder: Path, text: str) -> None:
    write(folder, {"research.md": text})
    r = check(folder, Phase.RESEARCH, "claims_cited")
    assert r == CheckResult("claims_cited", False, "no claims in research.md")


def test_claims_cited_fails_without_research_md(folder: Path) -> None:
    r = check(folder, Phase.RESEARCH, "claims_cited")
    assert r == CheckResult("claims_cited", False, "missing research.md")


# script

SCRIPT = (
    "# Script\n\n## hook\none two three\n\n## body\nfour five six\n\n"
    "## outro\nseven\n## extra\neight nine ten eleven twelve\n"
)


def test_follows_structure_passes_with_extra_blocks(folder: Path) -> None:
    write(folder, {"script.md": SCRIPT})
    assert check(folder, Phase.SCRIPT, "follows_structure").passed


def test_follows_structure_fails_on_missing_block(folder: Path) -> None:
    write(folder, {"script.md": "## hook\na\n## outro\nb\n"})
    r = check(folder, Phase.SCRIPT, "follows_structure")
    assert r == CheckResult("follows_structure", False, "missing blocks: body")


def test_follows_structure_fails_out_of_order(folder: Path) -> None:
    write(folder, {"script.md": "## body\na\n## hook\nb\n## outro\nc\n"})
    r = check(folder, Phase.SCRIPT, "follows_structure")
    assert r == CheckResult(
        "follows_structure", False, "blocks out of order, expected hook, body, outro"
    )


def test_follows_structure_missing_threshold(folder: Path) -> None:
    write(folder, {"script.md": SCRIPT})
    r = check(folder, Phase.SCRIPT, "follows_structure", without("script", "structure"))
    assert r == CheckResult(
        "follows_structure",
        False,
        "missing threshold in channel.yaml: script.structure",
    )


def test_script_duration_passes(folder: Path) -> None:
    write(folder, {"script.md": SCRIPT})  # 12 words at 60 wpm = 12 s
    assert check(folder, Phase.SCRIPT, "duration_in_range").passed


def test_script_duration_fails(folder: Path) -> None:
    write(folder, {"script.md": "## hook\none two three\n"})
    r = check(folder, Phase.SCRIPT, "duration_in_range")
    assert r == CheckResult(
        "duration_in_range", False, "estimated duration 3.0s outside 10-20s"
    )


def test_script_duration_missing_threshold(folder: Path) -> None:
    write(folder, {"script.md": SCRIPT})
    r = check(
        folder, Phase.SCRIPT, "duration_in_range", without("script", "words_per_minute")
    )
    assert r == CheckResult(
        "duration_in_range",
        False,
        "missing threshold in channel.yaml: script.words_per_minute",
    )


# script_review


def test_no_blocking_findings_passes_with_major_and_minor(folder: Path) -> None:
    write(folder, {"review.md": "## Findings\n- [major] a\n- [minor] b\n"})
    assert check(folder, Phase.SCRIPT_REVIEW, "no_blocking_findings").passed


def test_no_blocking_findings_fails(folder: Path) -> None:
    write(folder, {"review.md": "## Findings\n- [blocking] wrong date\n- [minor] b\n"})
    r = check(folder, Phase.SCRIPT_REVIEW, "no_blocking_findings")
    assert r == CheckResult("no_blocking_findings", False, "1 blocking findings")


def test_no_blocking_findings_fails_without_review_md(folder: Path) -> None:
    r = check(folder, Phase.SCRIPT_REVIEW, "no_blocking_findings")
    assert r == CheckResult("no_blocking_findings", False, "missing review.md")


# storyboard

BOARD = (
    "# Storyboard\n\n## s1 (hook)\nassets: logo\n\n## s2 (body)\nassets: chart, logo\n"
    "\n## s3 (body)\nassets: chart\n\n## s4 (outro)\nassets:\n"
)
BLOCKS = "## hook\na\n## body\nb\n## outro\nc\n"


def test_script_coverage_passes(folder: Path) -> None:
    write(folder, {"script.md": BLOCKS, "storyboard.md": BOARD})
    assert check(folder, Phase.STORYBOARD, "script_coverage").passed


def test_script_coverage_fails_on_uncovered_block(folder: Path) -> None:
    write(folder, {"script.md": BLOCKS, "storyboard.md": "## s1 (hook)\nassets: a\n"})
    r = check(folder, Phase.STORYBOARD, "script_coverage")
    assert r == CheckResult(
        "script_coverage", False, "blocks without a scene: body, outro"
    )


def test_script_coverage_fails_out_of_order(folder: Path) -> None:
    board = (
        "## s1 (body)\nassets: a\n## s2 (hook)\nassets: a\n## s3 (outro)\nassets: a\n"
    )
    write(folder, {"script.md": BLOCKS, "storyboard.md": board})
    r = check(folder, Phase.STORYBOARD, "script_coverage")
    assert r == CheckResult(
        "script_coverage", False, "scenes do not follow the script order"
    )


def test_script_coverage_fails_on_unknown_block(folder: Path) -> None:
    write(
        folder,
        {"script.md": BLOCKS, "storyboard.md": BOARD + "## s5 (coda)\nassets: a\n"},
    )
    r = check(folder, Phase.STORYBOARD, "script_coverage")
    assert r == CheckResult("script_coverage", False, "scenes for unknown blocks: s5")


def test_script_coverage_fails_on_malformed_scene(folder: Path) -> None:
    write(folder, {"script.md": BLOCKS, "storyboard.md": "## s1 (hook)\nno assets\n"})
    r = check(folder, Phase.STORYBOARD, "script_coverage")
    assert r == CheckResult("script_coverage", False, "scene s1 has no assets line")


def test_scene_assets_passes(folder: Path) -> None:
    write(folder, {"storyboard.md": BOARD})
    r = check(
        folder, Phase.STORYBOARD, "scene_assets", library=Library("logo", "chart")
    )
    assert r == CheckResult("scene_assets", True, "")


def test_scene_assets_fails_on_unknown_asset(folder: Path) -> None:
    write(folder, {"storyboard.md": BOARD})
    r = check(folder, Phase.STORYBOARD, "scene_assets", library=Library("logo"))
    assert r == CheckResult("scene_assets", False, "unresolved assets: chart")


def test_scene_assets_fails_without_library(folder: Path) -> None:
    write(folder, {"storyboard.md": BOARD})
    r = check(folder, Phase.STORYBOARD, "scene_assets")
    assert r == CheckResult("scene_assets", False, "no asset library provided")


# narration


def test_scenes_covered_passes_with_wav_or_mp3(folder: Path) -> None:
    write(
        folder,
        {
            "storyboard.md": BOARD,
            "narration/s1.wav": b"",
            "narration/s2.mp3": b"",
            "narration/s3.wav": b"",
            "narration/s4.wav": b"",
        },
    )
    assert check(folder, Phase.NARRATION, "scenes_covered").passed


def test_scenes_covered_fails(folder: Path) -> None:
    write(folder, {"storyboard.md": BOARD, "narration/s1.wav": b"", "s2.wav": b""})
    r = check(folder, Phase.NARRATION, "scenes_covered")
    assert r == CheckResult(
        "scenes_covered", False, "scenes without narration: s2, s3, s4"
    )


def test_scenes_covered_fails_without_storyboard(folder: Path) -> None:
    r = check(folder, Phase.NARRATION, "scenes_covered")
    assert r == CheckResult("scenes_covered", False, "missing storyboard.md")


def test_scenes_covered_refuses_scene_ids_leaving_the_folder(folder: Path) -> None:
    write(folder, {"storyboard.md": "## ../../x (hook)\nassets: a\n"})
    r = check(folder, Phase.NARRATION, "scenes_covered")
    assert r == CheckResult(
        "scenes_covered", False, "narration/../../x.wav is outside the video folder"
    )


def test_script_coverage_fails_when_scenes_interleave(folder: Path) -> None:
    board = (
        "## s1 (hook)\nassets: a\n## s2 (body)\nassets: a\n## s3 (hook)\nassets: a\n"
    )
    write(
        folder,
        {"script.md": BLOCKS, "storyboard.md": board + "## s4 (outro)\nassets: a\n"},
    )
    r = check(folder, Phase.STORYBOARD, "script_coverage")
    assert r == CheckResult(
        "script_coverage", False, "scenes do not follow the script order"
    )


# post_production

MUSIC = (
    "tracks:\n  - title: Intro\n    source: library\n    license: CC-BY 4.0\n"
    "  - title: Outro\n    source: own\n    license: owned\n"
)


def test_music_licensed_passes(folder: Path) -> None:
    write(folder, {"music.yaml": MUSIC})
    assert check(folder, Phase.POST_PRODUCTION, "music_licensed").passed


def test_music_licensed_fails_on_empty_or_missing_license(folder: Path) -> None:
    text = MUSIC + "  - title: Bed\n    source: x\n    license: ''\n  - title: Sting\n"
    write(folder, {"music.yaml": text})
    r = check(folder, Phase.POST_PRODUCTION, "music_licensed")
    assert r == CheckResult(
        "music_licensed", False, "tracks without a license: Bed, Sting"
    )


@pytest.mark.parametrize("text", ["title: x\n", "tracks: []\n"])
def test_music_licensed_fails_without_tracks(folder: Path, text: str) -> None:
    write(folder, {"music.yaml": text})
    r = check(folder, Phase.POST_PRODUCTION, "music_licensed")
    assert r == CheckResult("music_licensed", False, "no tracks in music.yaml")


def test_music_licensed_fails_without_music_yaml(folder: Path) -> None:
    r = check(folder, Phase.POST_PRODUCTION, "music_licensed")
    assert r == CheckResult("music_licensed", False, "missing music.yaml")


# marketing

MARKETING = "title: Primes\ndescription: Why primes\ntags: [math, primes]\n"


def png(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunk = b"IHDR" + ihdr
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", len(ihdr))
        + chunk
        + struct.pack(">I", zlib.crc32(chunk))
    )


def test_length_limits_pass(folder: Path) -> None:
    write(folder, {"marketing.yaml": MARKETING})
    assert check(folder, Phase.MARKETING, "length_limits").passed


def test_length_limits_fail(folder: Path) -> None:
    text = "title: Prime numbers\ndescription: Short\ntags: [a, b, c]\n"
    write(folder, {"marketing.yaml": text})
    r = check(folder, Phase.MARKETING, "length_limits")
    assert r == CheckResult(
        "length_limits", False, "title chars 13, max 10; tags 3, max 2"
    )


def test_length_limits_missing_threshold(folder: Path) -> None:
    write(folder, {"marketing.yaml": MARKETING})
    r = check(
        folder, Phase.MARKETING, "length_limits", without("marketing", "max_tags")
    )
    assert r == CheckResult(
        "length_limits", False, "missing threshold in channel.yaml: marketing.max_tags"
    )


def test_length_limits_fail_without_marketing_yaml(folder: Path) -> None:
    r = check(folder, Phase.MARKETING, "length_limits")
    assert r == CheckResult("length_limits", False, "missing marketing.yaml")


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_valid_thumbnail_passes_with_default_path(
    folder: Path, size: tuple[int, int]
) -> None:
    write(folder, {"marketing.yaml": MARKETING, "thumbnail.png": png(*size)})
    assert check(folder, Phase.MARKETING, "valid_thumbnail").passed


def test_valid_thumbnail_reads_the_declared_path(folder: Path) -> None:
    text = MARKETING + "thumbnail: art/thumb.png\n"
    write(folder, {"marketing.yaml": text, "art/thumb.png": png(1280, 720)})
    assert check(folder, Phase.MARKETING, "valid_thumbnail").passed


def test_valid_thumbnail_fails_when_small(folder: Path) -> None:
    write(folder, {"marketing.yaml": MARKETING, "thumbnail.png": png(640, 360)})
    r = check(folder, Phase.MARKETING, "valid_thumbnail")
    assert r == CheckResult(
        "valid_thumbnail", False, "thumbnail 640x360 smaller than 1280x720"
    )


def test_valid_thumbnail_fails_when_not_16_9(folder: Path) -> None:
    write(folder, {"marketing.yaml": MARKETING, "thumbnail.png": png(1280, 960)})
    r = check(folder, Phase.MARKETING, "valid_thumbnail")
    assert r == CheckResult("valid_thumbnail", False, "thumbnail 1280x960 is not 16:9")


def test_valid_thumbnail_fails_when_not_png(folder: Path) -> None:
    write(folder, {"marketing.yaml": MARKETING, "thumbnail.png": b"GIF89a..."})
    r = check(folder, Phase.MARKETING, "valid_thumbnail")
    assert r == CheckResult("valid_thumbnail", False, "thumbnail.png is not a PNG")


def test_valid_thumbnail_refuses_paths_outside_the_folder(folder: Path) -> None:
    write(folder.parent, {"x.png": png(1280, 720)})
    write(folder, {"marketing.yaml": MARKETING + "thumbnail: ../x.png\n"})
    r = check(folder, Phase.MARKETING, "valid_thumbnail")
    assert r == CheckResult(
        "valid_thumbnail", False, "../x.png is outside the video folder"
    )


def test_valid_thumbnail_missing_threshold(folder: Path) -> None:
    write(folder, {"marketing.yaml": MARKETING, "thumbnail.png": png(1280, 720)})
    r = check(
        folder, Phase.MARKETING, "valid_thumbnail", without("marketing", "thumbnail")
    )
    assert r == CheckResult(
        "valid_thumbnail",
        False,
        "missing threshold in channel.yaml: marketing.thumbnail",
    )


def test_valid_thumbnail_refuses_symlink_outside(folder: Path, tmp_path: Path) -> None:
    (tmp_path / "out.png").write_bytes(png(1920, 1080))
    write(folder, {"marketing.yaml": MARKETING})
    (folder / "thumbnail.png").symlink_to(tmp_path / "out.png")
    r = check(folder, Phase.MARKETING, "valid_thumbnail")
    assert r == CheckResult(
        "valid_thumbnail", False, "thumbnail.png is outside the video folder"
    )


# publication


def test_video_id_recorded_passes(folder: Path) -> None:
    text = "youtube_id: dQw4w9WgXc_\npublished_at: '2026-12-10T10:00:00Z'\n"
    write(folder, {"publication.yaml": text})
    assert check(folder, Phase.PUBLICATION, "video_id_recorded").passed


@pytest.mark.parametrize("value", ["short", "dQw4w9WgXc_!", "dQw4w9WgXc_x"])
def test_video_id_recorded_fails_when_malformed(folder: Path, value: str) -> None:
    write(folder, {"publication.yaml": f"youtube_id: '{value}'\n"})
    r = check(folder, Phase.PUBLICATION, "video_id_recorded")
    assert r == CheckResult(
        "video_id_recorded", False, "malformed youtube_id in publication.yaml"
    )


def test_video_id_recorded_fails_when_absent(folder: Path) -> None:
    write(folder, {"publication.yaml": "published_at: '2026-12-10'\n"})
    r = check(folder, Phase.PUBLICATION, "video_id_recorded")
    assert r == CheckResult(
        "video_id_recorded", False, "no youtube_id in publication.yaml"
    )


def test_video_id_recorded_fails_without_publication_yaml(folder: Path) -> None:
    r = check(folder, Phase.PUBLICATION, "video_id_recorded")
    assert r == CheckResult("video_id_recorded", False, "missing publication.yaml")
