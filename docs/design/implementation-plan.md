# Implementation plan — mds-mcp-slack

Living checklist for continuing work (any instance). Ordered by dependency;
check items off as they complete. Conventions: Conventional Commits
(`type(scope): subject`), docs updated in the same effort as code
(MDS Harness main rules). See `context.md` in this folder for decisions,
stack quirks and the file map — read that first.

Status legend: `[ ]` todo · `[~]` in progress · `[x]` done

## Current status (2026-12-13)

- v0.1.0. Pushed to origin `main`: `git@github.com:DevNotes-it/mds-mcp-slack.git`
  (root commit `4a866d2`, docs handoff `b6a4d25`, plus the docs-sync commit
  that follows). Further pushes: ask the user first (MDS Harness rule).
- 52 tests green: `uv run pytest`.
- All v1 tools implemented + covered (incl. in-process MCP session e2e).
- Blocked on live verification: needs a real Slack user token from the user
  (setup steps: `docs/slack-setup.md`).

## Done

### Phase 1 — Foundation `[x]`

- [x] Repo scaffold mirroring `mds-mcp-teams` conventions (pyproject +
      hatchling, src layout, `.python-version` 3.12, uv, pytest-asyncio
      auto mode, `~/.config/mds-mcp-slack` home).
- [x] `config.py`: Settings from env (`.env` fallback), ConfigError,
      fail-fast validation (bot-token detection, write-scope detection).
- [x] Slack client: async httpx, **method allowlist enforced before
      network**, ratelimited retries (Retry-After), error mapping.
- [x] State store: per-conversation watermarks + user/channel caches,
      atomic JSON writes, corrupt-file recovery.
- [x] Directory: user/channel resolution, caches, `users.info` fallback for
      restricted workspaces.

### Phase 2 — Tools `[x]`

- [x] `slack_whoami` — identity, granted scopes, enforcement guarantees,
      warnings (bot token / write scopes / missing scopes).
- [x] `slack_list_channels` — channels + DMs, watch status.
- [x] `slack_read_channel` / `slack_read_thread` — chronological output,
      thread summaries, permalinks, "from user" flags.
- [x] `slack_search` — search.messages, Slack operators, channel scoping.
- [x] `slack_whats_new` — watermark triage: DMs first, 72h thread-root
      window, priority scoring, needs_reply, permalinks, thread context,
      dry_run + explicit since modes.
- [x] `slack_state` — inspect/reset watermarks.
- [x] Server `INSTRUCTIONS` — host-orchestrated workflow (triage → read →
      KB via other MCPs → draft to user, never post).

### Phase 3 — Quality `[x]`

- [x] 52 tests (see `context.md` for the inventory).
- [x] Entry points smoke-tested: clean stderr failure without token.
- [x] README + `docs/slack-setup.md` (app creation, scopes, token, verify,
      troubleshooting).

## Next steps (in order)

### Phase 4 — Live verification `[ ]` (needs the user)

- [ ] User creates the Slack app + user token per `docs/slack-setup.md`
      (workspace admin approval may be required).
- [ ] Register the server in OpenCode (snippet in README "Setup").
- [ ] Live checks against the real workspace:
  - [ ] `slack_whoami`: granted scopes are exactly the 10 read-only ones.
  - [ ] `slack_whats_new`: DMs first; permalinks open in browser;
        `slack_state` shows watermarks advancing.
  - [ ] `slack_search` with `from:` / `in:` / `has:link`.
  - [ ] **Verify Slack unread badges stay untouched** after runs (core
        promise — check visually in the Slack client).
  - [ ] First-run 7-day lookback behaves; `MDS_SLACK_WATCH` narrowing works.
- [ ] Tune scoring weights / `NEEDS_REPLY_SCORE` after real usage.

### Phase 5 — Polish `[ ]`

- [x] Push to origin (done 2026-12-13, user-approved).
- [ ] LICENSE file (Apache-2.0 declared in pyproject; no file yet —
      `mds-mcp-teams` has the same gap, keep consistent when fixing).
- [ ] CI: GitHub Actions (uv sync + pytest on push/PR).
- [ ] Linting: ruff — add when `mds-mcp-teams` does, keep both consistent.

### Phase 6 — v2 candidates (not committed, discuss first) `[ ]`

- [ ] Per-thread watermarks → detect new replies in threads whose root is
      older than the 72h scan window (current v1 limitation).
- [ ] Entity extraction beyond URLs (Jira keys `MDS-123`, Confluence page
      names, file references) to feed host KB lookups.
- [ ] Runtime watch-list management tool (currently config-only).
- [ ] `slack_read_channel` pagination beyond `MDS_SLACK_PAGE_SIZE`.

## Open questions / risks

- Workspace admin approval for app install — user-side, unknown until tried.
- `users:read` may be restricted in the workspace → mentions degrade to raw
  ids (handled, documented in setup troubleshooting).
- `search.messages` rate limits (~1 req/s tier) — client retries; keep
  agents from looping on search.
- mcp SDK pinned `>=2,<3`. The e2e test uses the private
  `_lowlevel_server.run` attr — re-check on any SDK bump.
