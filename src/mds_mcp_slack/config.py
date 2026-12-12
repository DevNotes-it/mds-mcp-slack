"""Configuration for mds-mcp-slack.

Settings come from environment variables (a local ``.env`` is loaded if
present). Everything here is read-only by design: the server only ever calls
read-only Slack Web API methods (enforced by an allowlist in
``slack/methods.py``) and never marks conversations as read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Read-only Slack user-token scopes. These are the least-privileged scopes
# that cover reading channels, threads, DMs and search. They intentionally
# exclude every write scope (chat:write, reactions:write, files:write, ...)
# and there is deliberately no scope that can mark conversations as read
# beyond what is needed — see docs/slack-setup.md.
DEFAULT_SCOPES: tuple[str, ...] = (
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
)

# Scopes that would allow writing or mutating state. Present only as a
# warning: the server refuses all non-allowlisted methods regardless.
WRITE_SCOPES: tuple[str, ...] = (
    "chat:write",
    "chat:write.public",
    "chat:write.customize",
    "reactions:write",
    "pins:write",
    "files:write",
    "admin",
)


def has_write_scope(scopes: tuple[str, ...] | list[str]) -> bool:
    """True when any granted scope looks like it could write/mutate.

    Handles Slack's segmented scopes (``chat:write:user``, ``files:write:user``,
    ``admin.user:read``, …): any ``write``/``manage`` segment or an ``admin``
    prefix counts.
    """
    for scope in scopes:
        if scope in WRITE_SCOPES:
            return True
        if scope.startswith("admin"):
            return True
        if any(segment in ("write", "manage") for segment in scope.split(":")):
            return True
    return False


def _load_dotenv() -> None:
    """Best-effort load of a local ``.env`` into ``os.environ`` (no override)."""
    try:
        from dotenv import load_dotenv

        load_dotenv(override=False)
    except Exception:  # pragma: no cover - dotenv is optional
        path = Path.cwd() / ".env"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())


def _default_home() -> Path:
    return Path(
        os.environ.get("MDS_MCP_SLACK_HOME")
        or Path.home() / ".config" / "mds-mcp-slack"
    )


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings."""

    token: str
    home: Path = field(default_factory=_default_home)
    watch: tuple[str, ...] = ()
    initial_lookback_hours: int = 168
    max_channels: int = 60
    page_size: int = 200

    @property
    def state_path(self) -> Path:
        return self.home / "state.json"

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv()

        token = os.environ.get("MDS_SLACK_TOKEN", "").strip()
        if not token or token.startswith("xoxp-your"):
            raise ConfigError(
                "MDS_SLACK_TOKEN is not set. Copy .env.example to .env and fill in "
                "a Slack USER token (xoxp-...) with read-only scopes "
                "(see docs/slack-setup.md)."
            )

        watch_raw = os.environ.get("MDS_SLACK_WATCH", "").strip()
        watch = tuple(part.strip() for part in watch_raw.split(",") if part.strip()) if watch_raw else ()

        return cls(
            token=token,
            home=_default_home(),
            watch=watch,
            initial_lookback_hours=int(os.environ.get("MDS_SLACK_INITIAL_LOOKBACK_HOURS", "168")),
            max_channels=int(os.environ.get("MDS_SLACK_MAX_CHANNELS", "60")),
            page_size=int(os.environ.get("MDS_SLACK_PAGE_SIZE", "200")),
        )


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""
