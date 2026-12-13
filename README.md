# mds-mcp-slack

Read-only MCP server for Slack: **search, read messages/threads, and triage
what needs the user** — without ever posting and without ever marking anything
as read.

Part of the `mds-mcp-*` family (see `mds-mcp-jira`, `mds-mcp-confluence`,
`mds-mcp-teams`).

## What it guarantees

- **Read-only, enforced in code.** The Slack client has a hard allowlist of
  Web API methods (`src/mds_mcp_slack/slack/methods.py`). Anything else —
  `chat.postMessage`, reactions, pins, `conversations.mark`, … — is refused
  *before any network request*, even if the token happened to have write
  scopes. A unit test asserts this.
- **Unread state stays untouched.** The server never calls
  `conversations.mark` / `users.markConversation` (not on the allowlist), so
  conversations stay unread in your Slack client while the agent reads them.
- **Least-privileged token.** It expects a Slack **user token** (`xoxp-`)
  with read-only scopes only — see [docs/slack-setup.md](docs/slack-setup.md).

## What it does

| Tool | Purpose |
| --- | --- |
| `slack_whats_new` | **Triage entry point.** Everything new since the last check (DMs first), ranked by how much it needs you: priority score, `needs_reply` flag, reasons, permalinks, thread context. Nothing marked as read. |
| `slack_read_thread` | Full thread (root + replies), oldest first, your messages flagged, thread permalink. |
| `slack_read_channel` | Latest messages of a channel/DM, with thread summaries. |
| `slack_search` | Full-text search across everything the user can see (Slack search syntax: `from:`, `in:`, `before:`, `has:link`, …). |
| `slack_list_channels` | Channels, private channels, DMs, group DMs. |
| `slack_whoami` | Identity, workspace, granted scopes, enforcement guarantees. |
| `slack_state` | Inspect/reset the local watermarks that define "new". |

### How "new" and "unread" work

Slack exposes **no unread state to apps** — unread badges live in the Slack
client. So `slack_whats_new` keeps its own per-conversation watermark in a
local state file (`~/.config/mds-mcp-slack/state.json`, override with
`MDS_MCP_SLACK_HOME`). "New" = anything after the watermark. Advancing a
watermark is local bookkeeping only; Slack's unread state is never touched.
The first run looks back 7 days (`MDS_SLACK_INITIAL_LOOKBACK_HOURS`).

### Prioritization

`slack_whats_new` scores each item 0–100 with explainable reasons:

- DMs / group DMs rank high; a direct `@you` mention ranks highest
- threads you started (or joined) where someone else replied last
- questions and request words ("need", "review", "approve", "blocked",
  "urgent", "can you", …), `@channel`/`@here` mentions, recency
- `needs_reply: true` when the ball is with you (you're mentioned, or someone
  else spoke last in a DM or on a strong-signal item)

The scores are candidates, not verdicts — the agent makes the final call when
summarizing.

## Setup

1. Create a Slack app with **read-only user scopes** and get a user token:
   [docs/slack-setup.md](docs/slack-setup.md) (step by step).
2. Install the package: `uv sync` (Python ≥ 3.11).
3. Register it with your MCP client (examples below).

### OpenCode

```json
{
  "mcp": {
    "slack": {
      "type": "local",
      "command": ["/path/to/mds-mcp-slack/.venv/bin/mds-mcp-slack"],
      "environment": {
        "MDS_SLACK_TOKEN": "xoxp-..."
      },
      "enabled": true
    }
  }
}
```

### Any stdio MCP client (Claude Desktop, etc.)

```json
{
  "mcpServers": {
    "slack": {
      "command": "/path/to/mds-mcp-slack/.venv/bin/mds-mcp-slack",
      "env": { "MDS_SLACK_TOKEN": "xoxp-..." }
    }
  }
}
```

The server fails fast with a clear stderr message if the token is missing,
invalid, or a bot token (bot tokens lose search + DMs + "read as you").

## Working with knowledge bases and drafting responses

MCP servers don't call each other — **your agent host orchestrates**. The
Slack server stays a dumb read-only tool source and returns rich context
(participants, permalinks, URLs mentioned, thread text). The recommended flow
the agent follows (also shipped as server `instructions`):

1. `slack_whats_new` → ranked items; pick what needs you.
2. `slack_read_thread` for full context on the chosen items.
3. Collect facts from other MCP servers — your knowledge base
   (`mds-mcp-confluence`, the KnowledgeBase repo), `mds-mcp-jira`, … — using
   the URLs/names found in the messages (every item carries `urls`).
4. **Draft the response and return it to the user in the conversation**, with
   the message/thread permalink. Never post to Slack — the user reviews and
   sends it themselves.

Example: *"Thread '#deploy in #general' — Alice asks whether the rollback was
verified; she needs your approval today. KB says rollback procedure is X
(link). Draft reply: … Permalink: https://…/p17…"*

## Configuration

| Env var | Default | Meaning |
| --- | --- | --- |
| `MDS_SLACK_TOKEN` | — (required) | Slack user token (`xoxp-`), read-only scopes |
| `MDS_MCP_SLACK_HOME` | `~/.config/mds-mcp-slack` | Where `state.json` lives |
| `MDS_SLACK_WATCH` | all visible | Comma-separated channel ids/names to watch in `slack_whats_new` |
| `MDS_SLACK_INITIAL_LOOKBACK_HOURS` | `168` | First-run lookback window |
| `MDS_SLACK_MAX_CHANNELS` | `60` | Max channels scanned per `slack_whats_new` run |
| `MDS_SLACK_PAGE_SIZE` | `200` | Max messages fetched per channel per `slack_whats_new` run |

## Known limitations (v1)

- New replies in threads whose root is older than 72h are not detected
  (per-thread watermarks would fix this — roadmap).
- If your workspace restricts the user directory (`users:read` unavailable),
  mentions fall back to raw user ids.
- `search.messages` is rate-limited by Slack (~1 req/s tier); the client
  retries on `ratelimited` but avoid rapid repeated searches.

## Development

Design docs for continuing work: [implementation plan](docs/design/implementation-plan.md) ·
[context & decisions](docs/design/context.md).

```bash
uv sync --extra dev     # install with dev deps
uv run pytest           # tests: allowlist enforcement, triage, MCP session e2e
uv run mds-mcp-slack    # run the server (needs MDS_SLACK_TOKEN)
```

Layout:

```
src/mds_mcp_slack/
├── __main__.py        # entry point: config → auth.test → directory → stdio server
├── config.py          # Settings from env (.env loaded if present)
├── app.py             # shared app context (client, store, identity)
├── directory.py       # user/channel resolution with caches
├── server.py          # MCPServer construction + agent instructions
├── slack/
│   ├── methods.py     # THE read-only allowlist
│   ├── client.py      # async Slack client (allowlist enforced, rate-limit retries)
│   └── types.py       # Slack object shapes
├── state/store.py     # watermarks + directory caches (atomic JSON)
├── triage/priority.py # scoring heuristics
├── util/              # text (mrkdwn), permalinks, time helpers
└── tools/             # one module per tool
```

## License

Apache-2.0
