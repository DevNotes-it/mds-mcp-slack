"""End-to-end test of the triage flow (run_whats_new) against a mocked Slack.

Scenario:
- #general (C_gen, no watermark → first run looks back 24h):
    M1  1h ago,  new standalone message from Alice
    M2  48h ago, thread root started by the user, 2 replies — the newest 2h ago
    M3  100h ago, outside the scan window → must be ignored
- DM with Alice (D_alice, watermark 6h ago):
    M4  3h ago,  "@me are you around to review this PR?"
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from conftest import MockSlack

from mds_mcp_slack.app import App
from mds_mcp_slack.config import Settings
from mds_mcp_slack.directory import Directory
from mds_mcp_slack.slack.methods import ALLOWED_METHODS
from mds_mcp_slack.state.store import StateStore
from mds_mcp_slack.tools.whats_new import run_whats_new

NOW = time.time()


def ts(hours_ago: float) -> str:
    return f"{NOW - hours_ago * 3600:.6f}"


TS_M1 = ts(1)
TS_M2 = ts(48)
TS_M3 = ts(100)
TS_M4 = ts(3)
TS_R1 = ts(3)
TS_R2 = ts(2)
TS_DWM = ts(6)

M1 = {"ts": TS_M1, "user": "U_other", "text": "standalone new message about the deploy"}
M2 = {
    "ts": TS_M2,
    "user": "U_me",
    "text": "old root I started",
    "reply_count": 2,
    "latest_reply": TS_R2,
    "reply_users_count": 1,
}
M3 = {"ts": TS_M3, "user": "U_other", "text": "very old message"}
M4 = {"ts": TS_M4, "user": "U_other", "text": "<@U_me> are you around to review this PR?"}

R1 = {"ts": TS_R1, "user": "U_other", "text": "any update? need your approval"}
R2 = {"ts": TS_R2, "user": "U_other", "text": "<@U_me> can you take a look?"}

MESSAGES_BY_CHANNEL = {"C_gen": [M1, M2, M3], "D_alice": [M4]}
REPLIES_M2 = [{"ts": TS_M2, "user": "U_me", "text": "old root I started"}, R1, R2]

USERS = [
    {"id": "U_me", "name": "me", "real_name": "Dariusz", "profile": {"display_name": "Dariusz"}},
    {"id": "U_other", "name": "alice", "real_name": "Alice", "profile": {"display_name": "Alice"}},
]
CHANNELS = [
    {"id": "C_gen", "name": "general", "is_channel": True},
    {"id": "D_alice", "is_im": True, "user": "U_other"},
]


def build_mock() -> MockSlack:
    mock = MockSlack()
    mock.route("users.list", {"ok": True, "members": USERS})
    mock.route("conversations.list", {"ok": True, "channels": CHANNELS})

    def history(params: dict[str, Any]) -> dict[str, Any]:
        channel = params["channel"]
        oldest = float(params.get("oldest", 0))
        messages = [m for m in MESSAGES_BY_CHANNEL.get(channel, []) if float(m["ts"]) >= oldest]
        return {"ok": True, "messages": messages, "has_more": False}

    def replies(params: dict[str, Any]) -> dict[str, Any]:
        if params.get("ts") == TS_M2:
            oldest = float(params.get("oldest", 0))
            messages = [m for m in REPLIES_M2 if float(m["ts"]) >= oldest]
            return {"ok": True, "messages": messages, "has_more": False}
        return {"ok": True, "messages": [], "has_more": False}

    mock.route("conversations.history", history)
    mock.route("conversations.replies", replies)
    return mock


async def make_app(tmp_path: Path, mock: MockSlack, **settings_overrides: Any) -> App:
    params: dict[str, Any] = {
        "token": "xoxp-test-token",
        "home": tmp_path,
        "initial_lookback_hours": 24,
        "max_channels": 60,
    }
    params.update(settings_overrides)
    settings = Settings(**params)
    store = StateStore(tmp_path / "state.json")
    client = mock.client()
    directory = Directory(client, store)
    await directory.ensure_loaded()
    store.set_watermark("D_alice", TS_DWM)
    return App(
        settings=settings,
        client=client,
        store=store,
        directory=directory,
        self_id="U_me",
        self_name="Dariusz",
        team_id="T1",
        team_name="Test workspace",
        team_domain="test",
        granted_scopes=None,
    )


async def test_triage_items(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock)
    result = await run_whats_new(app)

    assert result["totals"]["items"] == 3
    assert result["totals"]["needs_reply"] == 2
    assert result["channels_scanned"] == 2
    assert result["channels_with_new"] == 2

    by_id = {item["id"]: item for item in result["items"]}

    # DM with a direct @mention → top priority, message kind.
    dm = by_id[f"D_alice:{TS_M4}"]
    assert dm["kind"] == "message"
    assert dm["mentions_user"] is True
    assert dm["priority"]["needs_reply"] is True
    assert dm["priority"]["score"] == 100
    assert dm["author"]["name"] == "Alice"
    assert dm["permalink"] == f"https://test.slack.com/archives/D_alice/p{TS_M4.replace('.', '')}"
    assert any("mentioned directly" in why for why in dm["priority"]["why"])

    # Old thread root with new replies → thread_reply kind with thread context.
    thread = by_id[f"C_gen:{TS_M2}"]
    assert thread["kind"] == "thread_reply"
    assert thread["thread"] is not None
    assert thread["thread"]["new_reply_count"] == 2
    assert thread["thread"]["root_text"].startswith("old root I started")
    assert len(thread["thread"]["latest_replies"]) == 2
    assert f"thread_ts={TS_M2}" in thread["permalink"]
    assert thread["priority"]["needs_reply"] is True

    # Plain new message, no signals → low priority, not flagged.
    plain = by_id[f"C_gen:{TS_M1}"]
    assert plain["kind"] == "message"
    assert plain["priority"]["needs_reply"] is False
    assert plain["priority"]["score"] < 40

    # Ranking: needs-reply items come first.
    assert result["items"][0]["priority"]["score"] >= result["items"][-1]["priority"]["score"]

    # Only read-only methods were ever called.
    assert mock.methods_called() <= set(ALLOWED_METHODS)
    assert {"conversations.history", "conversations.replies", "users.list", "conversations.list"} <= mock.methods_called()


async def test_watermarks_advance_to_latest_seen(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock)
    await run_whats_new(app)

    # C_gen: newest thing seen is M1 (1h ago). D_alice: M4 (3h ago).
    assert app.store.get_watermark("C_gen") == TS_M1
    assert app.store.get_watermark("D_alice") == TS_M4


async def test_dry_run_does_not_advance(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock)
    result = await run_whats_new(app, dry_run=True)

    assert result["mode"] == "dry_run"
    assert result["watermarks_advanced"] is False
    assert result["totals"]["items"] == 3  # same data, just not committed
    assert app.store.get_watermark("C_gen") is None
    assert app.store.get_watermark("D_alice") == TS_DWM


async def test_explicit_since_does_not_advance(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock)
    since = datetime.fromtimestamp(NOW - 5400, tz=timezone.utc).isoformat()  # 90 min ago
    result = await run_whats_new(app, since=since)

    assert result["mode"] == "explicit_since"
    assert result["watermarks_advanced"] is False
    # Only M1 (60 min ago) is newer than 90 min ago; M4 and the thread are older.
    assert result["totals"]["items"] == 1
    assert result["items"][0]["id"] == f"C_gen:{TS_M1}"
    assert app.store.get_watermark("C_gen") is None
    assert app.store.get_watermark("D_alice") == TS_DWM


async def test_watch_filter_limits_scope(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock, watch=("general",))
    result = await run_whats_new(app)

    assert result["channels_scanned"] == 1
    assert all(item["channel"]["id"] == "C_gen" for item in result["items"])
    assert result["totals"]["items"] == 2  # M1 + the M2 thread


async def test_unknown_watch_entry_is_noted(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock, watch=("nonexistent",))
    result = await run_whats_new(app)

    assert result["channels_scanned"] == 0
    assert result["totals"]["items"] == 0
    assert any("nonexistent" in note for note in result["notes"])


async def test_max_channels_cap(tmp_path):
    mock = build_mock()
    app = await make_app(tmp_path, mock, max_channels=1)
    result = await run_whats_new(app)

    assert result["channels_scanned"] == 1
    assert any("MDS_SLACK_MAX_CHANNELS" in note for note in result["notes"])
    # DMs are scanned first.
    assert all(item["channel"]["kind"] in ("im", "mpim") for item in result["items"])
