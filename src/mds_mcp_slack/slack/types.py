"""Minimal typed shapes of the Slack Web API objects this server uses."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

ChannelKind = Literal["channel", "group", "im", "mpim"]


class SlackUser(TypedDict, total=False):
    id: str
    name: str
    real_name: str
    deleted: bool
    is_bot: bool
    profile: dict[str, Any]


class SlackChannel(TypedDict, total=False):
    id: str
    name: str
    is_channel: bool
    is_group: bool
    is_im: bool
    is_mpim: bool
    is_private: bool
    is_archived: bool
    num_members: int
    user: str  # for DM channels: the other user's id
    topic: dict[str, Any]
    purpose: dict[str, Any]


class SlackMessage(TypedDict, total=False):
    ts: str
    thread_ts: str
    text: str
    user: str
    username: str
    bot_id: str
    subtype: str
    reply_count: int
    reply_users: list[str]
    reply_users_count: int
    latest_reply: str
    parent_user_id: str
    edited: dict[str, Any]


class SearchMatch(TypedDict, total=False):
    type: str
    channel: str
    username: str
    ts: str
    date: int
    permalink: str
    text: str
    previous: dict[str, Any]
    current: str


def channel_kind(channel: SlackChannel) -> ChannelKind:
    if channel.get("is_im"):
        return "im"
    if channel.get("is_mpim"):
        return "mpim"
    if channel.get("is_group"):
        return "group"
    return "channel"


def is_dm_kind(kind: ChannelKind) -> bool:
    return kind in ("im", "mpim")
