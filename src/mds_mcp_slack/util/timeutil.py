"""Slack timestamp / ISO-8601 conversion helpers."""

from __future__ import annotations

from datetime import datetime, timezone


def parse_ts_or_iso(value: str) -> datetime:
    """Accept a Slack ts ('1700000000.000100') or ISO-8601 date/datetime.

    Naive ISO values are interpreted as UTC. Returns an aware datetime.
    """
    value = value.strip()
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Cannot parse time '{value}' — use ISO-8601 (e.g. 2026-12-01) or a Slack ts.") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def epoch_str(dt: datetime) -> str:
    """Datetime → Slack ts string."""
    return f"{dt.timestamp():.6f}"


def now_utc() -> datetime:
    return datetime.now(tz=timezone.utc)


def ts_to_dt(ts: str) -> datetime:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc)
