"""`split_by_history`: records count only if a trusted commit introduced them."""

import shutil
from pathlib import Path

from tests.gitkeys import git, make_key, signed_commit

from channel_format.repo import Approval, ApprovalsFile
from channel_format.signing import split_by_history
from channel_format.yaml_subset import parse_yaml

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = "why-primes-matter"
APPROVALS = f"videos/{VIDEO}/approvals.yaml"
APPROVED = (
    "  - phase: topic_selection\n    decision: approved\n    approver: o\n"
    '    commit: {c}\n    at: "2026-12-02T10:00:00Z"\n'
)
REJECTED = (
    "  - phase: research\n    decision: rejected\n    approver: o\n"
    '    commit: {c}\n    at: "2026-12-03T10:00:00Z"\n    return_to: research\n'
)


def _repo(tmp_path: Path) -> tuple[Path, Path, str]:
    clone = tmp_path / "repo"
    shutil.copytree(FIXTURES / "channel-repo", clone)
    (clone / APPROVALS).unlink()
    git(clone, "init", "-q", "-b", "main")
    git(clone, "add", ".")
    git(clone, "commit", "-qm", "init")
    return clone, make_key(tmp_path / "keys", "k"), git(clone, "rev-parse", "HEAD")


def _write(clone: Path, *records: str) -> None:
    (clone / APPROVALS).write_text("format: 1\nrecords:\n" + "".join(records))
    git(clone, "add", "-A")


def _current(clone: Path) -> list[Approval]:
    data = parse_yaml((clone / APPROVALS).read_text())
    return list(ApprovalsFile.model_validate(data).records)


def test_record_edited_after_signing_is_ignored(tmp_path: Path) -> None:
    clone, key, head = _repo(tmp_path)
    c = head.strip()
    _write(clone, APPROVED.format(c=c))
    signed = signed_commit(clone, key, "approve", when="2026-12-02T10:00:00+00:00")
    _write(clone, APPROVED.format(c=c).replace("approver: o", "approver: x"))
    git(clone, "commit", "-qm", "edit")
    split = split_by_history(clone, VIDEO, _current(clone), lambda k: k == signed)
    assert len(split.unsigned) == 1
    assert len(split.removed) == 1
    assert [r.approver for r in split.records] == ["o"]


def test_merge_cannot_hide_a_signed_rejection(tmp_path: Path) -> None:
    clone, key, head = _repo(tmp_path)
    c = head.strip()
    git(clone, "checkout", "-qb", "side")
    _write(clone, REJECTED.format(c=c))
    signed = signed_commit(clone, key, "reject", when="2026-12-03T10:00:00+00:00")
    git(clone, "checkout", "-q", "main")
    git(clone, "merge", "-q", "-s", "ours", "--no-edit", "side")
    split = split_by_history(clone, VIDEO, [], lambda k: k == signed)
    assert [r.decision.value for r in split.removed] == ["rejected"]


def test_without_git_nothing_counts(tmp_path: Path) -> None:
    clone = tmp_path / "plain"
    shutil.copytree(FIXTURES / "channel-repo", clone)
    current = _current(clone)
    split = split_by_history(clone, VIDEO, current, lambda _: True)
    assert split.records == []
    assert split.unsigned == current


def test_unsigned_approval_laundered_through_a_broken_file_never_counts(
    tmp_path: Path,
) -> None:
    clone, key, head = _repo(tmp_path)
    c = head.strip()
    _write(clone, APPROVED.format(c=c), "  - [broken\n")
    git(clone, "commit", "-qm", "agent adds an approval and breaks the file")
    _write(clone, APPROVED.format(c=c))
    signed = signed_commit(clone, key, "repair", when="2026-12-02T10:00:00+00:00")
    split = split_by_history(clone, VIDEO, _current(clone), lambda k: k == signed)
    assert split.records == []
    assert [r.approver for r in split.unsigned] == ["o"]
    assert split.removed == []
