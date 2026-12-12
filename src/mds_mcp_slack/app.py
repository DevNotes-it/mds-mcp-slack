"""Application context shared by all tools: settings, Slack client, state,
directory, and the authenticated identity (from ``auth.test`` at startup)."""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .directory import Directory
from .slack.client import SlackClient
from .state.store import StateStore
from .util.permalink import build_permalink
from .util.text import format_text


@dataclass
class App:
    settings: Settings
    client: SlackClient
    store: StateStore
    directory: Directory
    self_id: str
    self_name: str
    team_id: str
    team_name: str
    team_domain: str
    granted_scopes: tuple[str, ...] | None = None

    @property
    def is_bot_token(self) -> bool:
        return self.settings.token.startswith("xoxb")

    def permalink(self, channel_id: str, ts: str, thread_ts: str | None = None) -> str:
        return build_permalink(self.team_domain, channel_id, ts, thread_ts)

    def format(self, text: str | None) -> str:
        return format_text(text, user=self.display_name, channel=self._channel_name)

    def display_name(self, user_id: str | None) -> str | None:
        return self.directory.display_name(user_id)

    def _channel_name(self, channel_id: str) -> str | None:
        channel = self.directory.channel_by_id(channel_id)
        return channel.name if channel else None

    def author_of(self, message: dict) -> dict:
        user_id = message.get("user")
        return {
            "id": user_id,
            "name": self.display_name(user_id) or message.get("username"),
            "is_bot": bool(message.get("bot_id")) or self.directory.is_bot(user_id),
        }

