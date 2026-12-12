"""slack_search — full-text search across everything the user can see."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ..app import App
from ..util.permalink import ts_age_human, ts_to_iso
from .common import as_tool_error, truncate


def register(server: MCPServer, app: App) -> None:
    @server.tool(
        name="slack_search",
        title="Slack: search messages",
        description=(
            "Full-text search across all channels, DMs and threads the user can see. "
            "Supports Slack search operators in the query (e.g. 'from:@someone', "
            "'in:#channel', 'before:2024-01-01', 'has:link', quotes for phrases). "
            "Search is rate-limited by Slack — avoid rapid repeated calls."
        ),
    )
    @as_tool_error
    async def slack_search(
        query: Annotated[str, Field(description="Search query, Slack search syntax supported.")],
        channel: Annotated[
            str | None, Field(description="Restrict to a channel (id or name); appended as in:#channel.")
        ] = None,
        count: Annotated[int, Field(description="Results per page (1-100, default 20).", ge=1, le=100)] = 20,
        sort: Annotated[str, Field(description="'timestamp' (newest first) or 'score' (best match).")] = "timestamp",
        page: Annotated[int, Field(description="Result page (1-based).", ge=1)] = 1,
    ) -> dict[str, Any]:
        if sort not in ("timestamp", "score"):
            raise ValueError("sort must be 'timestamp' or 'score'.")

        search_query = query.strip()
        if channel:
            resolved = await app.directory.resolve_channel(channel)
            if resolved.kind in ("im", "mpim"):
                raise ValueError(
                    "Cannot scope search to a DM. Search covers DMs automatically "
                    "when the user is a participant — drop the channel filter or "
                    "use a channel name."
                )
            if resolved.name:
                search_query = f"{search_query} in:#{resolved.name}"

        data = await app.client.call(
            "search.messages",
            {"query": search_query, "count": count, "page": page, "sort": sort},
        )
        payload = data.get("messages") or {}
        matches = payload.get("matches") or []
        pagination = payload.get("pagination") or {}

        items = []
        for match in matches:
            ts = match.get("ts") or ""
            previous = match.get("previous") or {}
            items.append(
                {
                    "channel": match.get("channel"),
                    "permalink": match.get("permalink"),
                    "ts": ts,
                    "date_iso": ts_to_iso(ts) if ts else None,
                    "age": ts_age_human(ts) if ts else None,
                    "author": match.get("username"),
                    "text": truncate(app.format(match.get("text"))),
                    "context": {
                        "previous": truncate(app.format(previous.get("text")), 200) if previous.get("text") else None,
                        "current": match.get("current"),
                    }
                    if (previous.get("text") or match.get("current"))
                    else None,
                }
            )

        return {
            "query": data.get("query", search_query),
            "total": pagination.get("total_count"),
            "page": pagination.get("page", page),
            "pages": pagination.get("pages"),
            "count": len(items),
            "results": items,
            "note": (
                "Permalinks come straight from Slack and open the exact message "
                "(or thread reply). Search only covers content the user can access."
            ),
        }
