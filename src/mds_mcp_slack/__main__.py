"""Entry point: ``mds-mcp-slack`` console script / ``python -m mds_mcp_slack``.

Fails fast on missing/invalid configuration, verifies the token with
auth.test, loads the directory caches, then serves over stdio.
All diagnostics go to stderr — stdout is the MCP protocol channel.
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from .app import App
from .config import ConfigError, Settings, has_write_scope
from .directory import Directory
from .server import build_server
from .slack.client import SlackApiError, SlackClient
from .state.store import StateStore


def main() -> None:
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        _fail(str(exc))
        return
    try:
        asyncio.run(_run(settings))
    except KeyboardInterrupt:
        pass


def _fail(message: str) -> None:
    print(f"mds-mcp-slack: {message}", file=sys.stderr)
    raise SystemExit(1)


async def _run(settings: Settings) -> None:
    client = SlackClient(settings.token)
    try:
        auth = await client.call("auth.test", {})
    except SlackApiError as exc:
        await client.aclose()
        _fail(f"Slack rejected the token: {exc}. Check MDS_SLACK_TOKEN (see docs/slack-setup.md).")
        return
    except (httpx.HTTPError, OSError) as exc:
        await client.aclose()
        _fail(f"Cannot reach the Slack API: {exc}")
        return

    store = StateStore(settings.state_path)
    store.set_identity(
        {
            "id": str(auth.get("team_id", "")),
            "domain": str(auth.get("team_domain", "")),
            "name": str(auth.get("team", "")),
        },
        {"id": str(auth.get("user_id", "")), "name": str(auth.get("user", ""))},
    )

    directory = Directory(client, store)
    try:
        await directory.ensure_loaded()
    except (SlackApiError, httpx.HTTPError) as exc:
        await client.aclose()
        _fail(f"Could not load the workspace directory (channels/users): {exc}")
        return

    granted: tuple[str, ...] | None = None
    try:
        scopes_data = await client.call("apps.permissions.scopes.list", {})
        granted = tuple(str(scope) for scope in scopes_data.get("scopes") or ())
    except SlackApiError:
        granted = None  # optional introspection; not fatal

    if granted and has_write_scope(list(granted)):
        print(
            "mds-mcp-slack: warning — the token has write scopes granted. The server "
            "still refuses every non-allowlisted method, but consider revoking them "
            "for least privilege.",
            file=sys.stderr,
        )

    app = App(
        settings=settings,
        client=client,
        store=store,
        directory=directory,
        self_id=str(auth.get("user_id", "")),
        self_name=str(auth.get("user", "")),
        team_id=str(auth.get("team_id", "")),
        team_name=str(auth.get("team", "")),
        team_domain=str(auth.get("team_domain", "")),
        granted_scopes=granted,
    )

    server = build_server(app)
    try:
        await server.run_stdio_async()
    finally:
        await client.aclose()


if __name__ == "__main__":
    main()
