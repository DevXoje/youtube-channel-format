"""Records count only if a trusted commit introduced them (life-os ADR-0005 §4.3).

A record counts when a commit reachable from `HEAD` (full history, so a merge
cannot hide a signed commit) for which the trust test holds has it in its
`approvals.yaml` and its first parent does not. Records in the current file
that no such commit introduced are `unsigned`; trusted records later removed
from the file still count and are `removed`. A trusted commit whose parent's
file is unreadable, or missing after signed records, introduces nothing, and a
merge commit never introduces records (ADR-0004).
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from channel_format.gitcmd import git_output, run_git
from channel_format.repo import (
    APPROVALS_FILE,
    PHASES,
    READ_ERRORS,
    VIDEOS_DIR,
    Approval,
    ApprovalsFile,
    Decision,
    Phase,
)
from channel_format.yaml_subset import parse_yaml


@dataclass(slots=True)
class SignedApprovals:
    """The records that count, and what was ignored or removed."""

    records: list[Approval] = field(default_factory=lambda: [])
    unsigned: list[Approval] = field(default_factory=lambda: [])
    removed: list[Approval] = field(default_factory=lambda: [])


_ABSENT: Final = "absent"


def _records_at(clone: Path, revision: str, path: str) -> list[Approval] | None | str:
    """Records of `path` at `revision`; `_ABSENT` if missing, `None` if unreadable."""
    done = run_git(clone, "show", f"{revision}:{path}")
    if done.returncode != 0:
        return _ABSENT
    try:
        return list(ApprovalsFile.model_validate(parse_yaml(done.stdout)).records)
    except READ_ERRORS:
        return None


def _subtract(items: Iterable[Approval], minus: Iterable[Approval]) -> list[Approval]:
    left = Counter(minus)
    out: list[Approval] = []
    for item in items:
        if left[item]:
            left[item] -= 1
        else:
            out.append(item)
    return out


def split_by_history(
    clone: Path,
    video_id: str,
    current: Iterable[Approval],
    trusted_commit: Callable[[str], bool],
) -> SignedApprovals:
    """Split one video's records into counted, unsigned and removed ones.

    Raises `GitError` when the history cannot be read.
    """
    current = list(current)
    path = f"{VIDEOS_DIR}/{video_id}/{APPROVALS_FILE}"
    trusted: list[Approval] = []
    signed_before = False
    if (clone / ".git").exists():
        commits = git_output(
            clone, "rev-list", "--full-history", "--topo-order", "HEAD", "--", path
        ).split()
        for commit in reversed(commits):
            if not trusted_commit(commit):
                continue
            parents = git_output(clone, "rev-list", "--parents", "-n", "1", commit)
            parent = parents.split()[1:]
            after = _records_at(clone, commit, path)
            if len(parent) > 1:
                # A merge never introduces records, but signed records in its
                # tree still arm the deletion break (ADR-0004).
                signed_before = signed_before or (
                    isinstance(after, list) and bool(after)
                )
                continue
            before = _records_at(clone, parent[0], path) if parent else _ABSENT
            if before == _ABSENT and not signed_before:
                before = []  # First creation compares against nothing.
            if isinstance(after, list) and after:
                # Signed records existed, counted or not: a later deletion
                # breaks the chain (ADR-0004).
                signed_before = True
            if not isinstance(before, list) or not isinstance(after, list):
                # An unreadable or deleted parent after signed records is a
                # break: the repairing commit inherits nothing (ADR-0004).
                continue
            trusted.extend(_subtract(after, before))
    return SignedApprovals(
        records=trusted,
        unsigned=_subtract(current, trusted),
        removed=_subtract(trusted, current),
    )


def active_approvals(
    records: Iterable[Approval], deliverable_commits: Mapping[Phase, str]
) -> dict[Phase, Approval]:
    """Approvals still in force, keyed by phase (life-os phase contract).

    Records replay in time order: a rejection expires the approvals of its
    `return_to` phase and every later one. An approval also expires when the
    deliverable's current commit differs from the commit it approved.
    """
    active: dict[Phase, Approval] = {}
    for record in sorted(records, key=lambda r: r.at):
        if record.decision is Decision.APPROVED:
            active[record.phase] = record
        elif record.return_to is not None:
            for phase in PHASES[PHASES.index(record.return_to) :]:
                active.pop(phase, None)
    return {
        phase: record
        for phase, record in active.items()
        if deliverable_commits.get(phase) == record.commit
    }


__all__ = ["SignedApprovals", "active_approvals", "split_by_history"]
