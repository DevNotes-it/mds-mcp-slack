# Context — decisions, quirks, environment

Everything a fresh instance needs to continue without re-deriving. Read this
plus `implementation-plan.md` in this folder before touching code.

## Repo & environment

- Path: `/home/darek/Projects/ZadiHome/mds-mcp-slack`
- Remote: `git@github.com:DevNotes-it/mds-mcp-slack.git`, branch `main`.
- **Pushed as of 2026-12-13** (root `4a866d2` + docs handoff `b6a4d25` +
  docs-sync commit). Further pushes: ask the user first (MDS Harness rule).
- Python 3.12 via uv (`.venv/` in repo, `uv.lock` gitignored — matches
  `mds-mcp-teams`).
- Run/test: `uv run pytest` · `uv run mds-mcp-slack` (needs `MDS_SLACK_TOKEN`)
  · `uv sync --extra dev`.
- Sibling repos, same conventions: `mds-mcp-jira`, `mds-mcp-confluence`,
  `mds-mcp-teams` (Python scaffold there: pyproject + `config.py` only).
- MDS Harness rules apply: Conventional Commits, docs kept up to date with
  code, ask before destructive actions/pushes, respect repo boundaries.

## Stack (locked in)

- Python >= 3.11 (running 3.12). **`mcp[cli]>=2,<3`** — SDK v2 renamed
  `FastMCP` → `MCPServer`: `from mcp.server.mcpserver import MCPServer`.
- httpx `AsyncClient` for the Slack Web API (POST JSON + `Bearer` token).
- pytest + pytest-asyncio (`asyncio_mode = "auto"` in pyproject).
- No other runtime deps.

## mcp SDK 2.x quirks (cost debugging time — don't rediscover)

- `MCPServer(name, title, description, instructions, version)`; tools via
  `@server.tool(name=..., title=..., description=...)` decorator; serve with
  `await server.run_stdio_async()` (sync `run()` wraps asyncio.run — call
  the async one when setup is already async, see `__main__.py`).
- Protocol objects are **snake_case**: `result.is_error`, `init.server_info`,
  `result.structured_content`.
- **Unexpected tool exceptions are masked** as generic "Error executing
  tool X". Raise `mcp.server.mcpserver.exceptions.ToolError(msg)` for
  anticipated failures — the message reaches the model. All tools are
  wrapped with `as_tool_error` in `tools/common.py` (converts
  `ChannelNotFound`, `SlackApiError`, `ValueError`, `httpx.HTTPError`).
- Tool params: `Annotated[T, Field(description=..., ge=..., le=...)]`
  (pydantic). Return `dict[str, Any]` → structured output.
- In-process e2e testing (see `tests/test_server_e2e.py`):
  `mcp.shared.memory.create_client_server_memory_streams()` +
  `mcp.client.session.ClientSession`; server side runs via the **private**
  `server._lowlevel_server.run(read, write, create_initialization_options())`
  — re-check on SDK bumps.
- `httpx.Request.content` (bytes) — not `.body` — in MockTransport handlers.

## Architecture decisions (and why)

1. **Read-only enforced in code, not just scopes.** Hard allowlist of 9
   read-only methods in `slack/methods.py`; `SlackClient.call()` refuses
   everything else *before any network request* — even if the token had
   write scopes. `conversations.mark` / `users.markConversation` are not on
   the list at all → unread state guaranteed untouched. Test:
   `tests/test_readonly_client.py` (asserts refused methods never hit the
   network).
2. **"New" = local per-conversation watermarks.** Slack exposes NO unread
   state to apps (badges are client-side). Watermarks live in
   `~/.config/mds-mcp-slack/state.json` (`MDS_MCP_SLACK_HOME`). Advancing a
   watermark is local bookkeeping only. First run looks back 7 days
   (`MDS_SLACK_INITIAL_LOOKBACK_HOURS=168`).
3. **User token (`xoxp-`) required.** `search.messages`, personal DMs and
   "read as the user" all need user scopes. Bot token (`xoxb-`) → degraded
   (no search/DMs); `slack_whoami` + startup warn.
4. **Prioritization = explainable heuristics** (`triage/priority.py`), not
   LLM: DMs high (+35/45), `@you` highest (+60), thread participation
   (+25/30), request words (+8 each, cap 24), question (+10), recency
   (+5/10/20), `@channel`/`@here` (+20). `needs_reply` only when the ball is
   with the user: mentioned, OR someone else spoke last AND (DM OR score ≥
   40 `NEEDS_REPLY_SCORE`). Scores are candidates; the host agent makes the
   final call.
5. **No inter-MCP calls.** KB check + response drafting = host
   orchestration, shipped as `MCPServer` instructions + README workflow.
   Slack tools return rich context for that: permalinks, `urls`,
   participants, `mentions_user`, thread text.
6. **Permalinks built locally from ts** (no `chat.getPermalink` scope
   needed): `https://{team_domain}.slack.com/archives/{cid}/p{ts_without_dot}`,
   threads append `?thread_ts={ts}&cid={cid}` (`util/permalink.py`).
7. **72h thread-root window** (`THREAD_ROOT_SCAN_HOURS` in
   `tools/whats_new.py`): history is fetched from `min(watermark,
   now-72h)` so new replies in active older threads are caught. New replies
   in threads with roots older than 72h are missed (v1 limitation;
   per-thread watermarks = v2 candidate).
8. **API cost bounds:** DMs scanned first; `MDS_SLACK_MAX_CHANNELS=60`
   channels/run; `MDS_SLACK_PAGE_SIZE=200` messages/channel/run;
   `MAX_THREADS_PER_RUN=40` thread-fetches/run. Per-run notes surface caps.
9. **Fail-fast startup** (`__main__.py`): `Settings.from_env` → `auth.test`
   → directory load → scopes introspection; any failure = clear stderr +
   exit 1. stdout is the MCP protocol channel — all logs to stderr.

## Key files map

```
src/mds_mcp_slack/
├── __main__.py          # entry: config → auth.test → directory → stdio
├── config.py            # Settings, ConfigError, has_write_scope
├── app.py               # App context: client/store/directory/identity
├── directory.py         # user+channel resolution, caches, ChannelNotFound
├── server.py            # MCPServer + INSTRUCTIONS (host workflow)
├── slack/methods.py     # THE read-only allowlist (9 methods)
├── slack/client.py      # SlackClient.call: allowlist + retries + errors
├── slack/types.py       # Slack object shapes, channel_kind
├── state/store.py       # StateStore: watermarks + caches, atomic JSON
├── triage/priority.py   # scoring: score_message, detect_signals
├── util/                # text (mrkdwn), permalink, timeutil
└── tools/
    ├── common.py        # serialize_message/serialize_channel,
    │                    # thread_permalink, as_tool_error, truncate
    ├── whoami.py channels.py read.py search.py
    ├── whats_new.py     # run_whats_new() — testable core + thin tool
    └── state_tools.py
```

## Test inventory (52, all green)

- `test_readonly_client.py` — allowlist enforcement (write/mark-read methods
  never reach network), ratelimit retry, error mapping.
- `test_whats_new.py` — triage scenario integration vs mocked Slack
  (watermarks, dry_run, explicit since, watch filter, caps).
- `test_server_e2e.py` — in-process MCP session: init, schemas, calls
  (whoami/list_channels/whats_new), error path.
- `test_priority.py`, `test_text.py`, `test_permalink.py`, `test_state.py`,
  `test_config.py` — units.
- `conftest.py` — `MockSlack` (routes + `raw_responses`, records calls,
  httpx MockTransport).

## Env vars

| Var | Default | Used for |
| --- | --- | --- |
| `MDS_SLACK_TOKEN` | — (required) | Slack user token (`xoxp-`) |
| `MDS_MCP_SLACK_HOME` | `~/.config/mds-mcp-slack` | state.json location |
| `MDS_SLACK_WATCH` | all visible | channels/DMs watched in whats_new |
| `MDS_SLACK_INITIAL_LOOKBACK_HOURS` | `168` | first-run window |
| `MDS_SLACK_MAX_CHANNELS` | `60` | channels per whats_new run |
| `MDS_SLACK_PAGE_SIZE` | `200` | messages per channel per run |

## Known v1 limitations (documented in README too)

- New replies in threads with roots > 72h old not detected.
- Restricted user directory (`users:read` unavailable) → mentions show raw
  ids.
- Search rate limits (~1 req/s tier) — client retries, agents shouldn't loop.
- `slack_read_channel` capped at `MDS_SLACK_PAGE_SIZE` messages, no deep
  pagination.
