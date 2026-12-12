"""slack_list_channels — channels and DMs visible to the user."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ..app import App
from ..directory import ChannelNotFound
from .common import as_tool_error, serialize_channel


def register(server: MCPServer, app: App) -> None:
    @server.tool(
        name="slack_list_channels",
        title="Slack: list channels & DMs",
        description=(
            "List the channels, private channels, DMs and group DMs visible to the "
            "user this server reads as. Use the returned ids with slack_read_channel, "
            "slack_read_thread and slack_whats_new."
        ),
    )
    @as_tool_error
    async def slack_list_channels(
        include_dms: Annotated[bool, Field(description="Include DMs and group DMs (default true).")] = True,
    ) -> dict[str, Any]:
        channels = app.directory.list_channels()
        if not include_dms:
            channels = [c for c in channels if c.kind not in ("im", "mpim")]

        watched_ids: set[str] | None = None
        if app.settings.watch:
            watched_ids = set()
            for needle in app.settings.watch:
                try:
                    watched_ids.add((await app.directory.resolve_channel(needle)).id)
                except ChannelNotFound:
                    continue

        items = []
        for channel in channels:
            item = serialize_channel(app, channel)
            item["watched_by_whats_new"] = watched_ids is None or channel.id in watched_ids
            items.append(item)

        return {
            "count": len(items),
            "channels": items,
            "note": "Names resolve in slack_read_channel/slack_read_thread (with or without #).",
        }
