"""Phase files and channel.yaml must be regular files with their exact name (#32).

What the checks read and what an approval binds must be the same files: a case
or Unicode variant (found by a case-insensitive file system) or a symlink is
refused with a clear problem, never read through.
"""

import json
import os
import shutil
from pathlib import Path

import pytest
from tests.gitkeys import allowed_signers, git, make_key, signed_commit
from tests.test_format_checks import THRESHOLDS, png, write
from tests.test_storyboard_v4 import BOARD, GOOD, SCRIPT, results

from channel_format.checks import run_checks
from channel_format.cli import main
from channel_format.repo import (
    Channel,
    Phase,
    ReadIssue,
    Video,
    VideoState,
    load_channel_repo,
)
from channel_format.verify import SIGNERS_FILE, fingerprint, verify_approvals

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = "why-primes-matter"
APPROVALS = f"videos/{VIDEO}/approvals.yaml"
STORYBOARD_FILES: dict[str, str | bytes] = {
    "storyboard.md": BOARD,
    "storyboard.json": GOOD,
    "images/s1.png": png(16, 9),
}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "videos" / "v"
    path.mkdir(parents=True)
    return path


def _renamed(
    files: dict[str, str | bytes], old: str, new: str
) -> dict[str, str | bytes]:
    return {name.replace(old, new, 1): data for name, data in files.items()}


# Checks (run_checks): variants and symlinks are refused with a clear reason.


@pytest.mark.parametrize(
    ("old", "new", "check", "reason"),
    [
        (
            "images/",
            "Images/",
            "panel_images",
            "images/s1.png does not match the file name Images/s1.png",
        ),
        (
            "storyboard.json",
            "Storyboard.json",
            "panels_match",
            "storyboard.json does not match the file name Storyboard.json",
        ),
        (
            "storyboard.md",
            "Storyboard.md",
            "panels_match",
            "storyboard.md does not match the file name Storyboard.md",
        ),
        (
            "images/s1.png",
            "images/S1.png",
            "panel_images",
            "images/s1.png does not match the file name images/S1.png",
        ),
    ],
)
def test_checks_refuse_a_case_variant(
    folder: Path, old: str, new: str, check: str, reason: str
) -> None:
    write(folder, {"script.md": SCRIPT, **_renamed(STORYBOARD_FILES, old, new)})
    assert results(folder)[check].reason == reason
    assert not results(folder)[check].passed


def test_checks_refuse_a_symlinked_storyboard_md_inside_the_folder(
    folder: Path,
) -> None:
    write(folder, {"script.md": SCRIPT, **STORYBOARD_FILES, "real.md": BOARD})
    (folder / "storyboard.md").unlink()
    (folder / "storyboard.md").symlink_to("real.md")
    found = results(folder)
    for name in ("script_coverage", "panels_match"):
        assert found[name].reason == "storyboard.md is a symlink"
        assert not found[name].passed


def _video(phase: Phase, files: tuple[str, ...]) -> Video:
    return Video(
        id="v",
        title="v",
        phase=phase,
        state=VideoState.IN_PROGRESS,
        deliverables={phase: files},
        assets=(),
        approvals=(),
    )


def _channel() -> Channel:
    return Channel.model_validate(
        {"format": 1, "prefix": "c", "id": "c", "name": "C", "thresholds": THRESHOLDS}
    )


def test_checks_refuse_a_symlinked_deliverable_of_another_phase(folder: Path) -> None:
    write(folder, {"real-script.md": SCRIPT})
    (folder / "script.md").symlink_to("real-script.md")
    found = run_checks(
        folder, _channel(), _video(Phase.SCRIPT, ("script.md",)), Phase.SCRIPT
    )
    assert {r.check: r.reason for r in found} == {
        "follows_structure": "script.md is a symlink",
        "duration_in_range": "script.md is a symlink",
    }


def test_checks_refuse_a_case_variant_of_another_phase(folder: Path) -> None:
    write(folder, {"Script.md": SCRIPT})
    found = run_checks(
        folder, _channel(), _video(Phase.SCRIPT, ("Script.md",)), Phase.SCRIPT
    )
    reason = "script.md does not match the file name Script.md"
    assert {r.check: r.reason for r in found} == {
        "follows_structure": reason,
        "duration_in_range": reason,
    }


def test_files_handed_to_tools_follow_the_same_rule(folder: Path) -> None:
    write(folder, {"real.wav": b"RIFF"})
    (folder / "a.wav").symlink_to("real.wav")
    channel = Channel.model_validate(
        {
            "format": 1,
            "prefix": "c",
            "id": "c",
            "name": "C",
            "media_checks": "tool",
            "thresholds": {"narration": {"min_duration_s": 1, "max_duration_s": 9}},
        }
    )
    calls: list[str] = []

    def tools(argv: object) -> str:
        calls.append(str(argv))
        return '{"format": {"duration": "5"}}'

    found = run_checks(
        folder,
        channel,
        _video(Phase.NARRATION, ("a.wav",)),
        Phase.NARRATION,
        tools=tools,
        tools_enabled=True,
    )
    reasons = {r.check: r.reason for r in found}
    assert reasons["duration_in_range"] == "a.wav is a symlink"
    assert calls == []


def test_exact_files_still_pass(folder: Path) -> None:
    write(folder, {"script.md": SCRIPT, **STORYBOARD_FILES})
    assert all(r.passed for r in results(folder).values())


# Reader (load_channel_repo): channel.yaml and listed deliverables.


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    shutil.copytree(FIXTURES / "channel-repo", root)
    return root


def test_case_variant_channel_yaml_is_refused(repo: Path) -> None:
    (repo / "channel.yaml").rename(repo / "Channel.yaml")
    loaded = load_channel_repo(repo)
    assert loaded.channel is None
    assert loaded.issues == [
        ReadIssue(
            "channel.yaml", "channel.yaml does not match the file name Channel.yaml"
        )
    ]


def test_symlinked_channel_yaml_is_refused(repo: Path) -> None:
    (repo / "channel.yaml").rename(repo / "real.yaml")
    (repo / "channel.yaml").symlink_to("real.yaml")
    loaded = load_channel_repo(repo)
    assert loaded.channel is None
    assert loaded.issues == [ReadIssue("channel.yaml", "channel.yaml is a symlink")]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("symlink", "deliverable script.md is a symlink"),
        ("variant", "deliverable script.md does not match the file name Script.md"),
    ],
)
def test_listed_deliverable_must_be_exact_and_regular(
    repo: Path, change: str, reason: str
) -> None:
    folder = repo / "videos" / VIDEO
    if change == "symlink":
        (folder / "script.md").rename(folder / "real-script.md")
        (folder / "script.md").symlink_to("real-script.md")
    else:
        (folder / "script.md").rename(folder / "Script.md")
    loaded = load_channel_repo(repo)
    assert VIDEO not in [v.id for v in loaded.videos]
    assert loaded.issues == [ReadIssue(f"videos/{VIDEO}/video.yaml", reason)]


def test_listed_deliverable_must_match_the_unicode_form(repo: Path) -> None:
    composed, decomposed = "notas-é.md", "notas-é.md"
    folder = repo / "videos" / VIDEO
    (folder / decomposed).write_text("x", encoding="utf-8")
    video_yaml = folder / "video.yaml"
    video_yaml.write_text(
        video_yaml.read_text(encoding="utf-8").replace(
            "    - script.md\n", f"    - script.md\n    - {composed}\n"
        ),
        encoding="utf-8",
    )
    loaded = load_channel_repo(repo)
    assert loaded.issues == [
        ReadIssue(
            f"videos/{VIDEO}/video.yaml",
            f"deliverable {composed} does not match the file name {decomposed}",
        )
    ]


# Verify: an approval over a variant or symlink never stays in force.


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.scratch = tmp_path
        self.clone = tmp_path / "math-shorts"
        shutil.copytree(FIXTURES / "channel-repo", self.clone)
        for approvals in self.clone.glob("videos/*/approvals.yaml"):
            approvals.unlink()
        self.key = make_key(tmp_path / "keys", "approver")
        (self.clone / SIGNERS_FILE).parent.mkdir()
        allowed_signers(self.clone / SIGNERS_FILE, self.key)
        self.pins = [fingerprint(self.key.with_suffix(".pub").read_text())]
        self.folder = self.clone / "videos" / VIDEO
        git(self.clone, "init", "-q", "-b", "main")

    def contract_4(self) -> None:
        path = self.clone / "channel.yaml"
        path.write_text(
            path.read_text().replace("format: 1\n", "format: 1\ncontract: 4\n", 1)
        )

    def list_deliverables(self, phase: str, names: list[str]) -> None:
        path = self.folder / "video.yaml"
        rows = "".join(f"    - {name}\n" for name in names)
        text = path.read_text()
        if f"  {phase}:\n" in text:
            text = text.replace(f"  {phase}:\n", f"  {phase}:\n{rows}", 1)
        else:
            text = text.replace("assets:", f"  {phase}:\n{rows}assets:", 1)
        path.write_text(text)

    def approve(self, phase: str) -> None:
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", f"{phase} deliverables")
        commit = git(self.clone, "rev-parse", "HEAD").strip()
        (self.clone / APPROVALS).write_text(
            "format: 1\nrecords:\n"
            f"  - phase: {phase}\n"
            "    decision: approved\n"
            "    approver: owner-sub\n"
            f"    commit: {commit}\n"
            '    at: "2026-12-02T10:00:00Z"\n'
        )
        self.approve_file()

    def approve_file(self) -> None:
        """Commit `approvals.yaml` as it is, signed by the approver."""
        git(self.clone, "add", "-A")
        signed_commit(self.clone, self.key, "approve", when="2026-12-02T10:00:00+00:00")

    def edit(self, name: str) -> None:
        path = self.folder / name
        path.write_bytes(path.read_bytes() + b"\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "agent edits")

    def inject(self, path: str, data: bytes) -> None:
        """Commit a tree entry at `path` without touching the disk, as an agent
        can on any file system (`git update-index --cacheinfo`)."""
        blob = self.scratch / "injected"
        blob.write_bytes(data)
        sha = git(self.clone, "hash-object", "-w", str(blob)).strip()
        git(self.clone, "update-index", "--add", "--cacheinfo", f"100644,{sha},{path}")
        git(self.clone, "commit", "-qm", "agent adds a tree entry")

    def check(self, phase: str, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
        capsys.readouterr()
        code = main(
            ["check", str(self.clone), "--video", VIDEO, "--phase", phase, "--pin", ""]
        )
        out = json.loads(capsys.readouterr().out)
        assert code == 1
        (result,) = out["results"]
        return {c["check"]: c["reason"] for c in result["checks"]}


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


@pytest.mark.parametrize(
    ("old", "new", "listed", "edited", "check", "reason", "problem"),
    [
        (
            "images/",
            "Images/",
            "storyboard.md",
            "Images/s1.png",
            "panel_images",
            "images/s1.png does not match the file name Images/s1.png",
            "images does not match the file name Images",
        ),
        (
            "storyboard.json",
            "Storyboard.json",
            "storyboard.md",
            "Storyboard.json",
            "panels_match",
            "storyboard.json does not match the file name Storyboard.json",
            "storyboard.json does not match the file name Storyboard.json",
        ),
        (
            "storyboard.md",
            "Storyboard.md",
            "Storyboard.md",
            "Storyboard.md",
            "panels_match",
            "storyboard.md does not match the file name Storyboard.md",
            "storyboard.md does not match the file name Storyboard.md",
        ),
    ],
)
def test_editing_a_case_variant_expires_the_storyboard_approval(
    world: World,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
    listed: str,
    edited: str,
    check: str,
    reason: str,
    problem: str,
) -> None:
    world.contract_4()
    write(world.folder, _renamed(STORYBOARD_FILES, old, new))
    world.list_deliverables("storyboard", [listed])
    world.approve("storyboard")
    world.edit(edited)
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.STORYBOARD not in verdict.in_force
    assert verdict.problems == [f"storyboard: {problem}"]
    assert world.check("storyboard", capsys)[check] == reason


def test_editing_the_target_of_a_symlinked_storyboard_md_expires_the_approval(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.contract_4()
    write(world.folder, {**STORYBOARD_FILES, "real.md": BOARD})
    (world.folder / "storyboard.md").unlink()
    (world.folder / "storyboard.md").symlink_to("real.md")
    world.list_deliverables("storyboard", ["storyboard.json"])
    world.approve("storyboard")
    world.edit("real.md")
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.STORYBOARD not in verdict.in_force
    assert "storyboard: storyboard.md is a symlink" in verdict.problems
    assert world.check("storyboard", capsys)["panels_match"] == (
        "storyboard.md is a symlink"
    )


def test_editing_the_target_of_a_symlinked_script_never_keeps_the_approval(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    (world.folder / "script.md").rename(world.folder / "real-script.md")
    (world.folder / "script.md").symlink_to("real-script.md")
    world.approve("script")
    world.edit("real-script.md")
    capsys.readouterr()
    code = main(["verify", str(world.clone), "--video", VIDEO, "--pin", world.pins[0]])
    captured = capsys.readouterr()
    assert (code, captured.out) == (1, "")
    assert captured.err == f"unknown or unreadable video: {VIDEO}\n"
    issues = load_channel_repo(world.clone).issues
    assert (
        ReadIssue(f"videos/{VIDEO}/video.yaml", "deliverable script.md is a symlink")
        in issues
    )


def test_exact_storyboard_approval_still_counts(world: World) -> None:
    world.contract_4()
    write(world.folder, dict(STORYBOARD_FILES))
    world.list_deliverables("storyboard", ["storyboard.md", "storyboard.json"])
    world.approve("storyboard")
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.STORYBOARD in verdict.in_force
    assert verdict.problems == []
    world.edit("images/s1.png")
    assert (
        Phase.STORYBOARD
        not in verify_approvals(world.clone, VIDEO, world.pins).in_force
    )


# Verify: a Git tree entry that folds onto a bound path never keeps an approval.

LONG_S = "\u017f"
"""`ſ`: casefolds to `s`, so `imageſ` and `images` are one name on macOS."""
EARLIER = ["topic_selection", "research", "script", "script_review"]
"""Phases of the fixture video; a folding video folder is a folder of all of them."""


@pytest.mark.parametrize(
    ("entry", "target", "phases"),
    [
        (
            f"videos/{VIDEO}/image{LONG_S}/s1.png",
            f"videos/{VIDEO}/images/s1.png",
            ["storyboard"],
        ),
        (
            f"videos/why-prime{LONG_S}-matter/storyboard.json",
            f"videos/{VIDEO}/storyboard.json",
            [*EARLIER, "storyboard"],
        ),
        (
            f"video{LONG_S}/{VIDEO}/storyboard.md",
            f"videos/{VIDEO}/storyboard.md",
            [*EARLIER, "storyboard"],
        ),
    ],
)
def test_a_tree_entry_folding_onto_the_storyboard_expires_its_approval(
    world: World, entry: str, target: str, phases: list[str]
) -> None:
    world.contract_4()
    write(world.folder, dict(STORYBOARD_FILES))
    world.list_deliverables("storyboard", ["storyboard.md"])
    world.approve("storyboard")
    world.inject(entry, b"injected\n")
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.STORYBOARD not in verdict.in_force
    assert verdict.problems == [
        f"{phase}: tree entry {entry} collides with {target}" for phase in phases
    ]


@pytest.mark.parametrize(
    ("entry", "phases"),
    [
        (f"videos/{VIDEO}/{LONG_S}cript.md", ["script"]),
        (f"videos/why-prime{LONG_S}-matter/script.md", EARLIER),
        (f"video{LONG_S}/{VIDEO}/script.md", EARLIER),
    ],
)
def test_a_tree_entry_folding_onto_the_script_expires_its_approval(
    world: World, entry: str, phases: list[str]
) -> None:
    world.approve("script")
    assert Phase.SCRIPT in verify_approvals(world.clone, VIDEO, world.pins).in_force
    world.inject(entry, b"# Injected script\n")
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.SCRIPT not in verdict.in_force
    assert verdict.problems == [
        f"{phase}: tree entry {entry} collides with videos/{VIDEO}/script.md"
        for phase in phases
    ]


def test_a_tree_entry_that_folds_onto_no_bound_path_keeps_the_approval(
    world: World,
) -> None:
    world.contract_4()
    write(world.folder, dict(STORYBOARD_FILES))
    world.list_deliverables("storyboard", ["storyboard.md"])
    world.approve("storyboard")
    world.inject(f"videos/{VIDEO}/notes-{LONG_S}.md", b"notes\n")
    world.inject(f"videos/{VIDEO}/images-old/s1.png", b"old\n")
    world.inject(os.fsdecode(f"videos/{VIDEO}/".encode() + b"not-utf8-\xff.md"), b"x")
    verdict = verify_approvals(world.clone, VIDEO, world.pins)
    assert Phase.STORYBOARD in verdict.in_force
    assert verdict.problems == []


# Without .git, verify and check behave as before (no git command runs).


@pytest.fixture
def plain(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "no-git"
    shutil.copytree(FIXTURES / "channel-repo", root)
    key = make_key(tmp_path / "keys", "approver")
    (root / SIGNERS_FILE).parent.mkdir()
    allowed_signers(root / SIGNERS_FILE, key)
    channel = root / "channel.yaml"
    channel.write_text(
        channel.read_text().replace("format: 1\n", "format: 1\nmedia_checks: manual\n")
    )
    assert not (root / ".git").exists()
    return root, fingerprint(key.with_suffix(".pub").read_text())


def test_verify_without_git_lists_no_approvals(
    plain: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    root, pin = plain
    code = main(["verify", str(root), "--video", VIDEO, "--pin", pin])
    captured = capsys.readouterr()
    assert (code, captured.err) == (0, "")
    output = json.loads(captured.out)
    assert output["approvals"] == []
    assert output["trusted_keys"] == [pin]


def test_check_narration_without_git_reports_results(
    plain: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    root, pin = plain
    code = main(
        ["check", str(root), "--video", VIDEO, "--phase", "narration", "--pin", pin]
    )
    captured = capsys.readouterr()
    assert (code, captured.err) == (1, "")
    (result,) = json.loads(captured.out)["results"]
    assert result["phase"] == "narration"
    assert [c["check"] for c in result["checks"]] == [
        "scenes_covered",
        "duration_in_range",
        "no_long_silences",
    ]
