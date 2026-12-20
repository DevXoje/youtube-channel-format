"""Each phase approval binds the files its checks read (#32).

The `deliverables` listing of `video.yaml` is unsigned: it can add bound files
but never remove the fixed files the phase's checks read (S6). `video.yaml`
itself is not bound, so advancing the phase expires nothing (L4). `check`
reports Git tree entries that fold onto a file it reads (S7).
"""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from tests.gitkeys import git
from tests.test_exact_files import STORYBOARD_FILES, VIDEO, World
from tests.test_format_checks import RESEARCH, TOPIC, Library, png, write
from tests.test_storyboard_v4 import BOARD, SCRIPT

from channel_format import formats
from channel_format.checks import run_checks
from channel_format.cli import main
from channel_format.contract import contract_document
from channel_format.repo import PHASES, Channel, Phase, Video, VideoState
from channel_format.verify import verify_approvals


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def _relist(world: World, phase: str, old: str, names: list[str] | None) -> None:
    """Replace the `video.yaml` listing of `phase` (None drops the phase)."""
    path = world.folder / "video.yaml"
    rows = (
        ""
        if names is None
        else f"  {phase}:\n" + "".join(f"    - {name}\n" for name in names)
    )
    text = path.read_text()
    block = f"  {phase}:\n    - {old}\n"
    assert block in text
    path.write_text(text.replace(block, rows, 1))


def _in_force(world: World) -> set[Phase]:
    return set(verify_approvals(world.clone, VIDEO, world.pins).in_force)


# S6: the listing can add bound files but never remove the fixed ones.


@pytest.mark.parametrize("listing", [["topic.md"], None])
def test_unlisted_script_md_still_binds_the_script_approval(
    world: World, listing: list[str] | None
) -> None:
    _relist(world, "script", "script.md", listing)
    world.approve("script")
    assert Phase.SCRIPT in _in_force(world)
    world.edit("script.md")
    assert Phase.SCRIPT not in _in_force(world)


@pytest.mark.parametrize("contract", [3, 4])
@pytest.mark.parametrize("listing", [["topic.md"], None])
@pytest.mark.parametrize("edited", ["storyboard.md", "script.md"])
def test_unlisted_storyboard_files_still_bind_the_storyboard_approval(
    world: World, contract: int, listing: list[str] | None, edited: str
) -> None:
    """`script_coverage` reads `script.md` and `storyboard.md` on v3 and v4."""
    if contract == 4:
        world.contract_4()
        write(world.folder, dict(STORYBOARD_FILES))
    else:
        write(world.folder, {"storyboard.md": BOARD})
    if listing is not None:
        world.list_deliverables("storyboard", listing)
    world.approve("storyboard")
    assert Phase.STORYBOARD in _in_force(world)
    world.edit(edited)
    assert Phase.STORYBOARD not in _in_force(world)


def test_relisting_deliverables_keeps_the_approval_until_script_md_changes(
    world: World,
) -> None:
    world.approve("script")
    _relist(world, "script", "script.md", ["topic.md"])
    world.edit("video.yaml")
    assert Phase.SCRIPT in _in_force(world)
    world.edit("script.md")
    assert Phase.SCRIPT not in _in_force(world)


def test_advancing_the_phase_in_video_yaml_expires_no_approval(
    world: World,
) -> None:
    """Owner decision L4: `video.yaml` is not bound, so the agent advancing
    `phase`/`state` and listing the next phase's deliverables keeps the
    approval it advanced on."""
    world.approve("script_review")
    assert Phase.SCRIPT_REVIEW in _in_force(world)
    path = world.folder / "video.yaml"
    path.write_text(
        path.read_text()
        .replace("phase: script_review", "phase: storyboard")
        .replace("state: awaiting_approval", "state: pending")
    )
    write(world.folder, {"storyboard.md": BOARD})
    world.list_deliverables("storyboard", ["storyboard.md"])
    world.edit("video.yaml")
    assert Phase.SCRIPT_REVIEW in _in_force(world)


def test_an_approval_with_no_bound_file_never_counts(world: World) -> None:
    """`export` binds `export/`; with no such folder, nothing is bound."""
    world.approve("export")
    assert Phase.EXPORT not in _in_force(world)


def test_editing_a_file_no_check_reads_keeps_the_approval(world: World) -> None:
    """Preserve: only bound files expire an approval."""
    world.approve("script")
    world.edit("research.md")
    world.edit("topic.md")
    assert Phase.SCRIPT in _in_force(world)


def test_every_file_a_check_reads_is_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One source of truth: every path the checks open through the shared
    reader is a bound file (or below a bound folder) of the phase."""
    from channel_format.checks import bound_files

    root = tmp_path / "videos"
    folder = root / "v"
    write(root / "o", {"topic.md": TOPIC.replace("Primes", "Other")})
    write(
        folder,
        {
            "topic.md": TOPIC,
            "research.md": RESEARCH,
            "script.md": SCRIPT,
            "review.md": "## Findings\n- [minor] tone\n",
            **STORYBOARD_FILES,
            "narration/s1.wav": b"RIFF",
            "narration/s2.wav": b"RIFF",
            "renders/s1.mp4": b"mp4",
            "export/final.mp4": b"mp4",
            "post/final.mp4": b"mp4",
            "music.yaml": "tracks:\n  - title: a\n    license: cc-by\n",
            "marketing.yaml": (
                "title: t\ndescription: d\ntags:\n  - a\nthumbnail: art/thumb.png\n"
            ),
            "art/thumb.png": png(1280, 720),
            "publication.yaml": "youtube_id: abcdefghijk\n",
        },
    )
    video = Video(
        id="v",
        title="v",
        phase=Phase.TOPIC_SELECTION,
        state=VideoState.IN_PROGRESS,
        deliverables={
            Phase.NARRATION: ("narration/s1.wav", "narration/s2.wav"),
            Phase.ANIMATION: ("renders/s1.mp4",),
            Phase.EXPORT: ("export/final.mp4",),
        },
        assets=("logo",),
        approvals=(),
    )
    other = Video(
        id="o",
        title="o",
        phase=Phase.TOPIC_SELECTION,
        state=VideoState.IN_PROGRESS,
        deliverables={},
        assets=(),
        approvals=(),
    )
    duration: dict[str, object] = {"min_duration_s": 1, "max_duration_s": 99}
    limits: dict[str, dict[str, object]] = {
        "research": {"min_sources": 1},
        "script": {**duration, "words_per_minute": 60, "structure": ["hook"]},
        "storyboard": duration,
        "narration": {**duration, "max_silence_s": 2, "silence_threshold_db": -50},
        "animation": {"max_sync_offset_ms": 100},
        "export": {**duration, "resolution": "1920x1080", "codec": "h264"},
        "post_production": {"target_lufs": -14, "lufs_tolerance": 1},
        "marketing": {
            "max_title_chars": 9,
            "max_description_chars": 9,
            "max_tags": 2,
            "thumbnail": "1280x720",
        },
    }

    def tools(argv: Sequence[str]) -> str:
        if argv[0] == "ffprobe":
            stream = {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1920,
                "height": 1080,
            }
            return json.dumps({"format": {"duration": "5"}, "streams": [stream]})
        return "I: -14.0 LUFS"

    reads: list[tuple[Path, str]] = []
    real = formats.find_exact

    def spy(base: Path, rel: str) -> Path | None:
        reads.append((base, rel))
        return real(base, rel)

    monkeypatch.setattr(formats, "find_exact", spy)
    for contract in (3, 4):
        channel = Channel.model_validate(
            {
                "format": 1,
                "prefix": "c",
                "id": "c",
                "name": "C",
                "contract": contract,
                "media_checks": "tool",
                "thresholds": limits,
            }
        )
        for phase in PHASES:
            bound = bound_files(folder, video, phase, contract)
            assert "video.yaml" not in bound
            reads.clear()
            run_checks(
                folder,
                channel,
                video,
                phase,
                library=Library("logo", "sieve"),
                tools=tools,
                tools_enabled=True,
                others=(video, other),
            )
            own = [rel for base, rel in reads if base == folder]
            elsewhere = [rel for base, rel in reads if base != folder]
            unbound = [
                rel
                for rel in own
                if not any(rel == b or rel.startswith(f"{b}/") for b in bound)
            ]
            assert unbound == [], (contract, phase)
            if phase is Phase.TOPIC_SELECTION:
                assert elsewhere == ["o/topic.md"]
            else:
                assert elsewhere == [], (contract, phase)
            if phase not in (Phase.ANIMATION, Phase.POST_PUBLICATION):
                assert own, (contract, phase)


# S7: check reports Git tree entries that fold onto a file it reads.


def _check_topic(
    world: World, capsys: pytest.CaptureFixture[str]
) -> tuple[int, dict[str, object]]:
    capsys.readouterr()
    code = main(
        [
            "check",
            str(world.clone),
            "--video",
            VIDEO,
            "--phase",
            "topic_selection",
            "--pin",
            "",
        ]
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    (result,) = json.loads(captured.out)["results"]
    return code, result


@pytest.fixture
def committed(world: World) -> World:
    write(world.folder, {"topic.md": TOPIC})
    world.approve("topic_selection")
    return world


def test_check_without_collisions_is_unchanged(
    committed: World, capsys: pytest.CaptureFixture[str]
) -> None:
    code, result = _check_topic(committed, capsys)
    assert code == 0
    assert result["passed"] is True
    assert "problem" not in result


@pytest.mark.parametrize(
    ("entry", "target"),
    [
        (f"videos/{VIDEO}/Topic.md", f"videos/{VIDEO}/topic.md"),
        (f"videos/{VIDEO}/Video.yaml", f"videos/{VIDEO}/video.yaml"),
        ("Channel.yaml", "channel.yaml"),
        (
            "videos/counting-infinity/Topic.md",
            "videos/counting-infinity/topic.md",
        ),
    ],
)
def test_check_reports_a_tree_entry_folding_onto_a_file_it_reads(
    committed: World, capsys: pytest.CaptureFixture[str], entry: str, target: str
) -> None:
    committed.inject(entry, b"injected\n")
    code, result = _check_topic(committed, capsys)
    assert code == 1
    assert result["passed"] is False
    assert result["problem"] == f"tree entry {entry} collides with {target}"


def test_check_reports_an_injected_script_md_variant(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    write(world.folder, {"storyboard.md": BOARD})
    world.approve("storyboard")
    world.inject(f"videos/{VIDEO}/Script.md", b"## injected\n")
    capsys.readouterr()
    code = main(
        ["check", str(world.clone), "--video", VIDEO, "--phase", "storyboard"]
        + ["--pin", ""]
    )
    (result,) = json.loads(capsys.readouterr().out)["results"]
    assert code == 1
    assert result["passed"] is False
    assert result["problem"] == (
        f"tree entry videos/{VIDEO}/Script.md collides with videos/{VIDEO}/script.md"
    )


# #48: animation binds `renders/` and export binds `export/`, listed or not.

MEDIA_FOLDER = {"animation": "renders", "export": "export"}


def _media_world(world: World, phase: str, names: list[str]) -> None:
    folder = MEDIA_FOLDER[phase]
    for name in names:
        write(world.folder, {f"{folder}/{name}": b"mp4"})
    world.list_deliverables(phase, [f"{folder}/{names[0]}"])


def _approve_with_verdict(world: World, phase: str, check: str) -> None:
    world.approve(phase)
    path = world.clone / "videos" / VIDEO / "approvals.yaml"
    path.write_text(
        path.read_text() + f"    checks:\n      {check}:\n        verdict: pass\n"
    )
    world.approve_file()


def test_relisting_export_to_a_new_file_expires_the_approval_and_verdicts(
    world: World,
) -> None:
    _media_world(world, "export", ["final.mp4"])
    _approve_with_verdict(world, "export", "resolution")
    assert (
        "resolution"
        in verify_approvals(world.clone, VIDEO, world.pins)
        .in_force[Phase.EXPORT]
        .checks
    )
    write(world.folder, {"export/alt.mp4": b"other"})
    _relist(world, "export", "export/final.mp4", ["export/alt.mp4"])
    world.edit("video.yaml")
    assert Phase.EXPORT not in _in_force(world)


@pytest.mark.parametrize("phase", ["animation", "export"])
@pytest.mark.parametrize("listing", [["{folder}/alt.mp4"], [], None])
def test_an_unlisted_media_file_still_binds_its_approval(
    world: World, phase: str, listing: list[str] | None
) -> None:
    """RED before #48: the listing could unbind the file the verdicts are about."""
    folder = MEDIA_FOLDER[phase]
    _media_world(world, phase, ["final.mp4", "alt.mp4"])
    world.approve(phase)
    assert Phase(phase) in _in_force(world)
    if listing == []:
        path = world.folder / "video.yaml"
        block = f"  {phase}:\n    - {folder}/final.mp4\n"
        path.write_text(path.read_text().replace(block, f"  {phase}: []\n", 1))
    else:
        names = None if listing is None else [n.format(folder=folder) for n in listing]
        _relist(world, phase, f"{folder}/final.mp4", names)
    world.edit("video.yaml")
    assert Phase(phase) in _in_force(world)
    world.edit(f"{folder}/final.mp4")
    assert Phase(phase) not in _in_force(world)


@pytest.mark.parametrize("phase", ["animation", "export"])
def test_a_symlink_in_the_media_folder_leaves_no_approval(
    world: World, phase: str
) -> None:
    folder = MEDIA_FOLDER[phase]
    _media_world(world, phase, ["final.mp4"])
    (world.folder / folder / "link.mp4").symlink_to("final.mp4")
    world.approve(phase)
    assert Phase(phase) not in _in_force(world)


def test_a_case_variant_in_renders_expires_the_animation_approval(
    world: World,
) -> None:
    _media_world(world, "animation", ["s1.mp4"])
    world.approve("animation")
    assert Phase.ANIMATION in _in_force(world)
    world.inject(f"videos/{VIDEO}/renders/S1.mp4", b"other")
    assert Phase.ANIMATION not in _in_force(world)


OUTSIDE = "deliverable {name} is outside {folder}/"


@pytest.mark.parametrize(
    ("phase", "listed", "name", "reason"),
    [
        ("animation", "renders/s1.mp4", "export/s1.mp4", OUTSIDE),
        ("animation", "renders/s1.mp4", "s1.mp4", OUTSIDE),
        ("export", "export/final.mp4", "post/final.mp4", OUTSIDE),
        ("export", "export/final.mp4", "Export/final.mp4", OUTSIDE),
        (
            "export",
            "export/final.mp4",
            "renders/../export/final.mp4",
            "must be a relative path inside the video folder",
        ),
    ],
)
def test_validate_rejects_a_media_deliverable_outside_its_folder(
    world: World,
    capsys: pytest.CaptureFixture[str],
    phase: str,
    listed: str,
    name: str,
    reason: str,
) -> None:
    write(world.folder, {listed: b"mp4"})
    if ".." not in name and name.lower() != listed.lower():
        write(world.folder, {name: b"mp4"})
    world.list_deliverables(phase, [name])
    capsys.readouterr()
    assert main(["validate", str(world.clone)]) == 1
    expected = reason.format(name=name, folder=MEDIA_FOLDER[phase])
    assert expected in capsys.readouterr().out


@pytest.mark.parametrize(
    ("phase", "listed", "edited"),
    [
        ("narration", "narration/s1.wav", "narration/s1.wav"),
        ("post_production", "post/final.mp4", "post/final.mp4"),
        ("post_production", "music.yaml", "music.yaml"),
    ],
)
def test_narration_and_post_production_bind_their_files_unlisted(
    world: World, phase: str, listed: str, edited: str
) -> None:
    """Regression for #48: their checks already read the folder or files."""
    write(world.folder, {listed: b"data"})
    world.list_deliverables(phase, [listed])
    world.approve(phase)
    assert Phase(phase) in _in_force(world)
    _relist(world, phase, listed, None)
    world.edit("video.yaml")
    assert Phase(phase) in _in_force(world)
    world.edit(edited)
    assert Phase(phase) not in _in_force(world)


# #48 verifier probes: no listing change or commit sequence keeps an
# animation/export approval in force once its media changes.


@pytest.mark.parametrize("contract", [3, 4])
@pytest.mark.parametrize("phase", ["animation", "export"])
@pytest.mark.parametrize("change", ["add", "edit", "delete_file", "delete_folder"])
def test_any_change_in_the_media_folder_expires_the_approval(
    world: World, contract: int, phase: str, change: str
) -> None:
    folder = MEDIA_FOLDER[phase]
    if contract == 4:
        world.contract_4()
    _media_world(world, phase, ["final.mp4", "alt.mp4"])
    world.approve(phase)
    assert Phase(phase) in _in_force(world)
    media = world.folder / folder
    if change == "add":
        write(world.folder, {f"{folder}/extra.mp4": b"new"})
    elif change == "edit":
        (media / "alt.mp4").write_bytes(b"other")
    elif change == "delete_file":
        (media / "alt.mp4").unlink()
    else:
        _relist(world, phase, f"{folder}/final.mp4", None)
        for child in media.iterdir():
            child.unlink()
        media.rmdir()
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent changes media")
    assert Phase(phase) not in _in_force(world)


@pytest.mark.parametrize(
    ("phase", "variant"),
    [
        ("export", "Export/final.mp4"),
        ("export", "EXPORT/alt.mp4"),
        ("animation", "Renders/s1.mp4"),
        ("animation", "renderſ/s1.mp4"),
    ],
)
def test_a_folder_name_variant_in_the_tree_expires_the_approval(
    world: World, phase: str, variant: str
) -> None:
    """A case-insensitive checkout would show the variant's bytes under the
    bound folder while `git log -- <folder>` watches another path."""
    names = ["s1.mp4"] if phase == "animation" else ["final.mp4"]
    _media_world(world, phase, names)
    world.approve(phase)
    assert Phase(phase) in _in_force(world)
    world.inject(f"videos/{VIDEO}/{variant}", b"swapped")
    assert Phase(phase) not in _in_force(world)


@pytest.mark.parametrize("phase", ["animation", "export"])
def test_a_symlinked_media_folder_leaves_no_approval(world: World, phase: str) -> None:
    folder = MEDIA_FOLDER[phase]
    write(world.folder, {f"real/{folder}/final.mp4": b"mp4"})
    (world.folder / folder).symlink_to(f"real/{folder}")
    world.approve(phase)
    assert Phase(phase) not in _in_force(world)


@pytest.mark.parametrize(
    ("phase", "name", "reason"),
    [
        ("export", "export", "deliverable export is outside export/"),
        ("animation", "renders", "deliverable renders is outside renders/"),
        (
            "export",
            "./export/final.mp4",
            "deliverable ./export/final.mp4 is not a relative path inside the folder",
        ),
        (
            "animation",
            "../renders/s1.mp4",
            "must be a relative path inside the video folder",
        ),
        (
            "animation",
            "renders/../export/final.mp4",
            "must be a relative path inside the video folder",
        ),
    ],
)
def test_validate_rejects_odd_media_listings(
    world: World,
    capsys: pytest.CaptureFixture[str],
    phase: str,
    name: str,
    reason: str,
) -> None:
    write(world.folder, {"export/final.mp4": b"mp4", "renders/s1.mp4": b"mp4"})
    world.list_deliverables(phase, [name])
    capsys.readouterr()
    assert main(["validate", str(world.clone)]) == 1
    assert reason in capsys.readouterr().out


@pytest.mark.parametrize("phase", ["animation", "export"])
def test_validate_accepts_a_media_deliverable_in_a_subfolder(
    world: World, capsys: pytest.CaptureFixture[str], phase: str
) -> None:
    folder = MEDIA_FOLDER[phase]
    write(world.folder, {f"{folder}/cuts/final.mp4": b"mp4"})
    world.list_deliverables(phase, [f"{folder}/cuts/final.mp4"])
    capsys.readouterr()
    assert main(["validate", str(world.clone)]) == 0


def test_published_contract_document_is_unchanged() -> None:
    """`reads` is internal: docs/contracts/phase-contract.v5.json stays put."""
    path = Path(__file__).parent.parent / "docs/contracts/phase-contract.v5.json"
    assert json.loads(path.read_text()) == contract_document()
