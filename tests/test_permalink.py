"""Permalinks and timestamp helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from mds_mcp_slack.util.permalink import build_permalink, ts_age_human, ts_to_iso


def test_permalink_basic():
    assert (
        build_permalink("dev", "C1", "1700000000.000100")
        == "https://dev.slack.com/archives/C1/p1700000000000100"
    )


def test_permalink_thread():
    url = build_permalink("dev", "C1", "1700000000.000200", "1700000000.000100")
    assert url == "https://dev.slack.com/archives/C1/p1700000000000200?thread_ts=1700000000.000100&cid=C1"


def test_permalink_thread_same_as_message_has_no_query():
    url = build_permalink("dev", "C1", "1700000000.000100", "1700000000.000100")
    assert url == "https://dev.slack.com/archives/C1/p1700000000000100"


def test_ts_to_iso():
    assert ts_to_iso("1700000000.000100") == "2023-11-14T22:13:20.000100+00:00"


def test_ts_age_human():
    now = datetime(2024, 1, 8, 12, 0, tzinfo=timezone.utc)
    assert ts_age_human(str(now.timestamp()), now=now) == "just now"
    assert ts_age_human(str((now - timedelta(minutes=5)).timestamp()), now=now) == "5m ago"
    assert ts_age_human(str((now - timedelta(hours=3)).timestamp()), now=now) == "3h ago"
    assert ts_age_human(str((now - timedelta(days=2)).timestamp()), now=now) == "2d ago"
    assert ts_age_human(str((now - timedelta(days=61)).timestamp()), now=now) == "2mo ago"
