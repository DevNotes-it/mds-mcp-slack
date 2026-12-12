"""State store: watermarks (never backwards), persistence, caches."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from mds_mcp_slack.state.store import CachedUser, StateStore


def test_watermark_set_and_get(tmp_path):
    store = StateStore(tmp_path / "state.json")
    assert store.get_watermark("C1") is None
    store.set_watermark("C1", "1700000000.000100", kind="channel", name="general")
    assert store.get_watermark("C1") == "1700000000.000100"


def test_watermark_never_moves_backwards(tmp_path):
    store = StateStore(tmp_path / "state.json")
    store.set_watermark("C1", "1700000002.000100")
    store.set_watermark("C1", "1700000001.000100")
    assert store.get_watermark("C1") == "1700000002.000100"
    store.set_watermark("C1", "1700000003.000100", name="general")
    assert store.get_watermark("C1") == "1700000003.000100"


def test_reset_and_list(tmp_path):
    store = StateStore(tmp_path / "state.json")
    store.set_watermark("C1", "1700000000.000100", kind="im")
    store.set_watermark("C2", "1700000000.000200")
    listed = dict(store.list_watermarks())
    assert set(listed) == {"C1", "C2"}
    assert listed["C1"].kind == "im"
    assert store.reset_watermark("C1") is True
    assert store.reset_watermark("C1") is False
    assert store.get_watermark("C1") is None
    assert store.get_watermark("C2") is not None


def test_persistence_across_instances(tmp_path):
    path = tmp_path / "state.json"
    store = StateStore(path)
    store.set_identity({"id": "T1", "domain": "dev"}, {"id": "U1", "name": "me"})
    store.set_watermark("C1", "1700000000.000100")
    store.set_users([CachedUser(id="U1", name="me", display_name="Me")])

    reopened = StateStore(path)
    team, self_ = reopened.get_identity()
    assert team["domain"] == "dev"
    assert self_["id"] == "U1"
    assert reopened.get_watermark("C1") == "1700000000.000100"
    users = reopened.get_users()
    assert users is not None and users["U1"].display_name == "Me"


def test_corrupt_state_file_is_backed_up_and_replaced(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not json at all", encoding="utf-8")
    store = StateStore(path)
    assert store.get_watermark("C1") is None
    store.set_watermark("C1", "1700000000.000100")
    backups = [p for p in tmp_path.iterdir() if ".corrupt-" in p.name]
    assert len(backups) == 1


def test_users_cache_expires(tmp_path):
    path = tmp_path / "state.json"
    old = (datetime.now(tz=timezone.utc) - timedelta(hours=25)).isoformat()
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "watermarks": {},
                "users_cache": {"fetched_at": old, "users": {"U1": {"id": "U1", "name": "me"}}},
            }
        ),
        encoding="utf-8",
    )
    store = StateStore(path)
    assert store.get_users() is None


def test_merge_users_keeps_cache(tmp_path):
    store = StateStore(tmp_path / "state.json")
    store.set_users([CachedUser(id="U1", name="me")])
    store.merge_users([CachedUser(id="U2", name="alice")])
    users = store.get_users()
    assert users is not None
    assert set(users) == {"U1", "U2"}
