"""Agent-agnostic prompt templates, one per phase (`docs/spec-v1.md`).

A channel repo keeps one prompt per phase at `prompts/<phase>.md`
and a rework prompt at `prompts/rework.md`. Clients fill the `{{name}}`
placeholders with `render`; a placeholder the format does not define is
reported, never silently dropped.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from channel_format.repo import Phase

PROMPTS_DIR: Final = "prompts"
REWORK_PROMPT: Final = f"{PROMPTS_DIR}/rework.md"

PLACEHOLDERS: Final = frozenset(
    {
        "channel",
        "video",
        "phase",
        "deliverables",
        "thresholds",
        "failing_checks",
        "rework_reason",
        "agent_rules",
        "owner_drafts",
        "open_comments",
    }
)

AGENT_RULES: Final = (
    "- The channel repo is the only interface: read and push Git, nothing else.\n"
    "- Write only `video.yaml` (`phase`, `state`, `deliverables`, `assets`) and the\n"
    "  deliverable files of the phase you work on.\n"
    "- Agents never write `approvals.yaml` or anything under `.channel-format/`.\n"
    "- Advance a gated phase only on a valid, non-expired approval, as\n"
    "  reported by `channel-format verify`; a phase without a gate is approved when\n"
    "  all its checks pass.\n"
    "- A missing threshold is a failing check, never a default.\n"
    "- When you apply the owner's drafts, declare each applied draft ID in the\n"
    "  commit message with one `Applied-Draft: <draft-id>` trailer per draft;\n"
    "  a draft you do not declare stays pending."
)

_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


@dataclass(frozen=True, slots=True)
class Rendered:
    """Rendered text; `unknown` and `missing` placeholders stay literal in it."""

    text: str
    unknown: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


def prompt_path(phase: Phase) -> str:
    """The repo-relative prompt path of a phase."""
    return f"{PROMPTS_DIR}/{phase.value}.md"


def render(template: str, values: Mapping[str, str]) -> Rendered:
    """Fill known placeholders; report unknown ones and known ones without value."""
    extra = sorted(set(values) - PLACEHOLDERS)
    if extra:
        raise ValueError(f"not format placeholders: {', '.join(extra)}")
    unknown: list[str] = []
    missing: list[str] = []

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in PLACEHOLDERS:
            target = unknown
        elif name in values:
            return values[name]
        else:
            target = missing
        if name not in target:
            target.append(name)
        return match.group(0)

    text = _PLACEHOLDER.sub(fill, template)
    return Rendered(text, tuple(sorted(unknown)), tuple(sorted(missing)))
