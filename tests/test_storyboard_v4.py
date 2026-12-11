"""Storyboard deliverables of phase contract v4 (#32): storyboard.json and images/."""

import json
import os
from pathlib import Path

import pytest
from tests.test_format_checks import THRESHOLDS, Library, png, write

from channel_format.checks import run_checks
from channel_format.contract import CheckResult, evaluate
from channel_format.formats import (
    MAX_PANEL_IMAGE_BYTES,
    MAX_STORYBOARD_JSON_BYTES,
)
from channel_format.repo import Channel, Phase, Video, VideoState

SB = Phase.STORYBOARD
SCRIPT = "## hook\none two\n\n## body\nthree four\n"
BOARD = "## s1 (hook)\nassets: logo\n\n## s2 (body)\nassets: logo, sieve\n"
LIB = Library("logo", "sieve")
LIMITS: dict[str, dict[str, object]] = {
    **THRESHOLDS,
    "storyboard": {"min_duration_s": 10, "max_duration_s": 20},
}


def channel(contract: int | None, limits: dict[str, dict[str, object]]) -> Channel:
    data: dict[str, object] = {
        "format": 1,
        "prefix": "c",
        "id": "c",
        "name": "C",
        "thresholds": limits,
    }
    if contract is not None:
        data["contract"] = contract
    return Channel.model_validate(data)


def results(
    folder: Path,
    contract: int | None = 4,
    limits: dict[str, dict[str, object]] | None = None,
) -> dict[str, CheckResult]:
    video = Video(
        id="v",
        title="v",
        phase=SB,
        state=VideoState.IN_PROGRESS,
        deliverables={},
        assets=(),
        approvals=(),
    )
    found = run_checks(
        folder,
        channel(contract, LIMITS if limits is None else limits),
        video,
        SB,
        library=LIB,
    )
    return {r.check: r for r in found}


def check(
    folder: Path,
    phase: Phase,
    name: str,
    thresholds: dict[str, dict[str, object]] | None = None,
    library: Library | None = None,
) -> CheckResult:
    assert (phase, library) == (SB, LIB)
    return results(folder, 4, thresholds)[name]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "videos" / "v"
    path.mkdir(parents=True)
    return path


def panel(id: str, block: str, assets: list[str], **extra: object) -> dict[str, object]:
    return {
        "id": id,
        "block": block,
        "narration": f"say {id}",
        "duration_s": 6,
        "assets": assets,
        **extra,
    }


def panels(*items: dict[str, object]) -> str:
    return json.dumps({"panels": list(items)})


GOOD = panels(
    panel("s1", "hook", ["logo"], transition="cut", image="images/s1.png"),
    panel("s2", "body", ["logo", "sieve"], shot="wide", caption="c", notes=""),
)


def board(folder: Path, data: str | bytes = GOOD, **files: str | bytes) -> Path:
    return write(
        folder,
        {
            "script.md": SCRIPT,
            "storyboard.md": BOARD,
            "storyboard.json": data,
            "images/s1.png": png(16, 9),
            **files,
        },
    )


def run(folder: Path, name: str) -> CheckResult:
    return check(folder, SB, name, thresholds=LIMITS, library=LIB)


def test_v4_storyboard_passes_every_check(folder: Path) -> None:
    board(folder)
    for name in (
        "script_coverage",
        "scene_assets",
        "panels_match",
        "panel_images",
        "duration_in_range",
    ):
        assert run(folder, name) == CheckResult(name, True, "")


def test_missing_storyboard_json_fails_panels_match(folder: Path) -> None:
    board(folder)
    (folder / "storyboard.json").unlink()
    assert run(folder, "panels_match") == CheckResult(
        "panels_match", False, "missing storyboard.json"
    )


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        ("{", "malformed storyboard.json"),
        ("[]", "storyboard.json must be an object with panels"),
        ('{"panels": [], "x": 1}', "storyboard.json must be an object with panels"),
        ('{"panels": [], "panels": []}', "malformed storyboard.json"),
        ("[" * 100_000 + "]" * 100_000, "malformed storyboard.json"),
        (b"\xff\xfe", "storyboard.json is not valid UTF-8"),
    ],
)
def test_malformed_storyboard_json_fails(
    folder: Path, data: str | bytes, reason: str
) -> None:
    board(folder, data)
    result = run(folder, "panels_match")
    assert not result.passed
    assert result.reason.startswith(reason)


def test_huge_storyboard_json_is_refused_without_parsing(folder: Path) -> None:
    board(folder, " " * (MAX_STORYBOARD_JSON_BYTES + 1))
    assert run(folder, "panels_match") == CheckResult(
        "panels_match",
        False,
        f"storyboard.json is larger than {MAX_STORYBOARD_JSON_BYTES} bytes",
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"duration_s": None}, "panel s1: duration_s must be a positive number"),
        ({"duration_s": 0}, "panel s1: duration_s must be a positive number"),
        ({"duration_s": True}, "panel s1: duration_s must be a positive number"),
        ({"duration_s": "6"}, "panel s1: duration_s must be a positive number"),
        ({"transition": "wipe"}, "panel s1: transition must be cut, fade or dissolve"),
        ({"color": "red"}, "panel s1: unknown key color"),
        ({"assets": "logo"}, "panel s1: assets must be a list of strings"),
        ({"image": "../../x.png"}, "panel s1: image must be images/s1.png"),
        ({"image": "/etc/passwd"}, "panel s1: image must be images/s1.png"),
        ({"image": "images/s2.png"}, "panel s1: image must be images/s1.png"),
    ],
)
def test_invalid_panel_fails(
    folder: Path, change: dict[str, object], reason: str
) -> None:
    first = panel("s1", "hook", ["logo"])
    first.update(change)
    if change.get("duration_s", 1) is None:
        del first["duration_s"]
    board(folder, panels(first, panel("s2", "body", ["logo", "sieve"])))
    assert run(folder, "panels_match") == CheckResult("panels_match", False, reason)


def test_panel_id_with_path_separator_is_refused(folder: Path) -> None:
    bad = panel("../x", "hook", ["logo"], image="images/../x.png")
    board(folder, panels(bad))
    result = run(folder, "panel_images")
    assert result == CheckResult(
        "panel_images", False, "panel ../x: id must be [A-Za-z0-9_-], up to 64"
    )


def test_duplicate_panel_ids_fail(folder: Path) -> None:
    board(folder, panels(panel("s1", "hook", ["logo"]), panel("s1", "body", [])))
    assert run(folder, "panels_match") == CheckResult(
        "panels_match", False, "duplicate panel id s1"
    )


@pytest.mark.parametrize(
    ("items", "reason"),
    [
        (
            [panel("s2", "body", ["logo", "sieve"]), panel("s1", "hook", ["logo"])],
            "panel 1 is s2 (body), storyboard.md has s1 (hook)",
        ),
        (
            [panel("s1", "hook", ["logo"]), panel("s2", "outro", ["logo", "sieve"])],
            "panel 2 is s2 (outro), storyboard.md has s2 (body)",
        ),
        (
            [panel("s1", "hook", ["logo"]), panel("s2", "body", ["logo"])],
            "panel s2 assets logo differ from storyboard.md: logo, sieve",
        ),
        (
            [panel("s1", "hook", ["logo"])],
            "storyboard.json has 1 panels, storyboard.md has 2 scenes",
        ),
    ],
)
def test_panels_must_match_storyboard_md(
    folder: Path, items: list[dict[str, object]], reason: str
) -> None:
    board(folder, panels(*items))
    assert run(folder, "panels_match") == CheckResult("panels_match", False, reason)


def test_missing_panel_image_fails(folder: Path) -> None:
    board(folder)
    (folder / "images" / "s1.png").unlink()
    assert run(folder, "panel_images") == CheckResult(
        "panel_images", False, "missing images/s1.png"
    )


def test_invalid_png_fails(folder: Path) -> None:
    board(folder, **{"images/s1.png": b"GIF89a not a png at all......"})
    assert run(folder, "panel_images") == CheckResult(
        "panel_images", False, "images/s1.png is not a PNG"
    )


def test_huge_png_fails(folder: Path) -> None:
    big = png(16, 9) + b"\0" * MAX_PANEL_IMAGE_BYTES
    board(folder, **{"images/s1.png": big})
    assert run(folder, "panel_images") == CheckResult(
        "panel_images",
        False,
        f"images/s1.png is larger than {MAX_PANEL_IMAGE_BYTES} bytes",
    )


def test_panel_image_symlink_out_of_folder_fails(folder: Path) -> None:
    board(folder)
    outside = folder.parent / "secret.png"
    outside.write_bytes(png(1, 1))
    target = folder / "images" / "s1.png"
    target.unlink()
    os.symlink(outside, target)
    assert run(folder, "panel_images") == CheckResult(
        "panel_images", False, "images/s1.png is outside the video folder"
    )


def test_storyboard_duration_out_of_range_fails(folder: Path) -> None:
    board(folder)
    short: dict[str, dict[str, object]] = {
        "storyboard": {"min_duration_s": 13, "max_duration_s": 20}
    }
    result = check(folder, SB, "duration_in_range", {**LIMITS, **short}, LIB)
    assert result == CheckResult(
        "duration_in_range", False, "duration 12.0s outside 13-20s"
    )


def test_storyboard_duration_without_threshold_fails(folder: Path) -> None:
    board(folder)
    result = check(folder, SB, "duration_in_range", THRESHOLDS, LIB)
    assert not result.passed
    assert "min_duration_s" in result.reason


def test_panel_id_with_trailing_newline_is_refused(folder: Path) -> None:
    board(folder, panels(panel("s1\n", "hook", ["logo"])))
    assert run(folder, "panels_match").reason.startswith("panel s1\n: id must be")


@pytest.mark.parametrize("raw", ["1" + "0" * 400, "1e400", "-1e400"])
def test_huge_duration_is_a_format_error_not_a_crash(folder: Path, raw: str) -> None:
    body = (
        '{"panels": [{"id": "s1", "block": "hook", "narration": "", '
        f'"duration_s": {raw}, "assets": ["logo"]}}]}}'
    )
    board(folder, body)
    assert run(folder, "panels_match") == CheckResult(
        "panels_match", False, "panel s1: duration_s must be a positive number"
    )


@pytest.mark.parametrize("link", ["images/s1.png", "storyboard.json", "images"])
def test_symlink_inside_the_folder_is_refused(folder: Path, link: str) -> None:
    """A symlink would let the agent change content without touching the bound
    paths, so the approval would not expire."""
    board(folder)
    target = folder / link
    moved = folder / f"real-{link.replace('/', '-')}"
    target.rename(moved)
    os.symlink(moved.relative_to(target.parent, walk_up=True), target)
    name = "images/s1.png" if link == "images" else link
    check_name = "panels_match" if link == "storyboard.json" else "panel_images"
    assert run(folder, check_name) == CheckResult(
        check_name, False, f"{name} is a symlink"
    )


V3_NAMES = ["script_coverage", "scene_assets"]


@pytest.mark.parametrize("contract", [None, 3])
def test_v3_channel_without_storyboard_json_checks_as_before(
    folder: Path, contract: int | None
) -> None:
    write(folder, {"script.md": SCRIPT, "storyboard.md": BOARD})
    found = results(folder, contract, THRESHOLDS)
    assert list(found) == V3_NAMES
    assert all(r.passed for r in found.values())
    channel_v3 = channel(contract, THRESHOLDS)
    assert [r.check for r in evaluate(channel_v3, SB, found.values())] == V3_NAMES


def test_v4_channel_without_storyboard_json_fails(folder: Path) -> None:
    write(folder, {"script.md": SCRIPT, "storyboard.md": BOARD})
    found = results(folder, 4)
    assert list(found) == [
        *V3_NAMES,
        "panels_match",
        "panel_images",
        "duration_in_range",
    ]
    assert found["panels_match"] == CheckResult(
        "panels_match", False, "missing storyboard.json"
    )
    v4 = channel(4, LIMITS)
    passing = [CheckResult(n, True, "") for n in V3_NAMES]
    outcome = {r.check: r.passed for r in evaluate(v4, SB, passing)}
    assert outcome["panels_match"] is False


def test_unknown_contract_version_is_refused() -> None:
    with pytest.raises(ValueError):
        channel(5, THRESHOLDS)
