"""`channel-format` command line.

`verify` prints the approvals in force as JSON; `check` runs the phase checks;
`validate` checks a whole repo against spec v1.
"""

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from channel_format import formats
from channel_format.checks import read_paths, run_checks
from channel_format.contract import channel_contract, spec
from channel_format.files import FileRuleError, tree_collisions
from channel_format.gitcmd import run_git
from channel_format.repo import (
    APPROVALS_FILE,
    CHANNEL_FILE,
    PHASES,
    VIDEOS_DIR,
    Approval,
    ManualCheck,
    Phase,
    Video,
    load_channel_repo,
)
from channel_format.validate import validate_repo
from channel_format.verify import (
    ENV_PINS,
    SIGNERS_FILE,
    GitError,
    describe,
    format_utc,
    split_pins,
    tree_entries,
    verify_approvals,
)


def _pin_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--pin",
        action="append",
        default=[],
        help=(
            "trusted key fingerprint (SHA256:…); repeatable, each value split on "
            f"commas or whitespace; default ${ENV_PINS}"
        ),
    )


def _pins(args: argparse.Namespace, env: Mapping[str, str]) -> list[str]:
    pin_args: list[str] = args.pin
    return split_pins(pin_args or [env.get(ENV_PINS, "")])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="channel-format")
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser(
        "verify",
        description=(
            "Print, as JSON, the approvals in force for one video of a channel repo "
            "clone. Without pins the signature check is off: every record a commit "
            "introduced counts (ADR-0006). With pins, keys come from "
            f"{SIGNERS_FILE} but only pinned ones are used (ADR-0002); with none, "
            "no approval counts. Also prints the current rejection with its "
            "reason, or null."
        ),
    )
    verify.add_argument("repo", type=Path, help="channel repo clone")
    verify.add_argument("--video", required=True, help="video id")
    _pin_option(verify)
    check = commands.add_parser(
        "check",
        description=(
            "Run the phase checks of a channel repo clone and print the results as "
            "JSON; exit 1 when any check fails. Defaults: every video, each at its "
            "current phase. Media checks run in the channel's media_checks mode: "
            "manual takes the owner's verdicts only from in-force approvals (as "
            "in verify: signed by a pinned key when pins are given) and is "
            "pending without one; "
            "tool is disabled for now. Asset resolution needs an asset library, "
            "so it fails here. With .git, a video fails with a problem when a Git "
            "tree entry at HEAD folds (case, Unicode form) onto a file its checks "
            "read."
        ),
    )
    check.add_argument("repo", type=Path, help="channel repo clone")
    check.add_argument("--video", help="video id (default: every video)")
    check.add_argument(
        "--phase",
        choices=[phase.value for phase in PHASES],
        help="phase to check (default: the video's current phase)",
    )
    _pin_option(check)
    validate = commands.add_parser(
        "validate",
        description=(
            "Check a whole channel repo clone against spec v1 (files, schemas, "
            "format versions, a prompt for every phase, ids, prefix) and print "
            "every problem with its path as JSON; exit 1 when any. Deliverable "
            "contents are not checked. Channel repos run it in CI."
        ),
    )
    validate.add_argument("repo", type=Path, help="channel repo clone")
    script_md = commands.add_parser(
        "script-md",
        description=(
            "Generate script.md from script.json in a video folder (contract 5): "
            "a ## <block> heading each time the block changes, then each beat's "
            "text as a paragraph. script.md is never edited by hand; the "
            "script_md_matches check fails when it differs from this output. "
            "Exit 1, writing nothing, when script.json is malformed."
        ),
    )
    script_md.add_argument("folder", type=Path, help="video folder")
    return parser


def _script_md(folder: Path) -> int:
    try:
        text = formats.script_markdown(
            formats.beats(formats.read_text(folder, "script.json"))
        )
    except formats.FormatError as error:
        print(str(error), file=sys.stderr)
        return 1
    (folder / "script.md").write_text(text, encoding="utf-8")
    return 0


def _validate(clone: Path) -> int:
    problems = validate_repo(clone)
    output = {
        "valid": not problems,
        "problems": [{"where": p.where, "reason": p.reason} for p in problems],
    }
    print(json.dumps(output, indent=2))
    return 1 if problems else 0


def _verdicts(
    clone: Path, video: Video, phase: Phase, pins: list[str], mode: str | None
) -> Mapping[str, ManualCheck]:
    """Manual verdicts of the phase's in-force approval (`verify`); else none."""
    if mode != "manual" or not any(c.media for c in spec(phase).checks):
        return {}
    approval = verify_approvals(clone, video.id, pins).in_force.get(phase)
    return approval.checks if approval else {}


def _tree(clone: Path) -> list[str]:
    """The Git tree at HEAD; empty without `.git` (no Git command runs) or
    before the first commit. Raises `GitError`."""
    if not (clone / ".git").exists():
        return []
    if run_git(clone, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        return []
    return tree_entries(clone)


def _collisions(tree: list[str], paths: Sequence[str]) -> list[str]:
    """Tree entries folding onto one of `paths`; a path breaking the file rule
    is left to the check that reads it."""
    valid: list[str] = []
    for path in paths:
        try:
            tree_collisions((), [path])
        except FileRuleError:
            continue
        valid.append(path)
    return tree_collisions(tree, valid)


def _check(
    clone: Path, video_id: str | None, phase: str | None, pins: list[str]
) -> int:
    repo = load_channel_repo(clone)
    videos = [v for v in repo.videos if video_id in (None, v.id)]
    # A video whose approvals.yaml is unreadable is listed failing, never
    # dropped (ADR-0004). A video that loaded has only record problems (such
    # as a rejection without reason), reported in `issues`.
    loaded = {v.id for v in repo.videos}
    unreadable = {
        parts[1]: issue.reason
        for issue in repo.issues
        if len(parts := issue.where.split("/")) == 3
        and parts[0] == VIDEOS_DIR
        and parts[2] == APPROVALS_FILE
        and parts[1] not in loaded
        and video_id in (None, parts[1])
    }
    if video_id is not None and not videos and not unreadable:
        print(f"unknown video: {video_id}", file=sys.stderr)
        return 1
    results: list[dict[str, object]] = [
        {
            "video": vid,
            "phase": phase,
            "passed": False,
            "problem": f"{APPROVALS_FILE} unreadable: {reason}",
            "checks": [],
        }
        for vid, reason in sorted(unreadable.items())
    ]
    try:
        tree = _tree(clone) if videos else []
    except GitError as error:
        print(f"cannot read git history: {error}", file=sys.stderr)
        return 1
    version = channel_contract(repo.channel)
    for video in videos:
        target = Phase(phase) if phase else video.phase
        mode = repo.channel.media_checks if repo.channel else None
        try:
            verdicts = _verdicts(clone, video, target, pins, mode)
        except GitError as error:
            print(f"cannot read git history: {error}", file=sys.stderr)
            return 1
        reads = read_paths(clone, video, target, version, repo.videos)
        collisions = _collisions(tree, [CHANNEL_FILE, *reads])
        checks = run_checks(
            clone / VIDEOS_DIR / video.id,
            repo.channel,
            video,
            target,
            verdicts=verdicts,
            others=repo.videos,
        )
        result: dict[str, object] = {
            "video": video.id,
            "phase": target.value,
            "passed": not collisions and all(c.passed for c in checks),
        }
        if collisions:
            result["problem"] = "; ".join(collisions)
        results.append(
            {
                **result,
                "checks": [
                    {
                        "check": c.check,
                        "passed": c.passed,
                        "pending": c.pending,
                        "reason": c.reason,
                    }
                    for c in checks
                ],
            }
        )
    issues = [{"where": i.where, "reason": i.reason} for i in repo.issues]
    print(json.dumps({"results": results, "issues": issues}, indent=2))
    return 0 if all(r["passed"] for r in results) else 1


def _rejection(record: Approval | None) -> dict[str, str | None] | None:
    if record is None:
        return None
    return {
        "phase": record.phase.value,
        "return_to": record.return_to.value if record.return_to else None,
        "approver": record.approver,
        "at": format_utc(record.at),
        "reason": record.reason,
    }


def main(
    argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None
) -> int:
    args = _parser().parse_args(argv)
    env = os.environ if environ is None else environ
    if args.command == "script-md":
        return _script_md(args.folder)
    if args.command == "validate":
        return _validate(args.repo)
    if args.command == "check":
        return _check(args.repo, args.video, args.phase, _pins(args, env))
    pins = _pins(args, env)
    clone: Path = args.repo
    try:
        verdict = verify_approvals(clone, args.video, pins)
    except FileNotFoundError:
        print(f"unreadable clone: {clone}", file=sys.stderr)
        return 1
    except KeyError:
        print(f"unknown or unreadable video: {args.video}", file=sys.stderr)
        return 1
    except GitError as error:
        print(f"cannot read git history: {error}", file=sys.stderr)
        return 1
    output = {
        "signature_check": verdict.signature_check,
        "approvals": [
            {
                "phase": phase.value,
                "approver": record.approver,
                "commit": record.commit,
                "at": format_utc(record.at),
            }
            for phase, record in sorted(
                verdict.in_force.items(), key=lambda i: PHASES.index(i[0])
            )
        ],
        "rejection": _rejection(verdict.rejection),
        "ignored": [describe(record) for record in verdict.ignored],
        "removed": [describe(record) for record in verdict.removed],
        "trusted_keys": verdict.trusted_keys,
        "unpinned_keys": verdict.unpinned_keys,
        "problems": verdict.problems,
    }
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
