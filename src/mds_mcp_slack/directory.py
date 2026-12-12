"""User and channel directory: resolution with on-disk caching.

Keeps an in-memory view of workspace users and conversations so message text
can be rendered readably (@Name, #channel) and channels can be addressed by
name or id. Users come from ``users.list`` (cached 24h) with ``users.info``
fallback for unknown ids; channels from ``conversations.list`` (cached 1h).
"""

from __future__ import annotations

from .slack.client import SlackApiError, SlackClient
from .slack.types import channel_kind
from .state.store import CachedChannel, CachedUser, StateStore, to_cached_channel, to_cached_user


class ChannelNotFound(ValueError):
    pass


class Directory:
    def __init__(self, client: SlackClient, store: StateStore):
        self._client = client
        self._store = store
        self._users: dict[str, CachedUser] = {}
        self._channels: dict[str, CachedChannel] = {}
        self._channels_loaded = False

    # --- loading -------------------------------------------------------------

    async def ensure_loaded(self) -> None:
        """Load caches (best effort for users — some workspaces restrict the
        directory). Raises if the channel list cannot be fetched."""
        cached_users = self._store.get_users()
        if cached_users is not None:
            self._users = cached_users
        else:
            try:
                users = await self._fetch_all_users()
                self._users = {u.id: u for u in users}
                self._store.set_users(users)
            except SlackApiError:
                self._users = {}  # restricted directory: mentions stay as raw ids

        cached_channels = self._store.get_channels()
        if cached_channels is not None:
            self._channels = cached_channels
            self._channels_loaded = True
        else:
            await self.refresh_channels()

    async def refresh_channels(self) -> list[CachedChannel]:
        channels = await self._fetch_all_channels()
        self._channels = {c.id: c for c in channels}
        self._channels_loaded = True
        self._store.set_channels(channels)
        return channels

    async def _fetch_all_users(self) -> list[CachedUser]:
        users: list[CachedUser] = []
        cursor: str | None = None
        while True:
            params: dict[str, object] = {"limit": 200, "include_locale": False}
            if cursor:
                params["cursor"] = cursor
            data = await self._client.call("users.list", params)
            users.extend(to_cached_user(u) for u in data.get("members", []))
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or None
            if not cursor:
                break
        return users

    async def _fetch_all_channels(self) -> list[CachedChannel]:
        channels: list[CachedChannel] = []
        cursor: str | None = None
        while True:
            params: dict[str, object] = {
                "types": "public_channel,private_channel,im,mpim",
                "exclude_archived": True,
                "limit": 200,
            }
            if cursor:
                params["cursor"] = cursor
            data = await self._client.call("conversations.list", params)
            for raw in data.get("channels", []):
                channels.append(to_cached_channel(raw, channel_kind(raw)))  # type: ignore[arg-type]
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or None
            if not cursor:
                break
        return channels

    # --- lookups ---------------------------------------------------------------

    async def get_user(self, user_id: str) -> CachedUser | None:
        """Cached lookup with ``users.info`` fallback (result is cached)."""
        if user_id in self._users:
            return self._users[user_id]
        try:
            data = await self._client.call("users.info", {"user": user_id})
        except SlackApiError:
            return None
        user = to_cached_user(data.get("user", {}))  # type: ignore[arg-type]
        self._users[user.id] = user
        self._store.merge_users([user])
        return user

    def display_name(self, user_id: str | None) -> str | None:
        if not user_id:
            return None
        user = self._users.get(user_id)
        if not user:
            return None
        return user.display_name or user.real_name or user.name

    def channel_by_id(self, channel_id: str) -> CachedChannel | None:
        return self._channels.get(channel_id)

    def is_bot(self, user_id: str | None) -> bool:
        if not user_id:
            return False
        user = self._users.get(user_id)
        return bool(user and user.is_bot)

    def list_channels(self) -> list[CachedChannel]:
        return sorted(self._channels.values(), key=lambda c: (c.kind not in ("im", "mpim"), c.name or c.id))

    async def resolve_channel(self, name_or_id: str) -> CachedChannel:
        """Resolve a channel by id or name (with or without leading #)."""
        needle = name_or_id.strip().lstrip("#")
        channel = self._channels.get(needle)
        if channel:
            return channel
        matches = [c for c in self._channels.values() if (c.name or "").lower() == needle.lower()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ChannelNotFound(f"Channel name '{name_or_id}' is ambiguous — use the channel id instead.")
        # Not in cache (maybe created recently) — refresh once.
        await self.refresh_channels()
        channel = self._channels.get(needle)
        if channel:
            return channel
        matches = [c for c in self._channels.values() if (c.name or "").lower() == needle.lower()]
        if len(matches) == 1:
            return matches[0]
        raise ChannelNotFound(
            f"Channel '{name_or_id}' not found or not visible to this user. "
            "Use slack_list_channels to see what is available."
        )
