"""In-process MCP session test: the real MCPServer, real tool schemas, mocked Slack.

Verifies the wiring end to end: initialization (name + instructions), tool
registration, JSON schemas with descriptions, and successful/error tool calls
over a real MCP ClientSession.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from conftest import MockSlack
from mcp.client.session import ClientSession
from mcp.shared.memory import create_client_server_memory_streams
from test_whats_new import build_mock, make_app

from mds_mcp_slack.app import App
from mds_mcp_slack.server import build_server

EXPECTED_TOOLS = {
    "slack_whoami",
    "slack_list_channels",
    "slack_read_channel",
    "slack_read_thread",
    "slack_search",
    "slack_whats_new",
    "slack_state",
}


def result_payload(result: Any) -> Any:
    """Extract the tool result payload (structured content or JSON text)."""
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured
    texts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
    return json.loads(texts[0]) if texts else None


async def test_server_end_to_end(tmp_path):
    mock = build_mock()
    mock.route(
        "auth.test",
        {
            "ok": True,
            "url": "https://test.slack.com/",
            "team": "Test workspace",
            "user": "Dariusz",
            "team_id": "T1",
            "user_id": "U_me",
            "team_domain": "test",
        },
    )
    mock.route(
        "apps.permissions.scopes.list",
        {
            "ok": True,
            "scopes": [
                "channels:read",
                "channels:history",
                "groups:read",
                "groups:history",
                "im:read",
                "im:history",
                "mpim:read",
                "mpim:history",
                "search:read",
                "users:read",
            ],
        },
    )
    app = await make_app(tmp_path, mock)
    server = build_server(app)

    async with create_client_server_memory_streams() as (client_streams, server_streams):
        server_task = asyncio.create_task(
            server._lowlevel_server.run(  # noqa: SLF001 - in-process test harness
                server_streams[0],
                server_streams[1],
                server._lowlevel_server.create_initialization_options(),  # noqa: SLF001
            )
        )
        try:
            async with ClientSession(client_streams[0], client_streams[1]) as session:
                init = await session.initialize()
                assert init.server_info.name == "mds-mcp-slack"
                assert init.instructions and "READ-ONLY" in init.instructions

                tools = await session.list_tools()
                assert {t.name for t in tools.tools} == EXPECTED_TOOLS
                schema_dump = json.dumps([t.model_dump() for t in tools.tools])
                assert "Triage entry point" in schema_dump  # whats_new description
                assert "description" in schema_dump  # parameter descriptions present

                who = await session.call_tool("slack_whoami", {})
                assert not who.is_error
                who_payload = result_payload(who)
                assert who_payload["user"]["id"] == "U_me"
                assert who_payload["token_type"] == "user"
                assert who_payload["warnings"] == []
                assert who_payload["read_only_enforcement"]["allowed_methods"]

                chans = await session.call_tool("slack_list_channels", {})
                assert not chans.is_error
                chans_payload = result_payload(chans)
                assert chans_payload["count"] == 2
                assert all("watched_by_whats_new" in c for c in chans_payload["channels"])
                dm = next(c for c in chans_payload["channels"] if c["kind"] == "im")
                assert dm["display"] == "DM with Alice"

                whats_new = await session.call_tool("slack_whats_new", {"limit": 10})
                assert not whats_new.is_error
                payload = result_payload(whats_new)
                assert payload["totals"]["items"] == 3
                assert payload["items"][0]["priority"]["score"] >= payload["items"][-1]["priority"]["score"]

                bad = await session.call_tool("slack_read_channel", {"channel": "no-such-channel"})
                assert bad.is_error
                bad_text = "".join(c.text for c in bad.content if getattr(c, "type", None) == "text")
                assert "no-such-channel" in bad_text
        finally:
            server_task.cancel()
            with contextlib.suppress(BaseException):
                await server_task
