"""Exact, regular files: the one path rule of the reader, the checks and verify.

Approvals bind Git paths, compared byte for byte. A case-insensitive file
system (macOS APFS) would open `Storyboard.md` for `storyboard.md`, and a
symlink would let content change without touching the bound path, so what the
checks read and what an approval binds could differ. Every phase deliverable
and `channel.yaml` is therefore opened only through `find_exact`: each part of
the relative path must be a directory entry with exactly that name (the name
the file system stores, which is the name Git records), no part may be a
symlink and the file must be a regular file (ADR-0005).

The disk only shows what the checkout left: on a case-insensitive file system
two Git tree entries that fold to one name (`images/` and `imageſ/`) share one
directory entry. `tree_collisions` therefore compares the Git tree itself: no
entry other than a bound path or one of its folders may fold onto it.
"""

import os
import stat
import unicodedata
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

__all__ = ["FileRuleError", "check_bound", "find_exact", "tree_collisions"]


class FileRuleError(ValueError):
    """A path breaks the exact, regular file rule; the message says how."""


def _key(name: str) -> str:
    """Caseless, normalization-free comparison key that finds variants."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", name).casefold())


def _parts(rel: str) -> list[str]:
    parts = rel.split("/")
    if (
        not rel
        or "\\" in rel
        or PurePosixPath(rel).is_absolute()
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise FileRuleError(f"{rel} is not a relative path inside the folder")
    return parts


def _entry(root: Path, rel: str) -> tuple[Path, os.stat_result] | None:
    """Path and `lstat` of `rel`, reached through exactly named entries with no
    symlink; None when absent. Raises `FileRuleError` for a name variant, a
    symlink or an unreadable folder."""
    parts = _parts(rel)
    current = root
    for index, part in enumerate(parts):
        try:
            names = os.listdir(current)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as error:
            raise FileRuleError(f"unreadable {rel}") from error
        if part not in names:
            variants = sorted(n for n in names if _key(n) == _key(part))
            if variants:
                actual = "/".join([*parts[:index], variants[0], *parts[index + 1 :]])
                raise FileRuleError(f"{rel} does not match the file name {actual}")
            return None
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise FileRuleError(f"unreadable {rel}") from error
        if stat.S_ISLNK(info.st_mode):
            raise FileRuleError(f"{rel} is a symlink")
        if index == len(parts) - 1:
            return current, info
        if not stat.S_ISDIR(info.st_mode):
            return None
    return None


def find_exact(root: Path, rel: str) -> Path | None:
    """`root/rel` when it is a regular file named exactly `rel`, with no symlink
    on the way; None when absent. Raises `FileRuleError` otherwise."""
    entry = _entry(root, rel)
    if entry is None:
        return None
    path, info = entry
    if not stat.S_ISREG(info.st_mode):
        raise FileRuleError(f"{rel} is not a regular file")
    return path


def check_bound(root: Path, rel: str) -> None:
    """`rel` (a file or a folder such as `images`) follows the rule when
    present: exactly named, no symlink, and only regular files and folders
    below it. Absent is fine; raises `FileRuleError` otherwise."""
    entry = _entry(root, rel)
    if entry is None:
        return
    path, info = entry
    if stat.S_ISREG(info.st_mode):
        return
    if not stat.S_ISDIR(info.st_mode):
        raise FileRuleError(f"{rel} is not a regular file")
    try:
        children = sorted(os.listdir(path))
    except OSError as error:
        raise FileRuleError(f"unreadable {rel}") from error
    for child in children:
        check_bound(root, f"{rel}/{child}")


def tree_collisions(tree: Iterable[str], bound: Iterable[str]) -> list[str]:
    """Problems for each Git tree file path (relative to the repo root) that,
    part by part from the root, folds (case and Unicode form) onto a bound path
    or one of its folders without being exactly it. Paths below a bound folder
    are bound too, so only the parts down to the bound path are compared."""
    exact: dict[str, set[str]] = {}
    for rel in bound:
        parts = _parts(rel)
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            exact.setdefault(_key(prefix), set()).add(prefix)
    problems: list[str] = []
    for path in sorted(set(tree)):
        parts = path.split("/")
        folded: list[tuple[str, set[str]]] = []
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            names = exact.get(_key(prefix))
            if names is None:
                break
            folded.append((prefix, names))
        if any(prefix not in names for prefix, names in folded):
            landing = min(folded[-1][1])
            target = "/".join([landing, *parts[len(folded) :]])
            problems.append(f"tree entry {path} collides with {target}")
    return problems
