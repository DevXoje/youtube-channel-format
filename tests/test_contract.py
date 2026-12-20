"""Phase contract: schema, per-channel thresholds and transitions."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from channel_format import PHASES, Approval, Channel, Decision, Phase, VideoState
from channel_format.contract import (
    CONTRACT,
    CONTRACT_VERSION,
    CheckResult,
    Status,
    TransitionError,
    active_approvals,
    advance,
    approve,
    checks_for,
    contract_document,
    evaluate,
    reject,
    spec,
    start,
    submit,
)

DOCUMENT = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "contracts"
    / f"phase-contract.v{CONTRACT_VERSION}.json"
)
GATED = {
    Phase.TOPIC_SELECTION,
    Phase.SCRIPT_REVIEW,
    Phase.STORYBOARD,
    Phase.POST_PRODUCTION,
    Phase.MARKETING,
}
S = VideoState
SHA_A = "a" * 40
SHA_B = "b" * 40


def full_channel() -> Channel:
    """A channel defining every threshold the contract reads."""
    thresholds: dict[Phase, dict[str, object]] = {}
    for item in CONTRACT:
        for check in item.checks:
            for name in check.thresholds:
                thresholds.setdefault(item.phase, {})[name] = 1
    return Channel.model_validate(
        {
            "format": 1,
            "prefix": "c",
            "id": "c",
            "name": "C",
            "contract": 5,
            "thresholds": thresholds,
        }
    )


def passing(phase: Phase, channel: Channel | None = None) -> list[CheckResult]:
    """Passing results for every check `phase` runs on `channel` (default: the
    latest contract)."""
    checks = checks_for(phase, channel or full_channel())
    return [CheckResult(check.id, True) for check in checks]


# --- schema ---------------------------------------------------------------


def test_contract_covers_the_13_phases_in_order() -> None:
    assert [item.phase for item in CONTRACT] == list(PHASES)
    assert {item.phase for item in CONTRACT if item.gated} == GATED
    assert spec(Phase.POST_PUBLICATION).coming_soon
    assert spec(Phase.POST_PUBLICATION).checks == ()
    for item in CONTRACT[:-1]:
        assert item.checks and item.deliverables
        ids = [check.id for check in item.checks]
        assert len(ids) == len(set(ids))


def test_versioned_document_matches_the_contract() -> None:
    assert json.loads(DOCUMENT.read_text(encoding="utf-8")) == contract_document()
    document = contract_document()
    assert document["version"] == CONTRACT_VERSION
    phases = document["phases"]
    assert isinstance(phases, list)
    assert phases[1] == {
        "order": 2,
        "id": "research",
        "deliverables": "research.md: ## Sources [S<n>] and ## Claims citing them",
        "gated": False,
        "gated_when_manual": False,
        "coming_soon": False,
        "checks": [
            {
                "id": "min_sources",
                "description": "at least N sources",
                "thresholds": ["min_sources"],
                "media": False,
                "since": 1,
            },
            {
                "id": "claims_cited",
                "description": "each claim cites a source",
                "thresholds": [],
                "media": False,
                "since": 1,
            },
        ],
    }


# --- thresholds -----------------------------------------------------------


def test_missing_threshold_is_a_failing_check_not_a_default() -> None:
    channel = Channel.model_validate(
        {
            "format": 1,
            "prefix": "c",
            "id": "c",
            "name": "C",
            "thresholds": {"script": {"min_duration_s": 240}},
        }
    )
    results = evaluate(channel, Phase.SCRIPT, passing(Phase.SCRIPT, channel))
    assert results == (
        CheckResult(
            "duration_in_range",
            False,
            "missing threshold in channel.yaml: script.max_duration_s, "
            "script.words_per_minute",
        ),
        CheckResult(
            "follows_structure",
            False,
            "missing threshold in channel.yaml: script.structure",
        ),
    )


def test_no_channel_fails_every_threshold_check() -> None:
    results = evaluate(None, Phase.RESEARCH, passing(Phase.RESEARCH))
    assert [r.passed for r in results] == [False, True]


def test_unrun_check_fails_and_unknown_check_is_rejected() -> None:
    assert evaluate(full_channel(), Phase.RESEARCH, []) == (
        CheckResult("min_sources", False, "not run"),
        CheckResult("claims_cited", False, "not run"),
    )
    with pytest.raises(TransitionError, match="unknown checks"):
        evaluate(full_channel(), Phase.RESEARCH, [CheckResult("nope", True)])


# --- transitions ----------------------------------------------------------


def test_start_from_pending_rejected_or_failing() -> None:
    for state in (S.PENDING, S.REJECTED, S.CHECKS_FAILING):
        assert start(Status(Phase.SCRIPT, state)) == Status(Phase.SCRIPT, S.IN_PROGRESS)
    for state in (S.IN_PROGRESS, S.AWAITING_APPROVAL, S.APPROVED):
        with pytest.raises(TransitionError):
            start(Status(Phase.SCRIPT, state))


def test_submit_failing_checks() -> None:
    status = Status(Phase.RESEARCH, S.IN_PROGRESS)
    results = [
        CheckResult("min_sources", False, "2 < 3"),
        CheckResult("claims_cited", True),
    ]
    assert submit(status, full_channel(), results) == Status(
        Phase.RESEARCH, S.CHECKS_FAILING
    )


def test_submit_passing_ungated_phase_is_done() -> None:
    status = Status(Phase.RESEARCH, S.IN_PROGRESS)
    assert submit(status, full_channel(), passing(Phase.RESEARCH)) == Status(
        Phase.RESEARCH, S.APPROVED
    )


@pytest.mark.parametrize("phase", sorted(GATED, key=PHASES.index))
def test_submit_passing_gated_phase_awaits_approval(phase: Phase) -> None:
    assert submit(Status(phase, S.IN_PROGRESS), full_channel(), passing(phase)) == (
        Status(phase, S.AWAITING_APPROVAL)
    )


def test_submit_only_in_progress() -> None:
    with pytest.raises(TransitionError):
        submit(
            Status(Phase.RESEARCH, S.PENDING), full_channel(), passing(Phase.RESEARCH)
        )


def test_approve_gated_phase() -> None:
    status = Status(Phase.SCRIPT_REVIEW, S.AWAITING_APPROVAL)
    assert approve(status, full_channel(), passing(Phase.SCRIPT_REVIEW)) == Status(
        Phase.SCRIPT_REVIEW, S.APPROVED
    )


def test_approve_refused_while_a_check_fails() -> None:
    status = Status(Phase.MARKETING, S.AWAITING_APPROVAL)
    channel = Channel.model_validate(
        {"format": 1, "prefix": "c", "id": "c", "name": "C"}
    )
    with pytest.raises(TransitionError, match="length_limits, valid_thumbnail"):
        approve(status, channel, passing(Phase.MARKETING))


def test_approve_refused_on_ungated_or_wrong_state() -> None:
    with pytest.raises(TransitionError, match="no human gate"):
        approve(Status(Phase.SCRIPT, S.AWAITING_APPROVAL), full_channel(), [])
    with pytest.raises(TransitionError):
        approve(
            Status(Phase.STORYBOARD, S.IN_PROGRESS),
            full_channel(),
            passing(Phase.STORYBOARD),
        )


@pytest.mark.parametrize("target", PHASES[: PHASES.index(Phase.MARKETING) + 1])
def test_reject_to_any_earlier_phase(target: Phase) -> None:
    status = Status(Phase.MARKETING, S.AWAITING_APPROVAL)
    assert reject(status, target) == Status(target, S.REJECTED)
    assert start(reject(status, target)) == Status(target, S.IN_PROGRESS)


def test_reject_refused_to_later_phase_ungated_or_wrong_state() -> None:
    with pytest.raises(TransitionError, match="later phase"):
        reject(Status(Phase.STORYBOARD, S.AWAITING_APPROVAL), Phase.MEDIA)
    with pytest.raises(TransitionError, match="no human gate"):
        reject(Status(Phase.EXPORT, S.AWAITING_APPROVAL), Phase.SCRIPT)
    with pytest.raises(TransitionError):
        reject(Status(Phase.STORYBOARD, S.APPROVED), Phase.SCRIPT)


def test_next_phase_cannot_start_until_current_is_approved() -> None:
    for state in (S.PENDING, S.IN_PROGRESS, S.CHECKS_FAILING, S.AWAITING_APPROVAL):
        with pytest.raises(TransitionError):
            advance(Status(Phase.STORYBOARD, state))
    assert advance(Status(Phase.STORYBOARD, S.APPROVED)) == Status(
        Phase.MEDIA, S.PENDING
    )
    with pytest.raises(TransitionError, match="last phase"):
        advance(Status(Phase.POST_PUBLICATION, S.APPROVED))


def test_full_walk_through_every_phase() -> None:
    channel = full_channel()
    status = Status(Phase.TOPIC_SELECTION, S.PENDING)
    for phase in PHASES[:-1]:
        status = submit(start(status), channel, passing(phase))
        if phase in GATED:
            status = approve(status, channel, passing(phase))
        assert status == Status(phase, S.APPROVED)
        status = advance(status)
    assert status == Status(Phase.POST_PUBLICATION, S.PENDING)


# --- approval expiry ------------------------------------------------------


def record(
    phase: Phase,
    day: int,
    commit: str = SHA_A,
    return_to: Phase | None = None,
) -> Approval:
    return Approval(
        phase=phase,
        decision=Decision.REJECTED if return_to else Decision.APPROVED,
        approver="owner@example.test",
        commit=commit,
        at=datetime(2026, 12, day, tzinfo=UTC),
        return_to=return_to,
    )


def test_approval_holds_while_the_deliverable_is_unchanged() -> None:
    topic = record(Phase.TOPIC_SELECTION, 1)
    assert active_approvals([topic], {Phase.TOPIC_SELECTION: SHA_A}) == {
        Phase.TOPIC_SELECTION: topic
    }


def test_approval_expires_when_the_deliverable_hash_changes() -> None:
    topic = record(Phase.TOPIC_SELECTION, 1)
    assert active_approvals([topic], {Phase.TOPIC_SELECTION: SHA_B}) == {}
    assert active_approvals([topic], {}) == {}


def test_rejection_expires_target_phase_and_every_later_one() -> None:
    topic = record(Phase.TOPIC_SELECTION, 1)
    review = record(Phase.SCRIPT_REVIEW, 2)
    storyboard = record(Phase.STORYBOARD, 3)
    rejection = record(Phase.MARKETING, 4, return_to=Phase.SCRIPT_REVIEW)
    commits = {phase: SHA_A for phase in PHASES}
    # Out of order on purpose: records are replayed by time.
    assert active_approvals([rejection, storyboard, review, topic], commits) == {
        Phase.TOPIC_SELECTION: topic
    }
    again = record(Phase.SCRIPT_REVIEW, 5)
    assert active_approvals([topic, review, storyboard, rejection, again], commits) == {
        Phase.TOPIC_SELECTION: topic,
        Phase.SCRIPT_REVIEW: again,
    }


def test_post_publication_metrics_are_defined() -> None:
    from channel_format.contract import POST_PUBLICATION_METRICS

    ids = [m.id for m in POST_PUBLICATION_METRICS]
    assert ids == [
        "views",
        "impressions",
        "ctr",
        "avg_view_duration",
        "avg_percentage_viewed",
        "watch_time",
        "subscribers_gained",
    ]
    assert all(m.label and m.description for m in POST_PUBLICATION_METRICS)
