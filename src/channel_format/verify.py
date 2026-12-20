"""Agent-side verification of approvals (ADR-0002, ADR-0006, life-os ADR-0006).

The signature check is off unless the agent is given at least one pin
(ADR-0006): then every record a commit reachable from `HEAD` introduced
counts, with the same history and expiry rules, and the signers file is not
read. With pins, the rest of this docstring applies.

A channel repo carries the approvers' public signing keys at
`.channel-format/allowed_signers`, but agents can push to it, so the file is
never trusted on its own. A key is used only when its SHA-256 fingerprint is
in the pin list the owner gives the agent outside the channel repo (`--pin` or
`CHANNEL_FORMAT_SIGNER_PINS`). With no key both in the file and pinned, no
approval counts (fail closed). Offline: `git` and `ssh-keygen` only.
"""

import base64
import binascii
import hashlib
import os
import re
import shlex
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter

from channel_format.checks import bound_files
from channel_format.contract import channel_contract
from channel_format.files import FileRuleError, check_bound, tree_collisions
from channel_format.gitcmd import GitError, GitRun, git_output, run_git
from channel_format.repo import (
    PHASES,
    VIDEOS_DIR,
    Approval,
    ChannelRepo,
    ContractVersion,
    Decision,
    Phase,
    Video,
    load_channel_repo,
)
from channel_format.signing import SignedApprovals, active_approvals, split_by_history
from channel_format.yaml_subset import parse_yaml

PRINCIPAL: Final = "channel-approver"
"""Principal of approver keys in the signers file (ADR-0002)."""

SIGNERS_FILE: Final = ".channel-format/allowed_signers"
LEGACY_SIGNERS_FILE: Final = ".lifeos/allowed_signers"
ENV_PINS: Final = "CHANNEL_FORMAT_SIGNER_PINS"
MAX_FILE_BYTES: Final = 64 * 1024
MAX_LINE_BYTES: Final = 8 * 1024
_KEY_TYPE: Final = re.compile(r"^(ssh-|ecdsa-|sk-)")
_GOOD: Final = re.compile(
    rf'^Good "git" signature for {re.escape(PRINCIPAL)} with \S+ key '
    r"(?P<fp>SHA256:\S+)$"
)


@dataclass(slots=True)
class AgentVerdict:
    """What an agent may rely on, and what it must ignore."""

    signature_check: bool = False
    """True when pins were given, so only records signed by a pinned key count."""
    in_force: dict[Phase, Approval] = field(default_factory=lambda: {})
    rejection: Approval | None = None
    """The current signed rejection: the latest trusted record, if a rejection."""
    ignored: list[Approval] = field(default_factory=lambda: [])
    removed: list[Approval] = field(default_factory=lambda: [])
    trusted_keys: list[str] = field(default_factory=lambda: [])
    unpinned_keys: list[str] = field(default_factory=lambda: [])
    problems: list[str] = field(default_factory=lambda: [])


def fingerprint(public_key: str) -> str:
    """`SHA256:…` of an OpenSSH public key line (same as `ssh-keygen -lf`)."""
    tokens = public_key.split()
    for index, token in enumerate(tokens[:-1]):
        if _KEY_TYPE.match(token) and (blob := _decode(tokens[index + 1])):
            return _sha256(blob)
    raise ValueError("not an OpenSSH public key")


def format_utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def describe(record: Approval) -> str:
    return f"{record.phase.value} {record.decision.value} at {format_utc(record.at)}"


def _sha256(blob: bytes) -> str:
    digest = hashlib.sha256(blob).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def _decode(text: str) -> bytes | None:
    try:
        return base64.b64decode(text, validate=True)
    except binascii.Error:
        return None


def _blob_type(blob: bytes) -> str | None:
    """The key type an OpenSSH public key blob declares, or None if malformed."""
    if len(blob) < 4:
        return None
    size = int.from_bytes(blob[:4], "big")
    if len(blob) < 4 + size:
        return None
    return blob[4 : 4 + size].decode("ascii", errors="replace")


def _approver_keys(text: str, problems: list[str]) -> list[tuple[str, str, str]]:
    """(fingerprint, key type, base64 blob) of each `PRINCIPAL` key in the file.

    The repo file is only a source of key blobs: its principals and options
    never reach `ssh-keygen`, because shlex and ssh can read one line
    differently. The caller rebuilds every line it hands to ssh.
    """
    keys: list[tuple[str, str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            tokens = shlex.split(line)
        except ValueError:
            problems.append("unparsable line in allowed_signers; ignored")
            continue
        if not tokens or PRINCIPAL not in tokens[0].split(","):
            continue
        rest = tokens[1:]
        for index, token in enumerate(rest[:-1]):
            if _KEY_TYPE.match(token):
                blob = _decode(rest[index + 1])
                if blob is None:
                    problems.append("undecodable key in allowed_signers; ignored")
                elif (declared := _blob_type(blob)) != token:
                    problems.append(
                        f"{_sha256(blob)}: line says {token} but the key is "
                        f"{declared}; wrong key type, ignored"
                    )
                else:
                    keys.append((_sha256(blob), token, rest[index + 1]))
                break
    return keys


def _legacy_present(clone: Path) -> bool:
    """The legacy file exists, even as a broken symlink."""
    return os.path.lexists(clone / LEGACY_SIGNERS_FILE)


def _read_signers(clone: Path, problems: list[str]) -> str:
    """The file's text, or "" when missing or over the size limits (fail closed)."""
    try:
        with (clone / SIGNERS_FILE).open("rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        if _legacy_present(clone):
            problems.append(
                f"{LEGACY_SIGNERS_FILE} is no longer read; move it to "
                f"{SIGNERS_FILE} (ADR-0002 migration); no key used"
            )
        return ""
    if _legacy_present(clone):
        problems.append(
            f"{LEGACY_SIGNERS_FILE} is ignored; delete it (ADR-0002 migration)"
        )
    if len(data) > MAX_FILE_BYTES:
        problems.append(
            f"{SIGNERS_FILE} too large (over {MAX_FILE_BYTES} bytes); no key used"
        )
        return ""
    if any(len(line) > MAX_LINE_BYTES for line in data.split(b"\n")):
        problems.append(
            f"{SIGNERS_FILE} has a line too large (over {MAX_LINE_BYTES} bytes); "
            "no key used"
        )
        return ""
    return data.decode("utf-8", errors="replace")


def _signer_fingerprint(clone: Path, commit: str, signers: Path) -> str | None:
    """The key fingerprint of a good `PRINCIPAL` signature on `commit`, else None."""
    done: GitRun = run_git(
        clone,
        "verify-commit",
        "--raw",
        commit,
        # `-c` wins over the clone's .git/config and its includes: only SSH
        # signatures, checked by ssh-keygen with no revocation file, can count;
        # every PGP or x509 program is `false`, so a planted program never
        # decides a signature (#11, ADR-0002).
        config=(
            "gpg.format=ssh",
            f"gpg.ssh.allowedSignersFile={signers}",
            "gpg.ssh.program=ssh-keygen",
            "gpg.ssh.revocationFile=",
            "gpg.program=false",
            "gpg.openpgp.program=false",
            "gpg.x509.program=false",
        ),
    )
    if done.returncode != 0:
        return None
    for line in done.stderr.splitlines():
        found = _GOOD.match(line)
        if found:
            return found["fp"]
    return None


_CONTRACT: Final = TypeAdapter(ContractVersion)


def _contract_at(clone: Path, commit: str) -> int:
    """`contract` of `channel.yaml` at `commit`, judged like `Channel` does;
    3 when absent, invalid or unreadable."""
    try:
        text = git_output(clone, "show", f"{commit}:channel.yaml")
        value = parse_yaml(text).get("contract", 3)
        return int(_CONTRACT.validate_python(value))
    except (GitError, ValueError):
        return 3


def _bound_contract(clone: Path, repo: ChannelRepo) -> int:
    """4 when `channel.yaml` declares contract 4 at HEAD or at any earlier
    commit. `channel.yaml` is unsigned, so once a channel opted in to v4 an
    agent dropping `contract` must not shrink what an approval binds (ADR-0005)."""
    if channel_contract(repo.channel) >= 4:
        return 4
    history = git_output(
        clone, "log", "--full-history", "--format=%H", "HEAD", "--", "channel.yaml"
    )
    commits = history.split()
    return max((_contract_at(clone, c) for c in commits), default=3)


def tree_entries(clone: Path) -> list[str]:
    """Every file path of the Git tree at HEAD, relative to the repo root."""
    tree = git_output(
        clone, "ls-tree", "-r", "--name-only", "-z", "HEAD", errors="surrogateescape"
    )
    return [path for path in tree.split("\0") if path]


def deliverable_commits(
    clone: Path,
    repo: ChannelRepo,
    video: Video,
    approved: Iterable[Phase] = (),
) -> tuple[dict[Phase, str], list[str]]:
    """The last commit touching each phase's bound files, and the problems
    that left a phase without one; both empty without Git.

    This is the binding `verify_approvals` uses: a client signing an approval
    binds the same commit the agent holds in force (#44).

    Each phase listed in `video.yaml` or `approved` binds `checks.bound_files`:
    its listing and the fixed files its checks read, so an unsigned listing
    never unbinds what the checks read (ADR-0005); `video.yaml` is not bound,
    so advancing the phase expires nothing. A phase with no bound file gets no
    commit. On contract 4 (`_bound_contract`) the storyboard binds
    `storyboard.json` and `images/`; on every contract animation binds
    `renders/` and export binds `export/` (#48).

    The bound files follow the rule the checks read by (`files`): a symlink, a
    name variant or anything but regular files below a bound path leaves the
    phase without a commit, so no approval of it is in force. So does an entry
    of the Git tree at HEAD that folds onto a bound path or one of its folders
    (such as `videoſ/<id>/script.md`): a case-insensitive checkout would show
    its content under the bound name while the binding watches another path.
    """
    problems: list[str] = []
    if not (clone / ".git").exists():
        return {}, problems
    contract = _bound_contract(clone, repo)
    folder = clone / VIDEOS_DIR / video.id
    entries = tree_entries(clone)
    commits: dict[Phase, str] = {}
    phases = {*video.deliverables, *approved}
    for phase in [p for p in PHASES if p in phases]:
        bound = bound_files(folder, video, phase, contract)
        if not bound:
            # `git log --` with no path would name HEAD: nothing is approved.
            continue
        try:
            for name in bound:
                check_bound(folder, name)
        except FileRuleError as error:
            problems.append(f"{phase.value}: {error}")
            continue
        bound_paths = [f"{VIDEOS_DIR}/{video.id}/{name}" for name in bound]
        collisions = tree_collisions(entries, bound_paths)
        if collisions:
            problems.extend(f"{phase.value}: {found}" for found in collisions)
            continue
        # Literal pathspecs: a bound name is a path, never a pattern.
        paths = [f":(literal){path}" for path in bound_paths]
        commit = git_output(clone, "log", "-1", "--format=%H", "HEAD", "--", *paths)
        if commit.strip():
            commits[phase] = commit.strip()
    return commits, problems


def _signed_split(
    clone: Path, video: Video, pinned: set[str], verdict: AgentVerdict
) -> SignedApprovals | None:
    """Records introduced by commits signed with a pinned key; None when no
    pinned key is in the signers file (fail closed)."""
    text = _read_signers(clone, verdict.problems)
    trusted_lines: list[str] = []
    for key, key_type, blob in _approver_keys(text, verdict.problems):
        if key in pinned:
            if key not in verdict.trusted_keys:
                verdict.trusted_keys.append(key)
                trusted_lines.append(f'{PRINCIPAL} namespaces="git" {key_type} {blob}')
        elif key not in verdict.unpinned_keys:
            verdict.unpinned_keys.append(key)
    if not trusted_lines:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        signers = Path(scratch) / "allowed_signers"
        signers.write_text("\n".join(trusted_lines) + "\n", encoding="utf-8")
        trusted = set(verdict.trusted_keys)
        return split_by_history(
            clone,
            video.id,
            video.approvals,
            lambda commit: _signer_fingerprint(clone, commit, signers) in trusted,
        )


def verify_approvals(clone: Path, video_id: str, pins: Iterable[str]) -> AgentVerdict:
    """The approvals in force for one video.

    Without pins the signature check is off: every record a commit introduced
    counts (ADR-0006). With pins, only records signed by a pinned key count.

    Raises `FileNotFoundError` for a missing clone, `KeyError` for an unknown
    video and `GitError` when history cannot be read.
    """
    if not clone.is_dir():
        raise FileNotFoundError(clone)
    repo = load_channel_repo(clone)
    video = next((v for v in repo.videos if v.id == video_id), None)
    if video is None:
        raise KeyError(video_id)
    pinned = {pin.strip() for pin in pins if pin.strip()}
    verdict = AgentVerdict(signature_check=bool(pinned))
    if pinned:
        split = _signed_split(clone, video, pinned, verdict)
        if split is None:
            verdict.ignored = list(video.approvals)
            return verdict
    else:
        split = split_by_history(clone, video_id, video.approvals, lambda _: True)
    approved = {r.phase for r in split.records if r.decision is Decision.APPROVED}
    commits, problems = deliverable_commits(clone, repo, video, approved)
    verdict.problems.extend(problems)
    verdict.in_force = active_approvals(split.records, commits)
    verdict.ignored = split.unsigned
    verdict.removed = split.removed
    verdict.rejection = current_rejection(split.records)
    if verdict.rejection is not None and verdict.rejection.reason is None:
        verdict.problems.append(
            f"rejection of {verdict.rejection.phase.value} at "
            f"{format_utc(verdict.rejection.at)} has no reason"
        )
    return verdict


def current_rejection(records: Iterable[Approval]) -> Approval | None:
    """The latest trusted record when it is a rejection; any later decision ends it."""
    # Same replay order as `active_approvals`: on a tied `at`, the later wins.
    ordered = sorted(records, key=lambda r: r.at)
    latest = ordered[-1] if ordered else None
    if latest is None or latest.decision is not Decision.REJECTED:
        return None
    return latest


def rework_reason(verdict: AgentVerdict) -> str | None:
    """The `{{rework_reason}}` value: the signed reason of the current rejection.

    `None` without a current signed rejection or when it carries no reason;
    a reason is never guessed (#28).
    """
    return verdict.rejection.reason if verdict.rejection else None


def split_pins(values: Sequence[str]) -> list[str]:
    return [pin for value in values for pin in re.split(r"[\s,]+", value) if pin]


__all__ = [
    "ENV_PINS",
    "LEGACY_SIGNERS_FILE",
    "PRINCIPAL",
    "SIGNERS_FILE",
    "AgentVerdict",
    "GitError",
    "describe",
    "current_rejection",
    "deliverable_commits",
    "fingerprint",
    "rework_reason",
    "tree_entries",
    "verify_approvals",
]
