"""Heuristic prioritization of Slack messages/threads.

The scores are deliberately simple and explainable: they surface candidates
for "this probably needs you". The final judgement (summarize, decide what is
needed from the user, draft a response) belongs to the agent host — this module
only ranks and explains.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..slack.types import ChannelKind, is_dm_kind

# Words/phrases that usually mean "someone needs something from you".
REQUEST_WORDS: tuple[str, ...] = (
    "need",
    "review",
    "approve",
    "confirm",
    "decide",
    "decision",
    "help",
    "block",
    "blocked",
    "blocking",
    "urgent",
    "asap",
    "eod",
    "deadline",
    "waiting",
    "can you",
    "could you",
    "please",
    "any update",
    "status",
    "should we",
    "shall we",
    "your take",
    "thoughts?",
    "opinion",
)

NEEDS_REPLY_SCORE = 40


@dataclass
class PriorityInput:
    channel_kind: ChannelKind
    mentions_user: bool
    mentions_broadcast: bool
    user_is_thread_parent: bool
    user_replied_in_thread: bool
    last_message_from_other: bool
    text: str
    age_hours: float


@dataclass
class PriorityResult:
    score: int
    needs_reply: bool
    why: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)


def detect_signals(text: str) -> tuple[bool, list[str]]:
    """Returns (has_question, matched_request_signals)."""
    has_question = "?" in text
    lowered = text.lower()
    signals = [word for word in REQUEST_WORDS if word in lowered]
    return has_question, signals


def score_message(inp: PriorityInput) -> PriorityResult:
    """Score a message/thread item 0-100 with human-readable reasons."""
    score = 0
    why: list[str] = []

    if is_dm_kind(inp.channel_kind):
        score += 45 if inp.channel_kind == "im" else 35
        why.append("direct message" if inp.channel_kind == "im" else "group DM")
    elif inp.channel_kind == "group":
        score += 5

    if inp.mentions_user:
        score += 60
        why.append("you are mentioned directly")

    if inp.mentions_broadcast:
        score += 20
        why.append("@channel/@here/@usergroup mention")

    if inp.user_is_thread_parent and inp.last_message_from_other:
        score += 30
        why.append("you started this thread and others replied")
    elif inp.user_replied_in_thread and inp.last_message_from_other:
        score += 25
        why.append("you are part of this conversation — the last word is not yours")

    has_question, signals = detect_signals(inp.text)
    if has_question:
        score += 10
        why.append("message asks a question")
    if signals:
        score += min(8 * len(signals), 24)
        why.append("asks for: " + ", ".join(signals[:4]))

    if inp.age_hours <= 1:
        score += 20
        why.append("fresh (<1h old)")
    elif inp.age_hours <= 24:
        score += 10
    elif inp.age_hours <= 72:
        score += 5

    score = max(0, min(100, score))
    # "Needs reply" = the ball is with the user: they are mentioned, or
    # someone else spoke last AND it's a DM or the signals are strong enough.
    needs_reply = inp.mentions_user or (
        inp.last_message_from_other
        and (is_dm_kind(inp.channel_kind) or score >= NEEDS_REPLY_SCORE)
    )
    return PriorityResult(score=score, needs_reply=needs_reply, why=why, signals=signals)


def is_probably_question(text: str) -> bool:
    return bool(re.search(r"\?\s*$|\bcan you\b|\bcould you\b|\bwould you\b", text.lower()))
