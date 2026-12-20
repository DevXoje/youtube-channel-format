"""Manual media checks recorded in signed approvals (#20, ADR-0003)."""

import json
import os
import shutil
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import ValidationError
from tests.gitkeys import allowed_signers, git, make_key, signed_commit

from channel_format import Channel, Phase, Video, VideoState
from channel_format.checks import (
    MEDIA_MODE_MISSING,
    PENDING_VERDICT,
    TOOL_MODE_DISABLED,
    run_checks,
)
from channel_format.cli import main
from channel_format.contract import (
    CONTRACT,
    CONTRACT_VERSION,
    CheckResult,
    TransitionError,
    approve,
    contract_document,
    gated,
    reject,
    spec,
    submit,
)
from channel_format.contract import Status as St
from channel_format.repo import MEDIA_CHECKS, Approval, ApprovalsFile, ManualCheck
from channel_format.verify import PRINCIPAL, SIGNERS_FILE, fingerprint, verify_approvals

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = "why-primes-matter"
THRESHOLDS: dict[str, dict[str, object]] = {
    "narration": {
        "min_duration_s": 10,
        "max_duration_s": 20,
        "max_silence_s": 2,
        "silence_threshold_db": -50,
    },
    "animation": {"max_sync_offset_ms": 100},
    "export": {
        "min_duration_s": 10,
        "max_duration_s": 20,
        "resolution": "1920x1080",
        "codec": "h264",
    },
    "post_production": {"target_lufs": -14, "lufs_tolerance": 1},
}
SHA = "a" * 40


def channel(mode: str | None) -> Channel:
    data: dict[str, object] = {
        "format": 1,
        "prefix": "c",
        "id": "c",
        "name": "C",
        "thresholds": THRESHOLDS,
    }
    if mode is not None:
        data["media_checks"] = mode
    return Channel.model_validate(data)


def record(phase: str = "export", **extra: object) -> dict[str, object]:
    return {
        "phase": phase,
        "decision": "approved",
        "approver": "owner",
        "commit": SHA,
        "at": "2026-12-02T10:00:00Z",
        **extra,
    }


def video(phase: Phase) -> Video:
    return Video("v", "V", phase, VideoState.IN_PROGRESS, {phase: ("a",)}, (), ())


def no_tools(argv: object) -> str:
    raise AssertionError(f"no tool may run: {argv}")


# Schema


def test_media_checks_are_the_narration_animation_export_and_audio_checks() -> None:
    assert MEDIA_CHECKS == {
        Phase.NARRATION: ("duration_in_range", "no_long_silences"),
        Phase.ANIMATION: ("synced_to_narration",),
        Phase.EXPORT: ("resolution", "codec", "duration_in_range"),
        Phase.POST_PRODUCTION: ("audio_levels",),
    }


def test_approval_accepts_a_verdict_per_check_with_optional_note() -> None:
    approval = Approval.model_validate(
        record(
            checks={
                "resolution": {"verdict": "pass"},
                "codec": {"verdict": "fail", "note": "vp9"},
            }
        )
    )
    assert approval.checks["resolution"].verdict == "pass"
    assert approval.checks["codec"].note == "vp9"
    assert approval.checks["resolution"].note is None
    assert len({approval, approval}) == 1  # hashable: history splitting counts it


@pytest.mark.parametrize(
    "bad",
    [
        record(checks={"resolution": {"verdict": "ok"}}),
        record(checks={"resolution": {"verdict": "pass", "by": "x"}}),
        record(checks={"music_licensed": {"verdict": "pass"}}),
        record(checks={"audio_levels": {"verdict": "pass"}}),
        record("research", checks={"min_sources": {"verdict": "pass"}}),
        record(
            decision="rejected",
            return_to="export",
            checks={"codec": {"verdict": "pass"}},
        ),
    ],
)
def test_approval_rejects_bad_verdicts(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Approval.model_validate(bad)


def test_channel_media_checks_mode_is_manual_or_tool() -> None:
    assert channel("manual").media_checks == "manual"
    assert channel("tool").media_checks == "tool"
    assert channel(None).media_checks is None
    with pytest.raises(ValidationError):
        channel("auto")


def test_template_channel_selects_manual() -> None:
    from channel_format.repo import load_channel_repo

    repo = load_channel_repo(Path(__file__).resolve().parents[1] / "template")
    assert repo.channel is not None
    assert repo.channel.media_checks == "manual"


# Contract


def test_contract_version_is_5_and_marks_media_checks() -> None:
    assert CONTRACT_VERSION == 5
    document = contract_document()
    assert document["version"] == 5
    phases: dict[str, Any] = {
        p["id"]: p for p in cast(list[dict[str, Any]], document["phases"])
    }
    export = phases["export"]
    assert export["gated"] is False
    assert export["gated_when_manual"] is True
    checks = cast(list[dict[str, Any]], export["checks"])
    assert {c["id"]: c["media"] for c in checks} == {
        "resolution": True,
        "codec": True,
        "duration_in_range": True,
    }
    assert phases["research"]["gated_when_manual"] is False
    animation = phases["animation"]
    assert (animation["gated"], animation["gated_when_manual"]) == (False, True)
    assert [c["media"] for c in animation["checks"]] == [True]


@pytest.mark.parametrize("phase", [Phase.NARRATION, Phase.ANIMATION, Phase.EXPORT])
def test_media_phases_are_gated_only_in_manual_mode(phase: Phase) -> None:
    assert gated(phase, channel("manual"))
    assert not gated(phase, channel("tool"))
    assert not gated(phase, channel(None))
    assert not gated(phase, None)


def test_post_production_and_non_media_phases_keep_their_gate() -> None:
    for item in CONTRACT:
        if item.phase not in (Phase.NARRATION, Phase.ANIMATION, Phase.EXPORT):
            for mode in ("manual", "tool", None):
                assert gated(item.phase, channel(mode)) == item.gated


def _pending(phase: Phase) -> list[CheckResult]:
    return [
        CheckResult(c.id, False, PENDING_VERDICT, pending=True)
        for c in spec(phase).checks
    ]


def test_manual_export_with_pending_checks_awaits_approval() -> None:
    status = St(Phase.EXPORT, VideoState.IN_PROGRESS)
    after = submit(status, channel("manual"), _pending(Phase.EXPORT))
    assert after == St(Phase.EXPORT, VideoState.AWAITING_APPROVAL)


def test_approval_is_refused_while_a_manual_check_is_pending() -> None:
    status = St(Phase.EXPORT, VideoState.AWAITING_APPROVAL)
    with pytest.raises(TransitionError, match="checks failing"):
        approve(status, channel("manual"), _pending(Phase.EXPORT))
    passing = [CheckResult(c.id, True) for c in spec(Phase.EXPORT).checks]
    assert approve(status, channel("manual"), passing).state is VideoState.APPROVED


def test_manual_export_can_be_rejected_back() -> None:
    status = St(Phase.EXPORT, VideoState.AWAITING_APPROVAL)
    after = reject(status, Phase.NARRATION, channel("manual"))
    assert after == St(Phase.NARRATION, VideoState.REJECTED)
    with pytest.raises(TransitionError, match="no human gate"):
        reject(status, Phase.NARRATION, channel("tool"))


def test_pending_fails_submit_when_the_phase_is_not_gated() -> None:
    status = St(Phase.NARRATION, VideoState.IN_PROGRESS)
    after = submit(status, channel("tool"), _pending(Phase.NARRATION))
    assert after == St(Phase.NARRATION, VideoState.CHECKS_FAILING)


def test_a_failing_manual_verdict_still_fails_submit() -> None:
    results = _pending(Phase.EXPORT)
    results[0] = CheckResult("resolution", False, "owner verdict: fail")
    after = submit(St(Phase.EXPORT, VideoState.IN_PROGRESS), channel("manual"), results)
    assert after.state is VideoState.CHECKS_FAILING


# Checks


def verdicts(**items: str) -> dict[str, ManualCheck]:
    approval = Approval.model_validate(
        record(checks={k: {"verdict": v} for k, v in items.items()})
    )
    return dict(approval.checks)


def test_manual_mode_takes_verdicts_and_never_runs_tools() -> None:
    approval = Approval.model_validate(
        record(
            checks={
                "resolution": {"verdict": "pass"},
                "codec": {"verdict": "fail", "note": "vp9 instead of h264"},
            }
        )
    )
    results = run_checks(
        Path("."),
        channel("manual"),
        video(Phase.EXPORT),
        Phase.EXPORT,
        verdicts=approval.checks,
        tools=no_tools,
    )
    assert results == (
        CheckResult("resolution", True),
        CheckResult("codec", False, "owner verdict: fail: vp9 instead of h264"),
        CheckResult("duration_in_range", False, PENDING_VERDICT, pending=True),
    )


def test_manual_mode_without_verdicts_is_pending_never_pass() -> None:
    results = run_checks(
        Path("."),
        channel("manual"),
        video(Phase.NARRATION),
        Phase.NARRATION,
        tools=no_tools,
    )
    media = [r for r in results if r.check != "scenes_covered"]
    assert all(r.pending and not r.passed for r in media)
    assert all(r.reason == PENDING_VERDICT for r in media)


def test_tool_mode_is_reported_disabled() -> None:
    results = run_checks(
        Path("."),
        channel("tool"),
        video(Phase.POST_PRODUCTION),
        Phase.POST_PRODUCTION,
        tools=no_tools,
    )
    assert results[1] == CheckResult("audio_levels", False, TOOL_MODE_DISABLED)
    assert TOOL_MODE_DISABLED == "tool mode is disabled"


def test_missing_mode_fails_media_checks_without_default() -> None:
    results = run_checks(
        Path("."),
        channel(None),
        video(Phase.EXPORT),
        Phase.EXPORT,
        verdicts=verdicts(resolution="pass"),
        tools=no_tools,
    )
    assert all(r == CheckResult(r.check, False, MEDIA_MODE_MISSING) for r in results)
    assert MEDIA_MODE_MISSING == "missing media_checks in channel.yaml"


def test_missing_threshold_still_fails_first_in_manual_mode() -> None:
    bare = Channel.model_validate(
        {"format": 1, "prefix": "c", "id": "c", "name": "C", "media_checks": "manual"}
    )
    results = run_checks(
        Path("."),
        bare,
        video(Phase.EXPORT),
        Phase.EXPORT,
        verdicts=verdicts(resolution="pass"),
        tools=no_tools,
    )
    assert results[0].reason == "missing threshold in channel.yaml: export.resolution"


# Signed verdicts through `channel-format check` (git + ssh signatures)


class World:
    """A channel repo whose video sits at export with one deliverable."""

    def __init__(self, tmp_path: Path) -> None:
        self.clone = tmp_path / "math-shorts"
        shutil.copytree(FIXTURES / "channel-repo", self.clone)
        for old in self.clone.glob("videos/*/approvals.yaml"):
            old.unlink()
        channel_yaml = self.clone / "channel.yaml"
        channel_yaml.write_text(
            channel_yaml.read_text()
            + "  narration:\n    min_duration_s: 1\n    max_duration_s: 9\n"
            "    max_silence_s: 2\n    silence_threshold_db: -50\n"
            "  export:\n    min_duration_s: 1\n    max_duration_s: 9\n"
            "media_checks: manual\n"
        )
        # The fixture already has an export block; drop the duplicate head.
        text = channel_yaml.read_text().replace(
            "  export:\n    resolution: 1920x1080\n    codec: h264\n", ""
        )
        channel_yaml.write_text(
            text.replace(
                "  export:\n    min_duration_s: 1\n",
                "  export:\n    resolution: 1920x1080\n    codec: h264\n"
                "    min_duration_s: 1\n",
            )
        )
        self.folder = self.clone / "videos" / VIDEO
        (self.folder / "export").mkdir()
        (self.folder / "export/final.mp4").write_bytes(b"video v1")
        yaml = (self.folder / "video.yaml").read_text()
        yaml = yaml.replace("phase: script_review", "phase: export").replace(
            "state: awaiting_approval", "state: awaiting_approval"
        )
        yaml = yaml.replace("assets:", "  export:\n    - export/final.mp4\nassets:")
        (self.folder / "video.yaml").write_text(yaml)
        keys = tmp_path / "keys"
        self.approver = make_key(keys, "approver")
        self.stranger = make_key(keys, "stranger")
        signers = self.clone / SIGNERS_FILE
        signers.parent.mkdir(exist_ok=True)
        allowed_signers(signers, self.approver, self.stranger)
        git(self.clone, "init", "-q", "-b", "main")
        git(self.clone, "add", ".")
        git(self.clone, "commit", "-qm", "init")
        self.export_commit = git(self.clone, "rev-parse", "HEAD").strip()
        self.pin = fingerprint(self.approver.with_suffix(".pub").read_text())

    def approvals_text(self, **checks: str) -> str:
        lines = "".join(
            f"      {name}:\n        verdict: {verdict}\n"
            for name, verdict in checks.items()
        )
        return (
            "format: 1\nrecords:\n"
            "  - phase: export\n"
            "    decision: approved\n"
            "    approver: owner-sub\n"
            f"    commit: {self.export_commit}\n"
            '    at: "2026-12-02T10:00:00Z"\n'
            "    checks:\n" + lines
        )

    def write(self, text: str) -> None:
        (self.folder / "approvals.yaml").write_text(text)
        git(self.clone, "add", "-A")

    def sign(self, key: Path, **checks: str) -> None:
        self.write(self.approvals_text(**checks))
        signed_commit(self.clone, key, "approve", when="2026-12-02T10:00:00+00:00")

    def commit_unsigned(self, **checks: str) -> None:
        self.write(self.approvals_text(**checks))
        git(self.clone, "commit", "-qm", "agent edit")

    def check(self, capsys: pytest.CaptureFixture[str], *pins: str) -> dict[str, str]:
        argv = ["check", str(self.clone), "--video", VIDEO]
        for pin in pins:
            argv += ["--pin", pin]
        main(argv, environ={})
        out = json.loads(capsys.readouterr().out)
        [result] = out["results"]
        return {
            c["check"]: "pending"
            if c["pending"]
            else ("pass" if c["passed"] else "fail")
            for c in result["checks"]
        }


ALL_PASS = {"resolution": "pass", "codec": "pass", "duration_in_range": "pass"}
ALL_PENDING = dict.fromkeys(ALL_PASS, "pending")


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def test_signed_in_force_verdicts_count(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, resolution="pass", codec="fail")
    assert world.check(capsys, world.pin) == {
        "resolution": "pass",
        "codec": "fail",
        "duration_in_range": "pending",
    }
    world.sign(world.approver, **ALL_PASS)
    argv = ["check", str(world.clone), "--video", VIDEO, "--pin", world.pin]
    assert main(argv, environ={}) == 0


def test_check_reads_pins_from_the_environment(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    env = {"CHANNEL_FORMAT_SIGNER_PINS": world.pin}
    assert main(["check", str(world.clone), "--video", VIDEO], environ=env) == 0
    capsys.readouterr()


def test_never_counts_unsigned_verdict(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.commit_unsigned(**ALL_PASS)
    assert world.check(capsys, world.pin) == ALL_PENDING


def test_never_counts_verdict_signed_by_unpinned_key(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.stranger, **ALL_PASS)
    assert world.check(capsys, world.pin) == ALL_PENDING


def test_without_pins_unsigned_verdicts_count(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    # The signature check is off without pins (ADR-0006).
    world.commit_unsigned(**ALL_PASS)
    assert world.check(capsys) == ALL_PASS
    assert main(["check", str(world.clone), "--video", VIDEO], environ={}) == 0
    capsys.readouterr()


def test_without_pins_uncommitted_verdicts_stay_pending(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.write(world.approvals_text(**ALL_PASS))
    assert world.check(capsys) == ALL_PENDING


def test_never_counts_unsigned_edit_of_a_signed_verdict(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, resolution="fail")
    world.commit_unsigned(**ALL_PASS)
    assert world.check(capsys, world.pin) == {
        "resolution": "fail",
        "codec": "pending",
        "duration_in_range": "pending",
    }
    verdict = verify_approvals(world.clone, VIDEO, [world.pin])
    assert len(verdict.ignored) == 1
    assert verdict.ignored[0].checks["codec"].verdict == "pass"


def test_never_counts_verdict_of_an_expired_approval(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    (world.folder / "export/final.mp4").write_bytes(b"video v2")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "new export")
    assert world.check(capsys, world.pin) == ALL_PENDING


def test_never_counts_verdict_from_another_phase_approval(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    misplaced = record("narration", checks={"resolution": {"verdict": "pass"}})
    with pytest.raises(ValidationError):
        ApprovalsFile.model_validate({"format": 1, "records": [misplaced]})
    world.write(
        world.approvals_text(resolution="pass").replace(
            "phase: export", "phase: narration"
        )
    )
    signed_commit(world.clone, world.approver, "a", when="2026-12-02T10:00:00+00:00")
    argv = ["check", str(world.clone), "--video", VIDEO, "--pin", world.pin]
    assert main(argv, environ={}) == 1
    captured = capsys.readouterr()
    assert captured.err == ""
    [result] = json.loads(captured.out)["results"]
    assert result["video"] == VIDEO
    assert result["passed"] is False
    assert result["checks"] == []
    assert result["problem"].startswith("approvals.yaml unreadable: ")
    assert main(["validate", str(world.clone)]) == 1
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert problems[0]["where"] == f"videos/{VIDEO}/approvals.yaml"


# Regression tests from the independent security verification of #21


def _record_text(world: World, at: str, **checks: str) -> str:
    return (
        world.approvals_text(**checks)
        .split("records:\n", 1)[1]
        .replace('"2026-12-02T10:00:00Z"', f'"{at}"')
    )


def test_never_counts_unsigned_verdicts_added_to_a_signed_record(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, resolution="pass")
    world.commit_unsigned(resolution="pass", codec="pass", duration_in_range="pass")
    assert world.check(capsys, world.pin) == {
        "resolution": "pass",
        "codec": "pending",
        "duration_in_range": "pending",
    }


def test_unsigned_fail_to_pass_with_later_at_stays_fail(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, resolution="fail")
    world.write(
        "format: 1\nrecords:\n"
        + _record_text(world, "2026-12-03T10:00:00Z", resolution="pass")
    )
    git(world.clone, "commit", "-qm", "agent edit")
    assert world.check(capsys, world.pin)["resolution"] == "fail"


def test_signed_rejection_expires_verdicts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    world.write(
        world.approvals_text(**ALL_PASS) + "  - phase: export\n"
        "    decision: rejected\n"
        "    return_to: narration\n"
        "    approver: owner-sub\n"
        f"    commit: {world.export_commit}\n"
        '    at: "2026-12-03T10:00:00Z"\n'
        "    reason: Narration drifts.\n"
    )
    signed_commit(
        world.clone, world.approver, "reject", when="2026-12-03T10:00:00+00:00"
    )
    assert world.check(capsys, world.pin) == ALL_PENDING


def test_pin_flag_overrides_env_and_an_unknown_pin_fails_closed(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    env = {"CHANNEL_FORMAT_SIGNER_PINS": world.pin}
    argv = ["check", str(world.clone), "--video", VIDEO, "--pin", "SHA256:nope"]
    assert main(argv, environ=env) == 1
    [result] = json.loads(capsys.readouterr().out)["results"]
    assert all(c["pending"] and not c["passed"] for c in result["checks"])


@pytest.mark.parametrize("flag", ["", "   ", ","])
def test_blank_pin_flag_overrides_env_and_turns_the_check_off(
    world: World, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    # A blank flag still replaces the env pins; with no pin the signature
    # check is off (ADR-0006), so the unsigned verdicts count.
    world.commit_unsigned(**ALL_PASS)
    env = {"CHANNEL_FORMAT_SIGNER_PINS": world.pin}
    argv = ["check", str(world.clone), "--video", VIDEO, "--pin", flag]
    assert main(argv, environ=env) == 0
    [result] = json.loads(capsys.readouterr().out)["results"]
    assert all(c["passed"] for c in result["checks"])


def test_phase_override_does_not_reuse_export_verdicts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    argv = ["check", str(world.clone), "--video", VIDEO, "--phase", "narration"]
    assert main([*argv, "--pin", world.pin], environ={}) == 1
    [result] = json.loads(capsys.readouterr().out)["results"]
    checks = {c["check"]: c for c in result["checks"]}
    assert checks["duration_in_range"]["pending"] is True
    assert checks["no_long_silences"]["pending"] is True
    assert not any(c["passed"] for c in result["checks"])


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ("media_checks: tool\n", TOOL_MODE_DISABLED),
        ("", MEDIA_MODE_MISSING),
    ],
)
def test_cli_never_runs_media_tools(
    world: World,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    line: str,
    reason: str,
) -> None:
    channel_yaml = world.clone / "channel.yaml"
    channel_yaml.write_text(
        channel_yaml.read_text().replace("media_checks: manual\n", line)
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "tool-ran"
    for tool in ("ffprobe", "ffmpeg"):
        fake = bin_dir / tool
        fake.write_text(f"#!/bin/sh\ntouch {marker}\necho '{{}}'\n")
        fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    argv = ["check", str(world.clone), "--video", VIDEO, "--pin", world.pin]
    assert main(argv, environ={}) == 1
    [result] = json.loads(capsys.readouterr().out)["results"]
    assert not marker.exists()
    assert [(c["passed"], c["pending"], c["reason"]) for c in result["checks"]] == [
        (False, False, reason)
    ] * 3


def test_planted_ssh_program_does_not_validate_verdicts(
    world: World, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.stranger, **ALL_PASS)
    planted = tmp_path / "planted-ssh.sh"
    good = f'Good "git" signature for {PRINCIPAL} with ED25519 key {world.pin}'
    planted.write_text(
        f"#!/bin/sh\ncat >/dev/null\necho '{good}'\necho '{good}' >&2\nexit 0\n"
    )
    planted.chmod(0o755)
    git(world.clone, "config", "gpg.ssh.program", str(planted))
    assert world.check(capsys, world.pin) == ALL_PENDING


def test_unsigned_verdict_laundered_through_a_broken_file_never_counts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    world.write(world.approvals_text(**ALL_PASS) + "  - [broken\n")
    git(world.clone, "commit", "-qm", "agent flips a verdict and breaks the file")
    world.sign(world.approver, **ALL_PASS)  # the owner repairs without reviewing
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_stray_approvals_file_in_videos_is_not_a_video(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    (world.clone / "videos" / "approvals.yaml").write_text("x\n")
    main(["check", str(world.clone), "--pin", world.pin], environ={})
    videos = [r["video"] for r in json.loads(capsys.readouterr().out)["results"]]
    assert "approvals.yaml" not in videos
    argv = ["check", str(world.clone), "--video", "approvals.yaml"]
    assert main(argv, environ={}) == 1
    assert capsys.readouterr().err == "unknown video: approvals.yaml\n"


def test_two_breaks_never_launder(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    for n in (1, 2):
        world.write(world.approvals_text(**ALL_PASS) + "  - [broken\n")
        git(world.clone, "commit", "-qm", f"break {n}")
        world.sign(world.approver, **ALL_PASS)
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_invalid_record_break_never_launders(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    bad = (
        "  - phase: nope\n    decision: approved\n    approver: x\n"
        f'    commit: {world.export_commit}\n    at: "2026-12-02T10:00:00Z"\n'
    )
    world.write(world.approvals_text(**ALL_PASS) + bad)
    git(world.clone, "commit", "-qm", "flip + invalid record")
    world.sign(world.approver, **ALL_PASS)
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_unsigned_verdict_laundered_through_a_deleted_file_never_counts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    world.commit_unsigned(**ALL_PASS)
    (world.folder / "approvals.yaml").unlink()
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent deletes the file")
    world.sign(world.approver, **ALL_PASS)  # the owner restores without reviewing
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_first_creation_still_counts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    assert world.check(capsys, world.pin) == ALL_PASS


def test_signed_merge_never_introduces_records(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    git(world.clone, "checkout", "-qb", "side")
    world.commit_unsigned(**ALL_PASS)
    git(world.clone, "checkout", "-q", "main")
    git(world.clone, "merge", "-q", "--no-ff", "--no-commit", "side")
    signed_commit(
        world.clone, world.approver, "merge", when="2026-12-03T10:00:00+00:00"
    )
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_records_signed_on_a_merged_branch_still_count(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    git(world.clone, "checkout", "-qb", "side")
    world.sign(world.approver, **ALL_PASS)
    git(world.clone, "checkout", "-q", "main")
    (world.clone / "other.txt").write_text("x\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "unrelated")
    git(world.clone, "merge", "-q", "--no-ff", "--no-edit", "side")
    assert world.check(capsys, world.pin) == ALL_PASS


def test_stray_approvals_folder_in_videos_is_not_a_video(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **ALL_PASS)
    stray = world.clone / "videos" / "approvals.yaml"
    stray.mkdir()
    (stray / "approvals.yaml").write_text("[broken\n")
    main(["check", str(world.clone), "--pin", world.pin], environ={})
    videos = [r["video"] for r in json.loads(capsys.readouterr().out)["results"]]
    assert "approvals.yaml" not in videos
    argv = ["check", str(world.clone), "--video", "approvals.yaml"]
    assert main(argv, environ={}) == 1
    assert capsys.readouterr().err == "unknown video: approvals.yaml\n"


def test_stray_approvals_file_does_not_hide_real_unreadable_video(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    (world.clone / "videos" / "approvals.yaml").write_text("x\n")
    world.write("format: 2\n")
    assert main(["check", str(world.clone), "--pin", world.pin], environ={}) == 1
    results = json.loads(capsys.readouterr().out)["results"]
    bad = [(r["video"], r.get("problem")) for r in results if "problem" in r]
    assert bad == [(VIDEO, "approvals.yaml unreadable: unsupported format version: 2")]


def _delete_unsigned(world: World) -> None:
    (world.folder / "approvals.yaml").unlink()
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent deletes the file")


def test_commit_dates_cannot_reorder_a_restore_before_its_signed_ancestor(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.write(world.approvals_text(**{**ALL_PASS, "codec": "fail"}))
    signed_commit(world.clone, world.approver, "s", when="2026-12-05T10:00:00+00:00")
    git(world.clone, "branch", "side")
    world.commit_unsigned(**ALL_PASS)
    _delete_unsigned(world)
    world.sign(world.approver, **ALL_PASS)  # the owner restores without reviewing
    (world.clone / "u2.txt").write_text("x\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "u2")
    git(world.clone, "checkout", "-q", "side")
    (world.clone / "side.txt").write_text("x\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "late", when="2027-01-01T00:00:00+00:00")
    git(world.clone, "checkout", "-q", "main")
    git(world.clone, "merge", "-q", "--no-ff", "--no-edit", "side")
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_signed_records_that_did_not_count_still_arm_the_deletion_break(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.write("format: 1\nrecords:\n  - [broken\n")
    git(world.clone, "commit", "-qm", "agent creates a broken file")
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    world.commit_unsigned(**ALL_PASS)
    _delete_unsigned(world)
    world.sign(world.approver, **ALL_PASS)  # the owner restores without reviewing
    # The signed fail never counted (it followed a broken file); neither does
    # the laundered pass.
    assert world.check(capsys, world.pin)["codec"] == "pending"


def test_signed_merge_records_still_arm_the_deletion_break(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    git(world.clone, "checkout", "-qb", "side")
    world.commit_unsigned(**{**ALL_PASS, "codec": "fail"})
    git(world.clone, "checkout", "-q", "main")
    (world.clone / "o.txt").write_text("x\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "o")
    git(world.clone, "merge", "-q", "--no-ff", "--no-commit", "side")
    signed_commit(world.clone, world.approver, "m", when="2026-12-03T10:00:00+00:00")
    world.commit_unsigned(**ALL_PASS)
    _delete_unsigned(world)
    world.sign(world.approver, **ALL_PASS)
    assert world.check(capsys, world.pin)["codec"] == "pending"


def test_restore_on_a_branch_dated_before_its_signed_ancestor(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.write(world.approvals_text(**{**ALL_PASS, "codec": "fail"}))
    signed_commit(world.clone, world.approver, "s", when="2035-01-01T00:00:00+00:00")
    git(world.clone, "checkout", "-qb", "z")
    world.write(world.approvals_text(**ALL_PASS))
    git(world.clone, "commit", "-qm", "u", when="1990-01-01T00:00:00+00:00")
    (world.folder / "approvals.yaml").unlink()
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "d", when="1990-01-02T00:00:00+00:00")
    world.write(world.approvals_text(**ALL_PASS))
    signed_commit(world.clone, world.approver, "r", when="1971-05-01T00:00:00+00:00")
    git(world.clone, "checkout", "-q", "main")
    (world.clone / "m.txt").write_text("x\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "m", when="2050-01-01T00:00:00+00:00")
    git(world.clone, "checkout", "-q", "z")
    git(
        world.clone,
        *("merge", "-q", "--no-ff", "--no-edit", "main"),
        when="1971-03-01T00:00:00+00:00",
    )
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_signed_empty_list_after_signed_records_keeps_the_break(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    world.write("format: 1\nrecords: []\n")
    signed_commit(world.clone, world.approver, "e", when="2026-12-02T11:00:00+00:00")
    world.commit_unsigned(**ALL_PASS)
    _delete_unsigned(world)
    world.sign(world.approver, **ALL_PASS)
    assert world.check(capsys, world.pin)["codec"] == "fail"


def _touch(world: World, name: str) -> None:
    (world.clone / name).write_text(f"{name}\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", name)


def _signed_merge(world: World, *branches: str) -> None:
    git(world.clone, "merge", "-q", "--no-ff", "--no-commit", *branches)
    signed_commit(world.clone, world.approver, "m", when="2026-12-03T10:00:00+00:00")


def _side_with(world: World, text: str, name: str = "side") -> None:
    git(world.clone, "checkout", "-qb", name)
    world.write(text)
    git(world.clone, "commit", "-qm", f"agent on {name}")
    git(world.clone, "checkout", "-q", "main")


def _delete_then_restore_signed(world: World) -> None:
    _delete_unsigned(world)
    world.sign(world.approver, **ALL_PASS)  # the owner restores without reviewing


def test_signed_fail_flipped_after_a_signed_merge_never_counts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    git(world.clone, "checkout", "-qb", "side")
    world.sign(world.approver, **{**ALL_PASS, "codec": "fail"})
    git(world.clone, "checkout", "-q", "main")
    _touch(world, "o.txt")
    _signed_merge(world, "side")
    world.commit_unsigned(**ALL_PASS)
    _delete_then_restore_signed(world)
    assert world.check(capsys, world.pin)["codec"] == "fail"


def test_signed_octopus_merge_arms_the_deletion_break(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    _side_with(world, world.approvals_text(**{**ALL_PASS, "codec": "fail"}), "p1")
    git(world.clone, "checkout", "-qb", "p2")
    _touch(world, "p2.txt")
    git(world.clone, "checkout", "-q", "main")
    _touch(world, "o.txt")
    _signed_merge(world, "p1", "p2")
    world.commit_unsigned(**ALL_PASS)
    _delete_then_restore_signed(world)
    assert world.check(capsys, world.pin)["codec"] == "pending"


def test_unsigned_merge_does_not_arm_so_first_creation_counts(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    _side_with(world, world.approvals_text(**{**ALL_PASS, "codec": "fail"}))
    _touch(world, "o.txt")
    git(world.clone, "merge", "-q", "--no-ff", "--no-edit", "side")
    _delete_then_restore_signed(world)
    assert world.check(capsys, world.pin) == ALL_PASS


def test_signed_merge_with_empty_records_does_not_arm(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    _side_with(world, "format: 1\nrecords: []\n")
    _touch(world, "o.txt")
    _signed_merge(world, "side")
    _delete_then_restore_signed(world)
    assert world.check(capsys, world.pin) == ALL_PASS


def test_signed_merge_with_a_broken_file_does_not_arm(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    _side_with(world, "format: 1\nrecords:\n  - [broken\n")
    _touch(world, "o.txt")
    _signed_merge(world, "side")
    _delete_then_restore_signed(world)
    assert world.check(capsys, world.pin) == ALL_PASS
