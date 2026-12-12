"""slack_state — inspect (and reset) the local watermarks that define "new"."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ..app import App
from ..directory import ChannelNotFound
from ..util.permalink import ts_age_human, ts_to_iso
from .common import as_tool_error


def register(server: MCPServer, app: App) -> None:
    @server.tool(
        name="slack_state",
        title="Slack: local triage state",
        description=(
            "Show the local watermarks that define what slack_whats_new considers "
            "'new' (per channel/DM), and optionally reset one. Resetting only "
            "affects this local bookkeeping — Slack's own unread state is never "
            "touched by this server."
        ),
    )
    @as_tool_error
    async def slack_state(
        reset_channel: Annotated[
            str | None, Field(description="Channel id or name whose watermark should be reset (next run looks back the full initial window).")
        ] = None,
    ) -> dict[str, Any]:
        reset = None
        if reset_channel:
            try:
                resolved = await app.directory.resolve_channel(reset_channel)
            except ChannelNotFound as exc:
                raise ValueError(str(exc)) from exc
            app.store.reset_watermark(resolved.id)
            reset = {"channel": resolved.id, "name": resolved.name, "reset": True}

        watermarks = []
        for channel_id, entry in app.store.list_watermarks():
            watermarks.append(
                {
                    "channel_id": channel_id,
                    "name": entry.name,
                    "kind": entry.kind,
                    "new_since_ts": entry.ts,
                    "new_since": ts_to_iso(entry.ts),
                    "age": ts_age_human(entry.ts),
                    "updated_at": entry.updated_at,
                }
            )

        return {
            "state_file": str(app.store.path),
            "watch_config": list(app.settings.watch) or "all visible channels and DMs",
            "initial_lookback_hours": app.settings.initial_lookback_hours,
            "reset": reset,
            "watermarks": watermarks,
            "note": "Watermarks only move forward when slack_whats_new reads a conversation (unless dry_run/since is used).",
        }
