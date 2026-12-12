"""Server construction: MCPServer instance + tool registration."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import __version__
from .app import App
from .tools import register_all

INSTRUCTIONS = """\
mds-mcp-slack is a READ-ONLY view of Slack for triaging what needs the user.

Guarantees (enforced in code, not just configuration):
- The server may only call read-only Slack Web API methods (allowlist).
- It never posts, reacts, pins, edits, or marks conversations as read —
  unread state in the Slack client stays exactly as it was.

Recommended workflow:
1. slack_whats_new — ranked items that need attention (priority score,
   needs_reply flag, reasons, permalinks). DMs and direct @mentions rank
   highest. "New" means new since the last local check (Slack exposes no
   unread state to apps); the first run looks back 7 days.
2. For items worth acting on: slack_read_thread (or slack_read_channel)
   to get full context.
3. Gather facts from other sources — knowledge base MCP servers, Jira,
   Confluence — using the URLs, names and links found in the messages.
4. Draft the response and present it HERE, in the conversation, together
   with the message/thread permalink. Never post it to Slack; the user
   reviews and sends it themselves.

Other tools: slack_search (full-text search across everything the user can
see), slack_list_channels, slack_whoami (identity + scopes + guarantees),
slack_state (local watermarks that define "new").
"""


def build_server(app: App) -> MCPServer:
    server = MCPServer(
        name="mds-mcp-slack",
        title="MDS Slack (read-only)",
        description=(
            "Read-only Slack triage: search messages, read channels/threads, and "
            "prioritize what needs the user. Never posts, never marks anything read."
        ),
        instructions=INSTRUCTIONS,
        version=__version__,
    )
    register_all(server, app)
    return server
