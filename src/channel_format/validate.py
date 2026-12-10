"""Conformance validator: a whole channel repo against spec v1.

Reuses the reader (`load_channel_repo`) for files, schemas, format versions,
ids and prefix, and adds what the reader does not require: a prompt for every
phase plus the rework prompt. Deliverable contents are not validated.
"""

from pathlib import Path

from channel_format.prompts import REWORK_PROMPT, prompt_path
from channel_format.repo import PHASES, ReadIssue, load_channel_repo


def validate_repo(root: Path) -> list[ReadIssue]:
    """Every conformance problem of a channel repo; empty means it conforms."""
    if not root.is_dir():
        return [ReadIssue(".", "not a directory")]
    problems = list(load_channel_repo(root).issues)
    for path in [prompt_path(phase) for phase in PHASES] + [REWORK_PROMPT]:
        if not (root / path).is_file():
            problems.append(ReadIssue(path, "missing prompt"))
    return problems
