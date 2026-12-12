"""Local JSON state: per-conversation watermarks (what "new" means for
``slack_whats_new``) plus user/channel directory caches.

Watermarks are purely local bookkeeping — advancing them NEVER touches
Slack-side read state, so conversations stay unread in the Slack client.
The server never calls ``conversations.mark`` / ``users.markConversation``
(they are not on the method allowlist).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..slack.types import ChannelKind

STATE_VERSION = 1
USERS_CACHE_TTL = timedelta(hours=24)
CHANNELS_CACHE_TTL = timedelta(hours=1)


@dataclass
class WatermarkEntry:
    ts: str
    updated_at: str
    kind: ChannelKind | None = None
    name: str | None = None


@dataclass
class CachedUser:
    id: str
    name: str | None = None
    real_name: str | None = None
    display_name: str | None = None
    is_bot: bool = False


@dataclass
class CachedChannel:
    id: str
    name: str | None = None
    kind: ChannelKind = "channel"
    is_private: bool = False
    user_id: str | None = None  # for DM channels: the other participant


@dataclass
class StateFile:
    version: int = STATE_VERSION
    team: dict[str, str] = field(default_factory=dict)
    self: dict[str, str] = field(default_factory=dict)
    watermarks: dict[str, WatermarkEntry] = field(default_factory=dict)
    users_cache: dict[str, Any] | None = None  # {fetched_at, users: {...}}
    channels_cache: dict[str, Any] | None = None  # {fetched_at, channels: {...}}


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


class StateStore:
    """Reads/writes the state file atomically (tmp + rename)."""

    def __init__(self, path: Path):
        self.path = path
        self._state: StateFile | None = None

    # --- persistence --------------------------------------------------------

    def _load(self) -> StateFile:
        if self._state is not None:
            return self._state
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if raw.get("version") == STATE_VERSION:
                    state = StateFile(**{k: v for k, v in raw.items() if k != "watermarks"})
                    state.watermarks = {
                        cid: WatermarkEntry(**entry) for cid, entry in raw.get("watermarks", {}).items()
                    }
                    self._state = state
                    return state
            except (json.JSONDecodeError, TypeError, ValueError):
                # Corrupt state → keep a backup and start fresh.
                try:
                    self.path.rename(self.path.with_suffix(f".corrupt-{os.getpid()}.json"))
                except OSError:
                    pass
        self._state = StateFile()
        return self._state

    def _save(self) -> None:
        if self._state is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self._state)
        tmp = self.path.with_suffix(f".tmp-{os.getpid()}.json")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    # --- identity -----------------------------------------------------------

    def set_identity(self, team: dict[str, str], self_: dict[str, str]) -> None:
        state = self._load()
        state.team = team
        state.self = self_
        self._save()

    def get_identity(self) -> tuple[dict[str, str], dict[str, str]]:
        state = self._load()
        return state.team, state.self

    # --- watermarks ---------------------------------------------------------

    def get_watermark(self, channel_id: str) -> str | None:
        entry = self._load().watermarks.get(channel_id)
        return entry.ts if entry else None

    def set_watermark(self, channel_id: str, ts: str, *, kind: ChannelKind | None = None, name: str | None = None) -> None:
        state = self._load()
        existing = state.watermarks.get(channel_id)
        if existing is not None:
            if float(existing.ts) >= float(ts):
                # Never move a watermark backwards.
                if kind or name:
                    existing.kind = kind or existing.kind
                    existing.name = name or existing.name
                    self._save()
                return
            state.watermarks[channel_id] = WatermarkEntry(
                ts=ts, updated_at=_now_iso(), kind=kind or existing.kind, name=name or existing.name
            )
        else:
            state.watermarks[channel_id] = WatermarkEntry(ts=ts, updated_at=_now_iso(), kind=kind, name=name)
        self._save()

    def reset_watermark(self, channel_id: str) -> bool:
        state = self._load()
        if channel_id not in state.watermarks:
            return False
        del state.watermarks[channel_id]
        self._save()
        return True

    def list_watermarks(self) -> list[tuple[str, WatermarkEntry]]:
        return sorted(self._load().watermarks.items())

    # --- directory caches ---------------------------------------------------

    def get_users(self) -> dict[str, CachedUser] | None:
        state = self._load()
        cache = state.users_cache
        if not cache:
            return None
        fetched_at = _parse_iso(cache["fetched_at"])
        if datetime.now(tz=timezone.utc) - fetched_at > USERS_CACHE_TTL:
            return None
        return {uid: CachedUser(**user) for uid, user in cache.get("users", {}).items()}

    def set_users(self, users: list[CachedUser]) -> None:
        state = self._load()
        state.users_cache = {
            "fetched_at": _now_iso(),
            "users": {user.id: asdict(user) for user in users},
        }
        self._save()

    def merge_users(self, users: list[CachedUser]) -> None:
        state = self._load()
        if state.users_cache is None:
            state.users_cache = {"fetched_at": _now_iso(), "users": {}}
        for user in users:
            state.users_cache["users"][user.id] = asdict(user)
        self._save()

    def get_channels(self) -> dict[str, CachedChannel] | None:
        state = self._load()
        cache = state.channels_cache
        if not cache:
            return None
        fetched_at = _parse_iso(cache["fetched_at"])
        if datetime.now(tz=timezone.utc) - fetched_at > CHANNELS_CACHE_TTL:
            return None
        return {cid: CachedChannel(**channel) for cid, channel in cache.get("channels", {}).items()}

    def set_channels(self, channels: list[CachedChannel]) -> None:
        state = self._load()
        state.channels_cache = {
            "fetched_at": _now_iso(),
            "channels": {channel.id: asdict(channel) for channel in channels},
        }
        self._save()


def to_cached_user(user: dict[str, Any]) -> CachedUser:
    """Map a raw Slack user object to the cached shape."""
    profile = user.get("profile") or {}
    return CachedUser(
        id=user.get("id", ""),
        name=user.get("name"),
        real_name=user.get("real_name"),
        display_name=profile.get("display_name") or profile.get("real_name") or user.get("real_name"),
        is_bot=bool(user.get("is_bot")),
    )


def to_cached_channel(channel: dict[str, Any], kind: ChannelKind) -> CachedChannel:
    """Map a raw Slack channel object to the cached shape."""
    return CachedChannel(
        id=channel.get("id", ""),
        name=channel.get("name"),
        kind=kind,
        is_private=bool(channel.get("is_private")),
        user_id=channel.get("user") if kind == "im" else None,
    )

