"""slack_read_channel / slack_read_thread — reading messages and threads.

Reading never changes Slack-side state: history/replies do not mark anything
as read (those methods are not even on the allowlist).
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ..app import App
from ..util.permalink import ts_to_iso
from ..util.timeutil import epoch_str, parse_ts_or_iso
from .common import as_tool_error, serialize_channel, serialize_message, thread_permalink


def _parse_on_or_after(value: str) -> str:
    """Accept ISO-8601 or a Slack ts; return a Slack ts string."""
    return epoch_str(parse_ts_or_iso(value))


def register(server: MCPServer, app: App) -> None:
    @server.tool(
        name="slack_read_channel",
        title="Slack: read channel messages",
        description=(
            "Read the latest messages of a channel or DM (thread roots, with thread "
            "summaries). Nothing is marked as read. Returns permalinks for every "
            "message. Address channels by id or name."
        ),
    )
    @as_tool_error
    async def slack_read_channel(
        channel: Annotated[str, Field(description="Channel id (C...) or name (with or without #).")],
        limit: Annotated[int, Field(description="Number of messages (1-200, default 50).", ge=1, le=200)] = 50,
        on_or_after: Annotated[
            str | None, Field(description="Only messages at/after this ISO-8601 date or Slack ts.")
        ] = None,
    ) -> dict[str, Any]:
        resolved = await app.directory.resolve_channel(channel)
        params: dict[str, Any] = {"channel": resolved.id, "limit": limit}
        if on_or_after:
            params["oldest"] = _parse_on_or_after(on_or_after)

        data = await app.client.call("conversations.history", params)
        messages = [m for m in data.get("messages", []) if not m.get("subtype")]
        messages.reverse()  # Slack returns newest-first; present chronological

        return {
            "channel": serialize_channel(app, resolved),
            "count": len(messages),
            "messages": [serialize_message(app, resolved.id, m) for m in messages],
            "has_more_older": bool(data.get("has_more")),
            "note": "Use slack_read_thread with a thread_ts to follow a thread.",
        }

    @server.tool(
        name="slack_read_thread",
        title="Slack: read a thread",
        description=(
            "Read a full conversation thread (root + all replies), oldest first. "
            "Flags which messages are from the user. Nothing is marked as read."
        ),
    )
    @as_tool_error
    async def slack_read_thread(
        channel: Annotated[str, Field(description="Channel id (C...) or name.")],
        thread_ts: Annotated[str, Field(description="The thread's root timestamp (ts of the root message).")],
        limit: Annotated[int, Field(description="Max messages to return (1-500, default 200).", ge=1, le=500)] = 200,
    ) -> dict[str, Any]:
        resolved = await app.directory.resolve_channel(channel)
        messages: list[dict] = []
        cursor: str | None = None
        while len(messages) < limit:
            params: dict[str, Any] = {"channel": resolved.id, "ts": thread_ts, "limit": min(200, limit - len(messages))}
            if cursor:
                params["cursor"] = cursor
            data = await app.client.call("conversations.replies", params)
            batch = [m for m in data.get("messages", []) if not m.get("subtype")]
            messages.extend(batch)
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or None
            if not cursor or not data.get("has_more"):
                break

        messages = messages[:limit]
        participants: list[dict[str, Any]] = []
        seen_users: set[str] = set()
        for m in messages:
            user_id = m.get("user")
            if user_id and user_id not in seen_users:
                seen_users.add(user_id)
                participants.append(
                    {"id": user_id, "name": app.display_name(user_id) or m.get("username") or user_id}
                )

        return {
            "channel": serialize_channel(app, resolved),
            "thread_ts": thread_ts,
            "permalink": thread_permalink(app, resolved.id, thread_ts),
            "count": len(messages),
            "participants": participants,
            "messages": [serialize_message(app, resolved.id, m, include_thread=False) for m in messages],
        }
