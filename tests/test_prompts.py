"""Prompt templates, rendering and the channel template (`docs/spec-v1.md`)."""

import re
from pathlib import Path

import pytest

from channel_format import PHASES, Phase, load_channel_repo
from channel_format.contract import CONTRACT
from channel_format.prompts import (
    AGENT_RULES,
    PLACEHOLDERS,
    REWORK_PROMPT,
    prompt_path,
    render,
)

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template"
SPEC = ROOT / "docs" / "spec-v1.md"


def _values() -> dict[str, str]:
    return {name: f"<{name}>" for name in PLACEHOLDERS}


# --- render ----------------------------------------------------------------


def test_render_replaces_every_known_placeholder() -> None:
    result = render("Video {{video}} of {{channel}} at {{ phase }}.", _values())
    assert result.text == "Video <video> of <channel> at <phase>."
    assert result.unknown == ()
    assert result.missing == ()


def test_render_reports_unknown_placeholders_and_leaves_them() -> None:
    result = render("{{video}} {{colour}} {{colour}} {{mood}}", _values())
    assert result.text == "<video> {{colour}} {{colour}} {{mood}}"
    assert result.unknown == ("colour", "mood")


def test_render_reports_known_placeholders_without_a_value() -> None:
    result = render("{{video}} {{rework_reason}}", {"video": "v"})
    assert result.text == "v {{rework_reason}}"
    assert result.missing == ("rework_reason",)
    assert result.unknown == ()


def test_render_ignores_values_the_template_does_not_use() -> None:
    assert render("plain text", _values()).text == "plain text"


def test_render_rejects_values_for_unknown_placeholders() -> None:
    with pytest.raises(ValueError, match="colour"):
        render("{{video}}", {"video": "v", "colour": "red"})


# --- paths -----------------------------------------------------------------


def test_prompt_paths_are_fixed_and_app_neutral() -> None:
    assert prompt_path(Phase.RESEARCH) == "prompts/research.md"
    assert REWORK_PROMPT == "prompts/rework.md"


def test_every_phase_has_a_prompt_path() -> None:
    paths = {prompt_path(phase) for phase in PHASES}
    assert paths == {f"prompts/{phase.value}.md" for phase in PHASES}


# --- spec ------------------------------------------------------------------


def test_spec_documents_every_placeholder() -> None:
    text = SPEC.read_text(encoding="utf-8")
    for name in PLACEHOLDERS:
        assert f"`{{{{{name}}}}}`" in text, name


def test_spec_carries_the_agent_rules_verbatim() -> None:
    assert AGENT_RULES in SPEC.read_text(encoding="utf-8")
    assert "never write `approvals.yaml`" in AGENT_RULES
    assert "valid, non-expired approval" in AGENT_RULES
    # Agents accept unsigned approvals by default (ADR-0006).
    assert "signed" not in AGENT_RULES


# --- channel template ------------------------------------------------------


def test_template_is_a_valid_empty_channel_repo() -> None:
    repo = load_channel_repo(TEMPLATE)
    assert repo.issues == []
    assert repo.channel is not None
    assert repo.videos == []
    assert (TEMPLATE / "videos").is_dir()
    assert (TEMPLATE / "README.md").is_file()


def test_template_needs_no_allowed_signers() -> None:
    # The signature check is off by default (ADR-0006): no key file to add.
    assert not (TEMPLATE / ".channel-format").exists()
    assert "allowed_signers" not in (TEMPLATE / "README.md").read_text("utf-8")


def test_template_defines_every_threshold_the_contract_reads() -> None:
    channel = load_channel_repo(TEMPLATE).channel
    assert channel is not None
    for item in CONTRACT:
        for check in item.checks:
            for name in check.thresholds:
                assert name in channel.thresholds.get(item.phase, {}), name


@pytest.mark.parametrize("phase", PHASES, ids=str)
def test_template_prompt_renders_without_unknown_placeholders(phase: Phase) -> None:
    text = (TEMPLATE / prompt_path(phase)).read_text(encoding="utf-8")
    result = render(text, _values())
    assert result.unknown == ()
    assert result.missing == ()
    assert "<agent_rules>" in result.text
    assert "<deliverables>" in result.text


def test_template_rework_prompt_uses_the_rework_reason() -> None:
    text = (TEMPLATE / REWORK_PROMPT).read_text(encoding="utf-8")
    result = render(text, _values())
    assert result.unknown == ()
    assert "<rework_reason>" in result.text


def test_template_has_one_prompt_per_phase_plus_rework() -> None:
    names = {path.name for path in (TEMPLATE / "prompts").iterdir()}
    expected = {f"{phase.value}.md" for phase in PHASES}
    assert names == expected | {"rework.md"}


def test_placeholder_syntax_in_templates_is_always_double_braced() -> None:
    for path in (TEMPLATE / "prompts").iterdir():
        text = path.read_text(encoding="utf-8")
        stripped = re.sub(r"\{\{[^{}]*\}\}", "", text)
        assert "{{" not in stripped and "}}" not in stripped, path.name


def test_prompts_are_agent_agnostic() -> None:
    for path in (TEMPLATE / "prompts").iterdir():
        text = path.read_text(encoding="utf-8").lower()
        for name in ("contentfactory", "content factory", "life-os", "claude", "codex"):
            assert name not in text, (path.name, name)
