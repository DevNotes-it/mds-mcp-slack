"""The COMPLETE set of Slack Web API methods this server may ever call.

This allowlist is the read-only guarantee: ``SlackClient.call`` refuses every
method not listed here, before any network request is made. The guarantee does
not depend on which scopes the token happens to have — even if the token were
granted write scopes, this server would never use them.

Deliberately excluded (and why):

- ``chat.postMessage`` / ``chat.update`` / ``chat.delete`` → nothing is ever
  written to Slack.
- ``reactions.*`` / ``pins.*`` / ``bookmarks.*`` / ``channels.set*`` → no
  mutations of any kind.
- ``conversations.mark`` / ``users.markConversation`` → would mark messages as
  read; unread state must stay untouched.
- ``admin.*`` and write variants of ``apps.permissions.*`` → no administration.
"""

from __future__ import annotations

ALLOWED_METHODS: tuple[str, ...] = (
    "auth.test",
    "apps.permissions.scopes.list",
    "conversations.list",
    "conversations.info",
    "conversations.history",
    "conversations.replies",
    "users.list",
    "users.info",
    "search.messages",
)


def is_allowed_method(method: str) -> bool:
    return method in ALLOWED_METHODS
