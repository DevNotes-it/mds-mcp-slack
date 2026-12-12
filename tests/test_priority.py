"""Priority scoring heuristics."""

from __future__ import annotations

from mds_mcp_slack.triage.priority import PriorityInput, detect_signals, score_message


def base_input(**overrides: object) -> PriorityInput:
    defaults: dict = {
        "channel_kind": "channel",
        "mentions_user": False,
        "mentions_broadcast": False,
        "user_is_thread_parent": False,
        "user_replied_in_thread": False,
        "last_message_from_other": False,
        "text": "FYI: deploy finished",
        "age_hours": 100.0,
    }
    defaults.update(overrides)
    return PriorityInput(**defaults)  # type: ignore[arg-type]


def test_quiet_old_channel_message_is_low_priority():
    result = score_message(base_input())
    assert result.score < 40
    assert result.needs_reply is False


def test_direct_mention_needs_reply():
    result = score_message(base_input(mentions_user=True, last_message_from_other=True))
    assert result.needs_reply is True
    assert result.score >= 60
    assert any("mentioned directly" in why for why in result.why)


def test_dm_needs_reply_when_other_spoke_last():
    result = score_message(base_input(channel_kind="im", last_message_from_other=True, text="hey"))
    assert result.needs_reply is True


def test_dm_from_self_is_not_flagged():
    result = score_message(base_input(channel_kind="im", last_message_from_other=False, text="note to self"))
    assert result.needs_reply is False


def test_thread_parent_bonus():
    without = score_message(base_input(last_message_from_other=True))
    with_bonus = score_message(base_input(last_message_from_other=True, user_is_thread_parent=True))
    assert with_bonus.score == without.score + 30


def test_participated_thread_bonus():
    without = score_message(base_input(last_message_from_other=True))
    with_bonus = score_message(base_input(last_message_from_other=True, user_replied_in_thread=True))
    assert with_bonus.score == without.score + 25


def test_question_and_request_signals():
    result = score_message(
        base_input(text="can you review this? need your decision", age_hours=0.5, last_message_from_other=True)
    )
    assert "question" in " ".join(result.why)
    assert set(result.signals) >= {"review", "need", "decision", "can you"}
    # 10 (question) + 24 (signals, capped) + 20 (fresh) = 54
    assert result.score == 54
    assert result.needs_reply is True


def test_broadcast_mention_adds_score():
    without = score_message(base_input(text="heads up"))
    with_broadcast = score_message(base_input(text="heads up", mentions_broadcast=True))
    assert with_broadcast.score == without.score + 20


def test_score_clamped_to_100():
    result = score_message(
        base_input(
            channel_kind="im",
            mentions_user=True,
            mentions_broadcast=True,
            user_is_thread_parent=True,
            last_message_from_other=True,
            text="? can you review need approve urgent asap",
            age_hours=0.1,
        )
    )
    assert result.score == 100
    assert result.needs_reply is True


def test_detect_signals():
    has_question, signals = detect_signals("URGENT: can you approve?")
    assert has_question is True
    assert {"urgent", "approve", "can you"} <= set(signals)

    has_question, signals = detect_signals("all done, thanks!")
    assert has_question is False
    assert signals == []
