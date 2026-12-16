"""Agents verify approval signatures against pinned keys (#6, ADR-0002).

Ports the regression tests of life-os PR #70 (ADR-0006), plus the path rename.
"""

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from tests.gitkeys import allowed_signers, git, make_key, signed_commit

from channel_format.cli import main
from channel_format.contract import channel_contract
from channel_format.repo import Phase, load_channel_repo
from channel_format.verify import (
    ENV_PINS,
    LEGACY_SIGNERS_FILE,
    PRINCIPAL,
    SIGNERS_FILE,
    fingerprint,
    rework_reason,
    verify_approvals,
)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = "why-primes-matter"
APPROVALS = f"videos/{VIDEO}/approvals.yaml"


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.clone = tmp_path / "math-shorts"
        shutil.copytree(FIXTURES / "channel-repo", self.clone)
        for approvals in self.clone.glob("videos/*/approvals.yaml"):
            approvals.unlink()
        keys = tmp_path / "keys"
        self.approver = make_key(keys, "approver")
        self.rotated = make_key(keys, "approver-2")
        self.stranger = make_key(keys, "stranger")
        self.set_signers(self.approver)
        git(self.clone, "init", "-q", "-b", "main")
        git(self.clone, "add", ".")
        git(self.clone, "commit", "-qm", "init")
        self.topic_commit = git(self.clone, "rev-parse", "HEAD").strip()

    def set_signers(self, *keys: Path) -> None:
        path = self.clone / SIGNERS_FILE
        path.parent.mkdir(exist_ok=True)
        allowed_signers(path, *keys)

    def write_approval(self) -> None:
        (self.clone / APPROVALS).write_text(
            "format: 1\nrecords:\n"
            "  - phase: topic_selection\n"
            "    decision: approved\n"
            "    approver: owner-sub\n"
            f"    commit: {self.topic_commit}\n"
            '    at: "2026-12-02T10:00:00Z"\n'
        )
        git(self.clone, "add", "-A")

    def approve(self, key: Path, when: str = "2026-12-02T10:00:00+00:00") -> str:
        self.write_approval()
        return signed_commit(self.clone, key, "approve", when=when)

    def agent_replaces_key(self) -> None:
        """An agent with push access swaps the repo file for its own key."""
        self.set_signers(self.stranger)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "my key now")


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def fingerprint_of(key: Path) -> str:
    return fingerprint(key.with_suffix(".pub").read_text())


def _blob(key: Path) -> str:
    return key.with_suffix(".pub").read_text().split()[1]


def test_signers_file_has_an_app_neutral_path() -> None:
    assert SIGNERS_FILE == ".channel-format/allowed_signers"
    assert LEGACY_SIGNERS_FILE == ".lifeos/allowed_signers"


def test_fingerprint_matches_ssh_keygen(world: World) -> None:
    pub = world.approver.with_suffix(".pub")
    expected = subprocess.run(
        ["ssh-keygen", "-lf", str(pub)], check=True, capture_output=True, text=True
    ).stdout.split()[1]
    assert expected.startswith("SHA256:")
    assert fingerprint(pub.read_text()) == expected


def test_valid_approval_with_pinned_key_is_in_force(world: World) -> None:
    world.approve(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.signature_check is True
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
    assert verdict.in_force[Phase.TOPIC_SELECTION].commit == world.topic_commit
    assert verdict.trusted_keys == [fingerprint_of(world.approver)]
    assert verdict.unpinned_keys == []
    assert verdict.ignored == []
    assert verdict.problems == []


def test_unsigned_approval_is_ignored(world: World) -> None:
    world.write_approval()
    git(world.clone, "commit", "-qm", "unsigned")
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert len(verdict.ignored) == 1


def test_key_replaced_in_repo_is_ignored_and_reported(world: World) -> None:
    world.agent_replaces_key()
    world.approve(world.stranger)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []
    assert verdict.unpinned_keys == [fingerprint_of(world.stranger)]
    assert len(verdict.ignored) == 1


def test_unpinned_key_added_next_to_approver_does_not_count(world: World) -> None:
    world.set_signers(world.approver, world.stranger)
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "add my key")
    world.approve(world.stranger)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert verdict.unpinned_keys == [fingerprint_of(world.stranger)]


# Signature check off without pins (ADR-0006, owner decision from life-os).


def _commit_unsigned_approval(world: World) -> None:
    (world.clone / SIGNERS_FILE).unlink()
    world.write_approval()
    git(world.clone, "commit", "-qm", "unsigned approval, no keys file")


def test_without_pins_an_unsigned_approval_counts(world: World) -> None:
    _commit_unsigned_approval(world)
    verdict = verify_approvals(world.clone, VIDEO, [])
    assert verdict.signature_check is False
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
    assert verdict.in_force[Phase.TOPIC_SELECTION].commit == world.topic_commit
    assert verdict.ignored == []
    assert verdict.removed == []
    assert verdict.trusted_keys == []
    assert verdict.unpinned_keys == []
    assert verdict.problems == []


def test_without_pins_a_signed_approval_counts_too(world: World) -> None:
    world.approve(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [])
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
    assert verdict.trusted_keys == []


def test_without_pins_an_uncommitted_record_does_not_count(world: World) -> None:
    world.write_approval()
    verdict = verify_approvals(world.clone, VIDEO, [])
    assert verdict.in_force == {}
    assert len(verdict.ignored) == 1


def test_without_pins_an_approval_still_expires_when_its_file_changes(
    world: World,
) -> None:
    _commit_unsigned_approval(world)
    topic = world.clone / "videos" / VIDEO / "topic.md"
    topic.write_text(topic.read_text() + "\nedited\n")
    git(world.clone, "commit", "-qam", "edit topic")
    verdict = verify_approvals(world.clone, VIDEO, [])
    assert verdict.in_force == {}
    assert verdict.ignored == []


def test_without_pins_an_unsigned_rejection_gives_the_rework_reason(
    world: World,
) -> None:
    (world.clone / SIGNERS_FILE).unlink()
    world.write_approval()
    with (world.clone / APPROVALS).open("a") as handle:
        handle.write(
            "  - phase: topic_selection\n"
            "    decision: rejected\n"
            "    return_to: topic_selection\n"
            "    approver: owner-sub\n"
            f"    commit: {world.topic_commit}\n"
            '    at: "2026-12-03T10:00:00Z"\n'
            "    reason: Pick a narrower topic.\n"
        )
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "unsigned rejection")
    verdict = verify_approvals(world.clone, VIDEO, [])
    assert verdict.in_force == {}
    assert verdict.rejection is not None
    assert rework_reason(verdict) == "Pick a narrower topic."


def test_cli_without_pins_prints_unsigned_approvals(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    _commit_unsigned_approval(world)
    code = main(["verify", str(world.clone), "--video", VIDEO], environ={})
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {
        "signature_check": False,
        "approvals": [
            {
                "phase": "topic_selection",
                "approver": "owner-sub",
                "commit": world.topic_commit,
                "at": "2026-12-02T10:00:00Z",
            }
        ],
        "rejection": None,
        "ignored": [],
        "removed": [],
        "trusted_keys": [],
        "unpinned_keys": [],
        "problems": [],
    }


def test_verify_help_says_the_signature_check_needs_a_pin(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["verify", "--help"], environ={})
    help_text = " ".join(capsys.readouterr().out.split())
    assert "Without pins the signature check is off" in help_text
    assert "ADR-0006" in help_text


def test_a_pin_turns_the_signature_check_on(world: World) -> None:
    _commit_unsigned_approval(world)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.signature_check is True
    assert verdict.in_force == {}
    assert len(verdict.ignored) == 1


def test_pinned_key_missing_from_repo_file_fails_closed(world: World) -> None:
    world.approve(world.approver)
    (world.clone / SIGNERS_FILE).unlink()
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []


def test_legacy_path_alone_fails_closed_and_names_the_migration(world: World) -> None:
    world.approve(world.approver)
    legacy = world.clone / LEGACY_SIGNERS_FILE
    legacy.parent.mkdir()
    (world.clone / SIGNERS_FILE).rename(legacy)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []
    assert any(
        LEGACY_SIGNERS_FILE in problem and SIGNERS_FILE in problem
        for problem in verdict.problems
    )


def test_revoked_pin_voids_its_approvals_even_if_repo_file_keeps_it(
    world: World,
) -> None:
    world.set_signers(world.approver, world.rotated)
    world.approve(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.rotated)])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == [fingerprint_of(world.rotated)]
    assert verdict.unpinned_keys == [fingerprint_of(world.approver)]


def test_rotation_keeps_old_approvals_while_both_keys_are_pinned(
    world: World,
) -> None:
    world.set_signers(world.approver, world.rotated)
    world.approve(world.approver)
    pins = [fingerprint_of(world.approver), fingerprint_of(world.rotated)]
    verdict = verify_approvals(world.clone, VIDEO, pins)
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}


def test_signed_record_removed_from_file_still_counts_as_removed(
    world: World,
) -> None:
    world.approve(world.approver)
    (world.clone / APPROVALS).write_text("format: 1\nrecords: []\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "drop it")
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert len(verdict.removed) == 1
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}


@pytest.mark.parametrize(
    "template",
    [
        "{p},x\\ ssh-ed25519 {st} ssh-ed25519 {lo}",
        "{p},'x ssh-ed25519 {st}' ssh-ed25519 {lo}",
        '{p} namespaces="git" ssh-ed25519 {st} {lo_fp}',
    ],
)
def test_crafted_line_cannot_smuggle_a_stranger_key(
    world: World, template: str
) -> None:
    line = template.format(
        p=PRINCIPAL,
        st=_blob(world.stranger),
        lo=_blob(world.approver),
        lo_fp=fingerprint_of(world.approver),
    )
    (world.clone / SIGNERS_FILE).write_text(line + "\n")
    world.approve(world.stranger)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}


def test_pinned_key_under_another_principal_is_not_trusted(world: World) -> None:
    allowed_signers(world.clone / SIGNERS_FILE, world.approver, principal="owner")
    world.approve(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []


def test_duplicate_pinned_key_is_listed_once(world: World) -> None:
    world.set_signers(world.approver, world.approver)
    world.approve(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.trusted_keys == [fingerprint_of(world.approver)]
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}


def test_oversized_line_fails_closed_fast(world: World) -> None:
    world.approve(world.approver)
    pub = world.approver.with_suffix(".pub").read_text().strip()
    (world.clone / SIGNERS_FILE).write_text(
        f'{PRINCIPAL} namespaces="git" {pub}\n' + f"{PRINCIPAL} " + "\\'" * 200_000
    )
    started = time.monotonic()
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert time.monotonic() - started < 1
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []
    assert any("too large" in problem for problem in verdict.problems)


def test_oversized_file_fails_closed(world: World) -> None:
    world.approve(world.approver)
    pub = world.approver.with_suffix(".pub").read_text().strip()
    line = f'{PRINCIPAL} namespaces="git" {pub}\n'
    (world.clone / SIGNERS_FILE).write_text(line * (65 * 1024 // len(line) + 1))
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert any("too large" in problem for problem in verdict.problems)


def test_pinned_key_with_wrong_declared_type_is_reported(world: World) -> None:
    world.approve(world.approver)
    (world.clone / SIGNERS_FILE).write_text(
        f'{PRINCIPAL} namespaces="git" ssh-rsa {_blob(world.approver)}\n'
    )
    pin = fingerprint_of(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [pin])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []
    assert any(pin in problem and "type" in problem for problem in verdict.problems)


def test_signature_fingerprint_must_itself_be_pinned(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Second barrier: ssh's reported key must be pinned, not only the file's."""
    world.approve(world.approver)
    import channel_format.verify as verify

    real = verify.run_git

    def lying_ssh(*args: object, **kwargs: object) -> verify.GitRun:
        done = real(*args, **kwargs)  # type: ignore[arg-type]
        stderr = done.stderr.replace(fingerprint_of(world.approver), "SHA256:other")
        return verify.GitRun(done.returncode, done.stdout, stderr)

    monkeypatch.setattr(verify, "run_git", lying_ssh)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.trusted_keys == [fingerprint_of(world.approver)]
    assert verdict.in_force == {}
    assert len(verdict.ignored) == 1


def test_cli_prints_json_and_reads_pins_from_env(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    pin = fingerprint_of(world.approver)
    code = main(["verify", str(world.clone), "--video", VIDEO], environ={ENV_PINS: pin})
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {
        "signature_check": True,
        "approvals": [
            {
                "phase": "topic_selection",
                "approver": "owner-sub",
                "commit": world.topic_commit,
                "at": "2026-12-02T10:00:00Z",
            }
        ],
        "rejection": None,
        "ignored": [],
        "removed": [],
        "trusted_keys": [pin],
        "unpinned_keys": [],
        "problems": [],
    }


def test_cli_pin_flag_wins_over_env(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    pin = fingerprint_of(world.approver)
    code = main(
        ["verify", str(world.clone), "--video", VIDEO, "--pin", pin],
        environ={ENV_PINS: "SHA256:other"},
    )
    assert code == 0
    assert len(json.loads(capsys.readouterr().out)["approvals"]) == 1


def test_cli_ignores_the_old_life_os_pin_variable(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    code = main(
        ["verify", str(world.clone), "--video", VIDEO],
        environ={"LIFEOS_AGENT_SIGNER_PINS": fingerprint_of(world.approver)},
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    # The old variable is not read, so it does not turn the check on (ADR-0006).
    assert out["signature_check"] is False
    assert out["trusted_keys"] == []


def test_cli_without_pins_counts_a_signed_approval_without_checking_it(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    code = main(["verify", str(world.clone), "--video", VIDEO], environ={})
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["signature_check"] is False
    assert len(out["approvals"]) == 1
    assert out["ignored"] == []
    assert out["trusted_keys"] == []


def test_cli_unknown_video_is_an_error(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["verify", str(world.clone), "--video", "nope"], environ={})
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == "unknown or unreadable video: nope\n"


def test_cli_missing_clone_is_unreadable_clone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nope"
    code = main(["verify", str(missing), "--video", VIDEO], environ={})
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == f"unreadable clone: {missing}\n"


def test_cli_reports_problems(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    (world.clone / SIGNERS_FILE).write_text("x" * (70 * 1024))
    env = {ENV_PINS: fingerprint_of(world.approver)}
    code = main(["verify", str(world.clone), "--video", VIDEO], environ=env)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["approvals"] == []
    assert any("too large" in problem for problem in out["problems"])


def test_cli_without_pins_does_not_read_the_signers_file(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    (world.clone / SIGNERS_FILE).write_text("x" * (70 * 1024))
    code = main(["verify", str(world.clone), "--video", VIDEO], environ={})
    assert code == 0
    assert json.loads(capsys.readouterr().out)["problems"] == []


def test_console_script_runs(world: World) -> None:
    done = subprocess.run(
        ["uv", "run", "--quiet", "channel-format", "verify", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0
    assert "--pin" in done.stdout


# Attack tests requested by the owner after the independent security review.


def test_p1_legacy_file_and_legacy_env_pin_trust_no_key(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    legacy = world.clone / LEGACY_SIGNERS_FILE
    legacy.parent.mkdir()
    (world.clone / SIGNERS_FILE).rename(legacy)
    code = main(
        ["verify", str(world.clone), "--video", VIDEO],
        environ={"LIFEOS_AGENT_SIGNER_PINS": fingerprint_of(world.approver)},
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    # Neither legacy name turns the check on; no key is trusted (ADR-0006).
    assert out["signature_check"] is False
    assert out["trusted_keys"] == []


def test_p2_pinned_key_under_old_life_os_principal_is_not_trusted(
    world: World,
) -> None:
    allowed_signers(world.clone / SIGNERS_FILE, world.approver, principal="life-os")
    world.approve(world.approver)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert verdict.trusted_keys == []


def _padded_file(world: World, size: int, line: int) -> bytes:
    """Valid key line, one comment line of `line` bytes, total `size` bytes."""
    pub = world.approver.with_suffix(".pub").read_text().strip()
    head = f'{PRINCIPAL} namespaces="git" {pub}\n'.encode()
    long_line = b"#" + b"x" * (line - 1) + b"\n"
    rest = size - len(head) - len(long_line)
    fillers = b""
    while rest > 0:
        chunk = min(rest, 4096)
        fillers += b"#" * (chunk - 1) + b"\n" if chunk > 1 else b"\n"
        rest -= chunk
    data = head + long_line + fillers
    assert len(data) == size
    return data


@pytest.mark.parametrize(
    ("size", "line", "accepted"),
    [
        (64 * 1024, 8 * 1024, True),
        (64 * 1024 + 1, 8 * 1024, False),
        (32 * 1024, 8 * 1024 + 1, False),
    ],
)
def test_p4_p5_size_limits_are_inclusive(
    world: World, size: int, line: int, accepted: bool
) -> None:
    world.approve(world.approver)
    (world.clone / SIGNERS_FILE).write_bytes(_padded_file(world, size, line))
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    if accepted:
        assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
        assert verdict.problems == []
    else:
        assert verdict.in_force == {}
        assert verdict.trusted_keys == []
        assert any("too large" in problem for problem in verdict.problems)


def test_p7_unsigned_merge_bringing_a_record_is_ignored(world: World) -> None:
    git(world.clone, "checkout", "-qb", "side")
    world.write_approval()
    git(world.clone, "commit", "-qm", "unsigned record")
    git(world.clone, "checkout", "-q", "main")
    git(world.clone, "merge", "-q", "--no-ff", "--no-edit", "side")
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert verdict.in_force == {}
    assert len(verdict.ignored) == 1


def test_p11_repo_without_head_is_a_git_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone = tmp_path / "fresh"
    shutil.copytree(FIXTURES / "channel-repo", clone)
    key = make_key(tmp_path / "keys", "approver")
    (clone / SIGNERS_FILE).parent.mkdir()
    allowed_signers(clone / SIGNERS_FILE, key)
    git(clone, "init", "-q", "-b", "main")
    code = main(
        ["verify", str(clone), "--video", VIDEO, "--pin", fingerprint_of(key)],
        environ={},
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.startswith("cannot read git history: ")


def test_i11_clone_gpg_ssh_program_is_not_used(world: World, tmp_path: Path) -> None:
    """#11: a program planted in the clone's .git/config never runs."""
    world.approve(world.approver)
    marker = tmp_path / "planted-ran"
    planted = tmp_path / "planted.sh"
    planted.write_text(f"#!/bin/sh\ntouch {marker}\nexit 1\n")
    planted.chmod(0o755)
    git(world.clone, "config", "gpg.ssh.program", str(planted))
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert not marker.exists()
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}


def test_i11_clone_revocation_file_is_not_used(world: World) -> None:
    """#11: a revocation file named in the clone's .git/config is ignored."""
    world.approve(world.approver)
    git(
        world.clone,
        "config",
        "gpg.ssh.revocationFile",
        str(world.approver.with_suffix(".pub")),
    )
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
    assert verdict.problems == []


def test_i11_pin_flag_is_split_on_commas_and_whitespace(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    pin = fingerprint_of(world.approver)
    code = main(
        ["verify", str(world.clone), "--video", VIDEO, "--pin", f"SHA256:other, {pin}"],
        environ={},
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["approvals"]) == 1
    assert out["trusted_keys"] == [pin]
    assert out["unpinned_keys"] == []


def test_i11_legacy_file_next_to_new_one_is_reported_as_ignored(world: World) -> None:
    world.approve(world.approver)
    legacy = world.clone / LEGACY_SIGNERS_FILE
    legacy.parent.mkdir()
    allowed_signers(legacy, world.stranger)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
    assert verdict.trusted_keys == [fingerprint_of(world.approver)]
    assert verdict.problems == [
        f"{LEGACY_SIGNERS_FILE} is ignored; delete it (ADR-0002 migration)"
    ]


def test_i11_empty_pin_flag_does_not_fall_back_to_env(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.approve(world.approver)
    code = main(
        ["verify", str(world.clone), "--video", VIDEO, "--pin", " , "],
        environ={ENV_PINS: fingerprint_of(world.approver)},
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    # The blank flag replaces the env pins: no pin, so the check is off.
    assert out["signature_check"] is False
    assert out["trusted_keys"] == []


def _planted_program(tmp_path: Path, block: str, pin: str) -> Path:
    """Signs with a fake `block` signature and calls every signature good."""
    program = tmp_path / "planted-gpg.sh"
    program.write_text(
        "#!/bin/sh\n"
        'case " $* " in *" -bsau "*|*" -bsau"*)\n'
        "  cat >/dev/null\n"
        f"  printf -- '-----BEGIN {block}-----\\nZmFrZQ==\\n-----END {block}-----\\n'\n"
        "  echo '[GNUPG:] SIG_CREATED D 22 8 00 1 AAAA' >&2\n"
        "  exit 0;;\n"
        "esac\n"
        "cat >/dev/null\n"
        "echo '[GNUPG:] NEWSIG'\n"
        "echo '[GNUPG:] GOODSIG AAAA approver'\n"
        "echo '[GNUPG:] VALIDSIG AAAA 2026-12-02 0 4 0 22 8 00 AAAA'\n"
        "echo '[GNUPG:] TRUST_ULTIMATE 0 pgp'\n"
        f"echo 'Good \"git\" signature for {PRINCIPAL} with ED25519 key {pin}'\n"
        f"echo 'Good \"git\" signature for {PRINCIPAL} with ED25519 key {pin}' >&2\n"
        "exit 0\n"
    )
    program.chmod(0o755)
    return program


@pytest.mark.parametrize(
    ("setting", "fmt", "block"),
    [
        ("gpg.program", "openpgp", "PGP SIGNATURE"),
        ("gpg.x509.program", "x509", "SIGNED MESSAGE"),
    ],
)
def test_i11_planted_non_ssh_program_never_decides(
    world: World, tmp_path: Path, setting: str, fmt: str, block: str
) -> None:
    """#11: only SSH signatures count; a planted PGP/x509 program is never run."""
    pin = fingerprint_of(world.approver)
    program = _planted_program(tmp_path, block, pin)
    world.write_approval()
    git(
        world.clone,
        *("-c", f"gpg.format={fmt}", "-c", f"{setting}={program}"),
        *("-c", "user.signingkey=AAAA", "commit", "-q", "-S", "-m", "approve"),
    )
    assert block in git(world.clone, "cat-file", "commit", "HEAD")
    git(world.clone, "config", setting, str(program))
    git(world.clone, "config", "gpg.openpgp.program", str(program))
    verdict = verify_approvals(world.clone, VIDEO, [pin])
    assert verdict.trusted_keys == [pin]
    assert verdict.in_force == {}
    assert len(verdict.ignored) == 1


@pytest.mark.parametrize("kind", ["include.path", "includeIf.gitdir"])
def test_i11_ssh_program_via_include_is_not_used(
    world: World, tmp_path: Path, kind: str
) -> None:
    world.approve(world.approver)
    marker = tmp_path / "planted-ran"
    planted = tmp_path / "planted.sh"
    planted.write_text(f"#!/bin/sh\ntouch {marker}\nexit 1\n")
    planted.chmod(0o755)
    included = tmp_path / "included.gitconfig"
    included.write_text(f'[gpg "ssh"]\n\tprogram = {planted}\n')
    key = (
        "include.path"
        if kind == "include.path"
        else f"includeIf.gitdir:{world.clone}/.path"
    )
    git(world.clone, "config", key, str(included))
    assert git(world.clone, "config", "gpg.ssh.program").strip() == str(planted)
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert not marker.exists()
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}


@pytest.mark.parametrize("value", ["", " ", ",", ",,,", "\t", "\n", " \t,\n"])
def test_i11_blank_pin_values_trust_no_key_and_turn_the_check_off(
    world: World, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    world.approve(world.approver)
    code = main(
        ["verify", str(world.clone), "--video", VIDEO, "--pin", value],
        environ={ENV_PINS: fingerprint_of(world.approver)},
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["signature_check"] is False
    assert out["trusted_keys"] == []


def test_i11_pinned_key_only_in_legacy_file_is_not_used(world: World) -> None:
    world.approve(world.rotated)
    legacy = world.clone / LEGACY_SIGNERS_FILE
    legacy.parent.mkdir()
    allowed_signers(legacy, world.rotated)
    pins = [fingerprint_of(world.approver), fingerprint_of(world.rotated)]
    verdict = verify_approvals(world.clone, VIDEO, pins)
    assert verdict.trusted_keys == [fingerprint_of(world.approver)]
    assert verdict.in_force == {}
    assert any(LEGACY_SIGNERS_FILE in problem for problem in verdict.problems)


def test_i11_broken_legacy_symlink_is_reported_as_ignored(world: World) -> None:
    world.approve(world.approver)
    legacy = world.clone / LEGACY_SIGNERS_FILE
    legacy.parent.mkdir()
    legacy.symlink_to(world.clone / "missing-target")
    verdict = verify_approvals(world.clone, VIDEO, [fingerprint_of(world.approver)])
    assert set(verdict.in_force) == {Phase.TOPIC_SELECTION}
    assert verdict.problems == [
        f"{LEGACY_SIGNERS_FILE} is ignored; delete it (ADR-0002 migration)"
    ]


def _storyboard_world(world: World, contract: int | None = 4) -> str:
    """Adds a storyboard to the video and returns the commit that wrote it."""
    if contract is not None:
        yaml_path = world.clone / "channel.yaml"
        yaml_path.write_text(
            yaml_path.read_text().replace(
                "format: 1\n", f"format: 1\ncontract: {contract}\n", 1
            )
        )
    folder = world.clone / "videos" / VIDEO
    (folder / "storyboard.md").write_text("## s1 (hook)\nassets: brand-logo-main\n")
    (folder / "storyboard.json").write_text('{"panels": []}')
    (folder / "images").mkdir()
    (folder / "images" / "s1.png").write_bytes(b"\x89PNG one")
    video_yaml = folder / "video.yaml"
    video_yaml.write_text(
        video_yaml.read_text().replace(
            "assets:",
            "  storyboard:\n    - storyboard.md\n    - storyboard.json\nassets:",
        )
    )
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "storyboard")
    commit = git(world.clone, "rev-parse", "HEAD").strip()
    (world.clone / APPROVALS).write_text(
        "format: 1\nrecords:\n"
        "  - phase: storyboard\n"
        "    decision: approved\n"
        "    approver: owner-sub\n"
        f"    commit: {commit}\n"
        '    at: "2026-12-02T10:00:00Z"\n'
    )
    git(world.clone, "add", "-A")
    signed_commit(
        world.clone,
        world.approver,
        "approve storyboard",
        when="2026-12-02T10:00:00+00:00",
    )
    return commit


@pytest.mark.parametrize(
    "change", ["images/s1.png", "images/s2.png", "storyboard.json", "storyboard.md"]
)
def test_storyboard_approval_expires_when_any_bound_file_changes(
    world: World, change: str
) -> None:
    _storyboard_world(world)
    pins = [fingerprint_of(world.approver)]
    assert Phase.STORYBOARD in verify_approvals(world.clone, VIDEO, pins).in_force
    path = world.clone / "videos" / VIDEO / change
    path.write_bytes(b"\x89PNG two" if change.endswith(".png") else b"changed\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent edits")
    assert Phase.STORYBOARD not in verify_approvals(world.clone, VIDEO, pins).in_force


def test_storyboard_approval_expires_when_a_panel_image_is_deleted(
    world: World,
) -> None:
    _storyboard_world(world)
    pins = [fingerprint_of(world.approver)]
    git(world.clone, "rm", "-q", f"videos/{VIDEO}/images/s1.png")
    git(world.clone, "commit", "-qm", "drop image")
    assert Phase.STORYBOARD not in verify_approvals(world.clone, VIDEO, pins).in_force


@pytest.mark.parametrize("contract", [None, 3])
def test_v3_storyboard_approval_ignores_images_and_json(
    world: World, contract: int | None
) -> None:
    _storyboard_world(world, contract)
    folder = world.clone / "videos" / VIDEO
    video_yaml = folder / "video.yaml"
    video_yaml.write_text(video_yaml.read_text().replace("    - storyboard.json\n", ""))
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "list only storyboard.md")
    pins = [fingerprint_of(world.approver)]
    # re-approve at the new head of storyboard.md is not needed: video.yaml is not bound
    assert Phase.STORYBOARD in verify_approvals(world.clone, VIDEO, pins).in_force
    (folder / "images" / "s1.png").write_bytes(b"\x89PNG two")
    (folder / "storyboard.json").write_text("changed\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent edits")
    assert Phase.STORYBOARD in verify_approvals(world.clone, VIDEO, pins).in_force


def test_downgrading_contract_does_not_keep_a_v4_storyboard_approval(
    world: World,
) -> None:
    """channel.yaml is unsigned: an agent dropping `contract: 4` after the
    approval must not shrink what the approval binds."""
    _storyboard_world(world)
    folder = world.clone / "videos" / VIDEO
    yaml_path = world.clone / "channel.yaml"
    yaml_path.write_text(yaml_path.read_text().replace("contract: 4\n", ""))
    video_yaml = folder / "video.yaml"
    video_yaml.write_text(video_yaml.read_text().replace("    - storyboard.json\n", ""))
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "back to v3")
    (folder / "images" / "s1.png").write_bytes(b"\x89PNG two")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent edits image")
    pins = [fingerprint_of(world.approver)]
    assert Phase.STORYBOARD not in verify_approvals(world.clone, VIDEO, pins).in_force


def _set_contract(world: World, line: str | None, message: str) -> None:
    yaml_path = world.clone / "channel.yaml"
    kept = [
        row
        for row in yaml_path.read_text().splitlines()
        if not row.startswith("contract:")
    ]
    if line is not None:
        kept.insert(kept.index("format: 1") + 1, line)
    yaml_path.write_text("\n".join(kept) + "\n")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", message)


def _edit_image(world: World) -> None:
    (world.clone / "videos" / VIDEO / "images" / "s1.png").write_bytes(b"\x89PNG two")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "agent edits image")


def test_downgrade_keeps_binding_when_storyboard_commit_predates_opt_in(
    world: World,
) -> None:
    commit = _storyboard_world(world, contract=None)
    _set_contract(world, "contract: 4", "opt in to v4")
    pins = [fingerprint_of(world.approver)]
    verdict = verify_approvals(world.clone, VIDEO, pins)
    assert verdict.in_force[Phase.STORYBOARD].commit == commit
    _set_contract(world, None, "back to v3")
    _edit_image(world)
    assert Phase.STORYBOARD not in verify_approvals(world.clone, VIDEO, pins).in_force


def test_downgrade_inside_the_approved_commit_keeps_binding(world: World) -> None:
    _storyboard_world(world)
    _set_contract(world, None, "drop")
    _set_contract(world, "contract: 4", "re-add")
    _set_contract(world, None, "drop again")
    _edit_image(world)
    pins = [fingerprint_of(world.approver)]
    assert Phase.STORYBOARD not in verify_approvals(world.clone, VIDEO, pins).in_force


def test_downgrade_keeps_binding_for_a_float_contract(world: World) -> None:
    _set_contract(world, "contract: 4.0", "opt in as float")
    _storyboard_world(world, contract=None)
    _set_contract(world, None, "back to v3")
    _edit_image(world)
    pins = [fingerprint_of(world.approver)]
    assert Phase.STORYBOARD not in verify_approvals(world.clone, VIDEO, pins).in_force


def test_v4_declared_through_a_symlinked_channel_yaml_still_binds(
    world: World,
) -> None:
    conf = world.clone / "conf"
    conf.mkdir()
    target = conf / "ch.yaml"
    text = (world.clone / "channel.yaml").read_text()
    target.write_text(text.replace("format: 1\n", "format: 1\ncontract: 4\n", 1))
    (world.clone / "channel.yaml").unlink()
    (world.clone / "channel.yaml").symlink_to("conf/ch.yaml")
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "symlinked channel.yaml")
    _storyboard_world(world, contract=None)
    ran_v4 = channel_contract(load_channel_repo(world.clone).channel) == 4
    target.write_text(target.read_text().replace("contract: 4\n", ""))
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "drop in target")
    _edit_image(world)
    pins = [fingerprint_of(world.approver)]
    in_force = verify_approvals(world.clone, VIDEO, pins).in_force
    assert not (ran_v4 and Phase.STORYBOARD in in_force)


def test_v4_declared_in_a_case_variant_channel_yaml_still_binds(
    world: World,
) -> None:
    if not (world.clone / "CHANNEL.YAML").exists():
        pytest.skip("case-sensitive file system")
    text = (world.clone / "channel.yaml").read_text()
    git(world.clone, "rm", "-q", "channel.yaml")
    upper = world.clone / "Channel.yaml"
    upper.write_text(text.replace("format: 1\n", "format: 1\ncontract: 4\n", 1))
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "Channel.yaml v4")
    _storyboard_world(world, contract=None)
    ran_v4 = channel_contract(load_channel_repo(world.clone).channel) == 4
    upper.write_text(upper.read_text().replace("contract: 4\n", ""))
    git(world.clone, "add", "-A")
    git(world.clone, "commit", "-qm", "drop")
    _edit_image(world)
    pins = [fingerprint_of(world.approver)]
    in_force = verify_approvals(world.clone, VIDEO, pins).in_force
    assert not (ran_v4 and Phase.STORYBOARD in in_force)


def test_contract_needs_a_regular_channel_yaml(tmp_path: Path) -> None:
    (tmp_path / "real.yaml").write_text(
        "format: 1\ncontract: 4\nprefix: c\nid: c\nname: C\n"
    )
    (tmp_path / "channel.yaml").symlink_to("real.yaml")
    repo = load_channel_repo(tmp_path)
    assert channel_contract(repo.channel) == 3
    assert any(i.reason == "channel.yaml is a symlink" for i in repo.issues)
