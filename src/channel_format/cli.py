"""`channel-format` command line. `verify` prints the approvals in force as JSON."""

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from channel_format.repo import PHASES
from channel_format.verify import (
    ENV_PINS,
    SIGNERS_FILE,
    GitError,
    describe,
    format_utc,
    split_pins,
    verify_approvals,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="channel-format")
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser(
        "verify",
        description=(
            "Print, as JSON, the approvals in force for one video of a channel repo "
            f"clone. Keys come from {SIGNERS_FILE} but only pinned ones are used "
            "(ADR-0002); with none, no approval counts."
        ),
    )
    verify.add_argument("repo", type=Path, help="channel repo clone")
    verify.add_argument("--video", required=True, help="video id")
    verify.add_argument(
        "--pin",
        action="append",
        default=[],
        help=(
            "trusted key fingerprint (SHA256:…); repeatable, each value split on "
            f"commas or whitespace; default ${ENV_PINS}"
        ),
    )
    return parser


def main(
    argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None
) -> int:
    args = _parser().parse_args(argv)
    env = os.environ if environ is None else environ
    pin_args: list[str] = args.pin
    pins = split_pins(pin_args or [env.get(ENV_PINS, "")])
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
