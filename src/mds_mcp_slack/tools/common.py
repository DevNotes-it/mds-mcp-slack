"""Shared helpers for serializing Slack messages into tool output."""

from __future__ import annotations

import functools
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..app import App
from ..directory import ChannelNotFound
from ..slack.client import SlackApiError
from ..slack.types import SlackMessage
from ..util.permalink import ts_age_human, ts_to_iso
from ..util.text import extract_urls, mentions_user

TEXT_TRUNCATE = 600

# Failures we expect and want to surface verbatim to the model (the SDK masks
# anything else as a generic "Error executing tool ..." crash message).
_EXPECTED_FAILURES = (ChannelNotFound, SlackApiError, ValueError, httpx.HTTPError)


def as_tool_error(fn: Any) -> Any:
    """Wrap an async tool: convert expected domain failures into ToolError."""

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return await fn(*args, **kwargs)
        except ToolError:
            raise
        except _EXPECTED_FAILURES as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


def truncate(text: str, limit: int = TEXT_TRUNCATE) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def thread_permalink(app: App, channel_id: str, thread_ts: str) -> str:
    """Link that opens the thread view for ``thread_ts``."""
    base = app.permalink(channel_id, thread_ts)
    return f"{base}?thread_ts={thread_ts}&cid={channel_id}"


def serialize_message(
    app: App,
    channel_id: str,
    message: SlackMessage,
    *,
    include_thread: bool = True,
    truncate_text: int = TEXT_TRUNCATE,
) -> dict[str, Any]:
    """Serialize one Slack message into a compact, LLM-friendly dict.

    - Messages fetched from channel history are thread roots: when they have
      replies, a ``thread`` summary is attached.
    - Messages fetched from a thread carry ``thread_ts``; their permalink
      points at the thread view.
    """
    ts = message.get("ts", "")
    raw_text = message.get("text")
    thread_ts = message.get("thread_ts")

    result: dict[str, Any] = {
        "ts": ts,
        "date_iso": ts_to_iso(ts) if ts else None,
        "age": ts_age_human(ts) if ts else None,
        "author": app.author_of(message),
        "text": truncate(app.format(raw_text), truncate_text),
        "mentions_user": mentions_user(raw_text, app.self_id),
        "urls": extract_urls(raw_text),
        "permalink": app.permalink(channel_id, ts, thread_ts),
        "is_from_user": message.get("user") == app.self_id,
    }

    reply_count = message.get("reply_count") or 0
    if include_thread and reply_count > 0:
        anchor_ts = thread_ts or ts
        result["thread"] = {
            "thread_ts": anchor_ts,
            "reply_count": reply_count,
            "permalink": thread_permalink(app, channel_id, anchor_ts),
            "participants": message.get("reply_users_count"),
            "latest_reply": message.get("latest_reply"),
        }
    return result


def serialize_channel(app: App, channel: Any) -> dict[str, Any]:
    """Serialize a CachedChannel."""
    if channel.kind == "im" and channel.user_id:
        display = f"DM with {app.display_name(channel.user_id) or channel.user_id}"
    elif channel.name:
        display = f"#{channel.name}"
    else:
        display = channel.id
    return {
        "id": channel.id,
        "name": channel.name,
        "kind": channel.kind,
        "is_private": channel.is_private,
        "is_dm": channel.kind in ("im", "mpim"),
        "display": display,
    }
