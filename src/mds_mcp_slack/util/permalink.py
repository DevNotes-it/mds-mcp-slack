"""Permalink construction and Slack timestamp helpers."""

from __future__ import annotations

from datetime import datetime, timezone


def build_permalink(team_domain: str, channel_id: str, ts: str, thread_ts: str | None = None) -> str:
    """Canonical Slack permalink for a message.

    Format: ``https://{team_domain}.slack.com/archives/{channel_id}/p{ts_without_dot}``;
    thread replies append ``?thread_ts={thread_ts}&cid={channel_id}``.
    Built locally from the ts — no extra API call or scope needed.
    """
    base = f"https://{team_domain}.slack.com/archives/{channel_id}/p{ts.replace('.', '')}"
    if thread_ts and thread_ts != ts:
        return f"{base}?thread_ts={thread_ts}&cid={channel_id}"
    return base


def ts_to_iso(ts: str) -> str:
    """Slack ts (epoch float as string) → ISO-8601 UTC."""
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()


def ts_age_human(ts: str, now: datetime | None = None) -> str:
    """Human-friendly relative age, e.g. ``3h ago``, ``2d ago``."""
    now = now or datetime.now(tz=timezone.utc)
    diff_s = max(0.0, now.timestamp() - float(ts))
    minutes = int(diff_s // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h ago"
    days = hours // 24
    if days < 30:
        return f"{days}d ago"
    return f"{days // 30}mo ago"
