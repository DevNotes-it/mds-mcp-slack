"""slack_whoami — identity, granted scopes, and the read-only guarantees."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from ..app import App
from ..config import has_write_scope
from ..slack.client import SlackApiError
from ..slack.methods import ALLOWED_METHODS
from .common import as_tool_error


def register(server: MCPServer, app: App) -> None:
    @server.tool(
        name="slack_whoami",
        title="Slack: who am I",
        description=(
            "Verify the Slack identity this server reads as, the workspace, the "
            "token's granted scopes, and the read-only enforcement guarantees. "
            "Call this first if anything seems off."
        ),
    )
    @as_tool_error
    async def slack_whoami() -> dict[str, Any]:
        auth = await app.client.call("auth.test", {})
        granted = app.granted_scopes
        if granted is None:
            try:
                scopes_data = await app.client.call("apps.permissions.scopes.list", {})
                granted = tuple(scopes_data.get("scopes") or ())
            except SlackApiError:
                granted = None

        warnings: list[str] = []
        if app.is_bot_token:
            warnings.append(
                "This is a BOT token (xoxb-): search.messages and personal DMs are "
                "not available with bot tokens, and triage cannot see what the user "
                "sees. Create a USER token (xoxp-) with read-only scopes — see "
                "docs/slack-setup.md."
            )
        if granted and has_write_scope(list(granted)):
            warnings.append(
                "The token has write scopes granted. The server still refuses every "
                "non-allowlisted method, but for least privilege consider revoking "
                "them in the Slack app config."
            )
        if granted and not has_write_scope(list(granted)) and granted:
            missing = [
                scope
                for scope in (
                    "channels:history",
                    "groups:history",
                    "im:history",
                    "mpim:history",
                    "search:read",
                )
                if scope not in granted
            ]
            if missing:
                warnings.append("Missing recommended read scopes: " + ", ".join(missing))

        return {
            "user": {"id": auth.get("user_id"), "name": auth.get("user")},
            "team": {"id": auth.get("team_id"), "name": auth.get("team"), "domain": auth.get("team_domain")},
            "token_type": "bot" if app.is_bot_token else ("user" if app.settings.token.startswith("xoxp") else "unknown"),
            "granted_scopes": list(granted) if granted else None,
            "warnings": warnings,
            "read_only_enforcement": {
                "allowed_methods": list(ALLOWED_METHODS),
                "note": (
                    "The client refuses every Slack Web API method not on this list "
                    "before any network call. In particular it can never post, react, "
                    "pin, or mark conversations as read — unread state stays untouched."
                ),
            },
            "state_file": str(app.store.path),
        }
