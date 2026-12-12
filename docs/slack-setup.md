# Setting up the Slack app (read-only user token)

`mds-mcp-slack` reads Slack **as you**: it needs a Slack **user token**
(`xoxp-...`) with read-only scopes. A user token is what makes personal DMs,
search, and "what needs *me*" triage possible — bot tokens (`xoxb-`) cannot
search and cannot see your DMs.

You need to be a member of the target Slack workspace. Installing an app may
require workspace admin approval, depending on your workspace settings.

## 1. Create the app

1. Go to <https://api.slack.com/apps> and click **Create New App** →
   **From scratch**.
2. Name it (e.g. `mds-mcp-slack`) and pick your workspace.

## 2. Grant read-only user scopes

1. In the app settings, open **OAuth & Permissions** (left sidebar, under
   *Scopes*).
2. Under **User Token Scopes**, click **Add an OAuth Scope** and add exactly
   these ten:

   | Scope | Why |
   | --- | --- |
   | `channels:read` | list public channels |
   | `channels:history` | read public channel messages |
   | `groups:read` | list private channels |
   | `groups:history` | read private channel messages |
   | `im:read` | list your DMs |
   | `im:history` | read your DMs |
   | `mpim:read` | list group DMs |
   | `mpim:history` | read group DMs |
   | `search:read` | full-text search |
   | `users:read` | resolve user names (optional but recommended) |

3. **Do not add any Bot Token Scopes** and do not add any `*:write` scope.
   The server enforces read-only behaviour in code anyway, but keeping the
   token itself least-privileged is the point.

## 3. Install and get the token

1. Still on **OAuth & Permissions**, click **Install to Workspace** and
   approve.
2. If your workspace shows the **User OAuth Token** (sometimes labelled
   *OAuth Access Token*) directly on the install/result page — copy it. It
   starts with `xoxp-`.
3. If instead you are redirected with a `code` parameter and no token is
   shown, exchange the code (needs the app's *Client ID* and *Client secret*
   from **Basic Information** → *App credentials*):

   ```bash
   curl -s https://slack.com/api/oauth.v2.access \
     --data-urlencode "client_id=$SLACK_CLIENT_ID" \
     --data-urlencode "client_secret=$SLACK_CLIENT_SECRET" \
     --data-urlencode "code=$CODE_FROM_REDIRECT"
   ```

   The response's `access_token` field is your `xoxp-` token.

## 4. Configure the server

Put the token where your MCP client reads it (recommended) or in a local
`.env`:

```bash
# MCP client config (OpenCode example) — see README.md
"environment": { "MDS_SLACK_TOKEN": "xoxp-..." }

# or, for local runs from the repo directory:
cp .env.example .env   # then fill in MDS_SLACK_TOKEN
```

## 5. Verify

Start the server once — it validates the token with `auth.test` at startup
and fails with a clear message if anything is wrong:

```bash
uv run mds-mcp-slack   # stays running (stdio server); Ctrl-C to stop
```

Then ask your agent to call `slack_whoami`: it reports your identity, the
granted scopes (verify they are exactly the read-only ones above), and the
enforcement guarantees.

## Troubleshooting

- **`invalid_auth` / `not_authed`** — wrong or revoked token; re-install the
  app and copy the token again.
- **`missing_scope`** — a scope is missing from step 2; add it and re-install
  the app (changes only apply after reinstalling).
- **`channel_not_found` / `not_in_channel`** — the user token only sees
  conversations you are a member of; DMs you never opened may need to be
  opened once in the Slack client.
- **Mentions show as raw `<@U...>` ids** — your workspace restricts the user
  directory (`users:read` unavailable); everything else still works.
- **Search returns nothing useful** — `search.messages` only covers content
  you can access, and Slack rate-limits it; retry slowly.
