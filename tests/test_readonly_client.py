"""The read-only guarantee: allowlist enforcement, rate-limit retries, errors."""

from __future__ import annotations

import pytest

from conftest import MockSlack

from mds_mcp_slack.slack.client import MethodNotAllowedError, SlackApiError
from mds_mcp_slack.slack.methods import ALLOWED_METHODS

# Methods that could write to Slack, mark things read, or otherwise mutate
# state — every one of them must be refused before any network call.
WRITE_ATTEMPTS = [
    "chat.postMessage",
    "chat.update",
    "chat.delete",
    "chat.scheduleMessage",
    "conversations.mark",
    "users.markConversation",
    "reactions.add",
    "reactions.remove",
    "pins.add",
    "pins.remove",
    "files.upload",
    "bookmarks.add",
    "channels.setTopic",
    "channels.setPurpose",
    "views.publish",
    "admin.users.list",
    "apps.permissions.scopes.grant",
]


async def test_write_methods_refused_before_network():
    mock = MockSlack()
    client = mock.client()
    for method in WRITE_ATTEMPTS:
        with pytest.raises(MethodNotAllowedError):
            await client.call(method, {"channel": "C1", "text": "hello"})
    assert mock.calls == [], "refused methods must never reach the network"


async def test_every_allowlisted_method_accepted():
    mock = MockSlack()
    for method in ALLOWED_METHODS:
        mock.route(method, {"ok": True, "echo": method})
    client = mock.client()
    for method in ALLOWED_METHODS:
        data = await client.call(method, {})
        assert data["echo"] == method
    assert mock.methods_called() == set(ALLOWED_METHODS)


async def test_unknown_method_refused():
    mock = MockSlack()
    client = mock.client()
    with pytest.raises(MethodNotAllowedError):
        await client.call("conversations.setDescription", {})
    assert mock.calls == []


async def test_rate_limited_then_success():
    mock = MockSlack()
    mock.raw_responses(
        "conversations.history",
        [
            (200, {"ok": False, "error": "ratelimited"}, {"retry-after": "0"}),
            (200, {"ok": True, "messages": []}, None),
        ],
    )
    client = mock.client()
    data = await client.call("conversations.history", {"channel": "C1"})
    assert data["ok"] is True
    assert len(mock.calls) == 2


async def test_api_error_raised_with_code():
    mock = MockSlack()
    mock.route(
        "conversations.history",
        {"ok": False, "error": "channel_not_found", "messages": ["Invalid value"]},
    )
    client = mock.client()
    with pytest.raises(SlackApiError) as exc_info:
        await client.call("conversations.history", {"channel": "X"})
    assert exc_info.value.code == "channel_not_found"
    assert "channel_not_found" in str(exc_info.value)
