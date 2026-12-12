"""Config helpers: write-scope detection."""

from __future__ import annotations

from mds_mcp_slack.config import has_write_scope

READ_ONLY = [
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
]


def test_read_only_scopes_pass():
    assert has_write_scope(READ_ONLY) is False
    assert has_write_scope([]) is False


def test_write_scopes_detected():
    assert has_write_scope(["chat:write"]) is True
    assert has_write_scope(["chat:write:user"]) is True
    assert has_write_scope(["chat:write.public"]) is True
    assert has_write_scope(["files:write:user"]) is True
    assert has_write_scope(["reactions:write"]) is True
    assert has_write_scope(["channels:manage"]) is True
    assert has_write_scope(["admin.user:read"]) is True
    assert has_write_scope(["search:read", "chat:write:user"]) is True
