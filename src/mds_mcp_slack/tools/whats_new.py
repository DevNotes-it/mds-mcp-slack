"""slack_whats_new — the triage entry point.

Finds everything new since the last check (per-conversation watermarks stored
locally), ranks it by "does this need the user", and returns permalinks.

Two guarantees that matter here:

- Reading never marks anything as read. Watermarks are local bookkeeping only;
  the Slack client's unread state is untouched (mark methods are not on the
  allowlist at all).
- "New" is defined against our watermark, because Slack exposes no unread
  state to apps. First run looks back ``initial_lookback_hours``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ..app import App
from ..directory import ChannelNotFound
from ..slack.client import SlackApiError
from ..slack.types import is_dm_kind
from ..triage.priority import PriorityInput, score_message
from ..util.permalink import ts_age_human, ts_to_iso
from ..util.text import extract_urls, mentions_broadcast, mentions_user
from ..util.timeutil import epoch_str, now_utc, parse_ts_or_iso, ts_to_dt
from .common import as_tool_error, serialize_channel, thread_permalink, truncate

# Also scan thread roots up to this old, so new replies in active-but-older
# threads are caught. Replies in threads whose root is older than this window
# are not detected (v1 limitation — per-thread watermarks would fix it).
THREAD_ROOT_SCAN_HOURS = 72
MAX_THREADS_PER_RUN = 40


async def run_whats_new(app: App, *, limit: int = 20, dry_run: bool = False, since: str | None = None) -> dict[str, Any]:
    notes: list[str] = []
    now = now_utc()

    channels = app.directory.list_channels()
    if app.settings.watch:
        watched_ids: set[str] = set()
        for needle in app.settings.watch:
            try:
                watched_ids.add((await app.directory.resolve_channel(needle)).id)
            except ChannelNotFound:
                notes.append(f"MDS_SLACK_WATCH entry '{needle}' not found or not visible — skipped.")
        channels = [c for c in channels if c.id in watched_ids]

    # DMs first, then channels; bound the API cost per run.
    channels.sort(key=lambda c: (0 if is_dm_kind(c.kind) else 1, c.name or c.id))
    if len(channels) > app.settings.max_channels:
        notes.append(
            f"Scanned first {app.settings.max_channels} of {len(channels)} channels "
            "(raise MDS_SLACK_MAX_CHANNELS or narrow MDS_SLACK_WATCH for full coverage)."
        )
        channels = channels[: app.settings.max_channels]

    explicit_since = parse_ts_or_iso(since) if since else None

    items: list[dict[str, Any]] = []
    scanned = 0
    channels_with_new = 0
    threads_fetched = 0

    for ch in channels:
        scanned += 1
        watermark = app.store.get_watermark(ch.id)
        if explicit_since is not None:
            since_dt = explicit_since
        elif watermark:
            since_dt = ts_to_dt(watermark)
        else:
            since_dt = now - timedelta(hours=app.settings.initial_lookback_hours)
        since_f = since_dt.timestamp()
        since_ts = epoch_str(since_dt)

        # Widen the window so active older threads are still caught.
        window_start = min(since_dt, now - timedelta(hours=THREAD_ROOT_SCAN_HOURS))

        try:
            history = await app.client.call(
                "conversations.history",
                {"channel": ch.id, "oldest": epoch_str(window_start), "limit": app.settings.page_size},
            )
        except SlackApiError as exc:
            notes.append(f"#{ch.name or ch.id}: {exc.code}")
            continue
        roots = [m for m in history.get("messages", []) if not m.get("subtype")]

        channel_max = since_f
        channel_new = 0

        for root in roots:
            root_ts = root.get("ts", "")
            root_ts_f = float(root_ts or 0)
            channel_max = max(channel_max, root_ts_f)

            is_new_root = root_ts_f > since_f
            reply_count = root.get("reply_count") or 0
            latest_reply_f = float(root["latest_reply"]) if root.get("latest_reply") else root_ts_f
            thread_active = reply_count > 0 and latest_reply_f > since_f
            if not (is_new_root or thread_active):
                continue

            thread_ts = root.get("thread_ts") or root_ts
            new_replies: list[dict[str, Any]] = []
            if reply_count > 0 and thread_active:
                if threads_fetched >= MAX_THREADS_PER_RUN:
                    notes.append("Thread-reply fetch cap reached; some threads listed without their new replies.")
                else:
                    threads_fetched += 1
                    try:
                        replies_data = await app.client.call(
                            "conversations.replies",
                            {"channel": ch.id, "ts": thread_ts, "oldest": since_ts, "limit": 100},
                        )
                        new_replies = [
                            m
                            for m in replies_data.get("messages", [])
                            if not m.get("subtype")
                            and float(m.get("ts") or 0) > since_f
                            and m.get("ts") != root_ts
                        ]
                        for m in new_replies:
                            channel_max = max(channel_max, float(m.get("ts") or 0))
                    except SlackApiError as exc:
                        notes.append(f"Thread in #{ch.name or ch.id}: {exc.code}")

            if is_new_root and new_replies:
                kind = "thread"
            elif is_new_root:
                kind = "message"
            else:
                kind = "thread_reply"

            last_msg = new_replies[-1] if new_replies else root
            all_msgs = [root, *new_replies]
            deciding_text = app.format(last_msg.get("text"))
            item_mentions_user = any(mentions_user(m.get("text"), app.self_id) for m in all_msgs)
            priority = score_message(
                PriorityInput(
                    channel_kind=ch.kind,
                    mentions_user=item_mentions_user,
                    mentions_broadcast=any(mentions_broadcast(m.get("text")) for m in all_msgs),
                    user_is_thread_parent=root.get("user") == app.self_id,
                    user_replied_in_thread=any(m.get("user") == app.self_id for m in all_msgs),
                    last_message_from_other=last_msg.get("user") != app.self_id,
                    text=deciding_text,
                    age_hours=max(0.0, (now - ts_to_dt(last_msg.get("ts") or epoch_str(now))).total_seconds() / 3600),
                )
            )

            item: dict[str, Any] = {
                "id": f"{ch.id}:{thread_ts if kind != 'message' else root_ts}",
                "kind": kind,
                "channel": serialize_channel(app, ch),
                "permalink": (
                    thread_permalink(app, ch.id, thread_ts)
                    if kind != "message"
                    else app.permalink(ch.id, root_ts)
                ),
                "author": app.author_of(root),
                "ts": last_msg.get("ts"),
                "date_iso": ts_to_iso(last_msg.get("ts") or ""),
                "age": ts_age_human(last_msg.get("ts") or ""),
                "text": truncate(deciding_text),
                "thread": None,
                "mentions_user": item_mentions_user,
                "urls": extract_urls(" ".join(m.get("text") or "" for m in all_msgs)),
                "priority": {
                    "score": priority.score,
                    "needs_reply": priority.needs_reply,
                    "why": priority.why,
                    "signals": priority.signals,
                },
            }
            if kind != "message":
                item["thread"] = {
                    "thread_ts": thread_ts,
                    "permalink": thread_permalink(app, ch.id, thread_ts),
                    "reply_count": reply_count,
                    "new_reply_count": len(new_replies),
                    "root_text": truncate(app.format(root.get("text"))),
                    "latest_replies": [
                        {
                            "author": app.author_of(m),
                            "ts": m.get("ts"),
                            "text": truncate(app.format(m.get("text")), 300),
                        }
                        for m in new_replies[-3:]
                    ],
                }
            items.append(item)
            channel_new += 1

        if channel_new:
            channels_with_new += 1
        if not dry_run and explicit_since is None and channel_max > since_f:
            app.store.set_watermark(
                ch.id,
                epoch_str(ts_to_dt(f"{channel_max:.6f}")),
                kind=ch.kind,
                name=ch.name,
            )

    items.sort(key=lambda it: (-it["priority"]["score"], -float(it.get("ts") or 0)))
    totals = {
        "items": len(items),
        "needs_reply": sum(1 for it in items if it["priority"]["needs_reply"]),
        "plain_messages": sum(1 for it in items if it["kind"] == "message"),
        "threads": sum(1 for it in items if it["kind"] != "message"),
    }
    shown = items[:limit]
    if len(items) > limit:
        notes.append(
            f"Showing top {limit} of {len(items)} items by priority — re-run with a higher limit or narrow the scope."
        )

    return {
        "generated_at": now.isoformat(),
        "mode": "dry_run" if dry_run else ("explicit_since" if explicit_since else "watermark"),
        "channels_scanned": scanned,
        "channels_with_new": channels_with_new,
        "totals": totals,
        "watermarks_advanced": not dry_run and explicit_since is None,
        "items": shown,
        "notes": notes,
    }


def register(server: MCPServer, app: App) -> None:
    @server.tool(
        name="slack_whats_new",
        title="Slack: what's new (triage)",
        description=(
            "Triage entry point: lists messages and threads that are new since the "
            "last check (DMs and group DMs first), ranked by how much they need the "
            "user. Each item has a priority score, reasons, a permalink, and thread "
            "context. Nothing is marked as read. Call this first, then "
            "slack_read_thread for the items worth a closer look."
        ),
    )
    @as_tool_error
    async def slack_whats_new(
        limit: Annotated[int, Field(description="Max items to return (1-50, default 20).", ge=1, le=50)] = 20,
        dry_run: Annotated[bool, Field(description="Do not advance watermarks (preview only).")] = False,
        since: Annotated[
            str | None,
            Field(
                description=(
                    "Override the 'new since' point (ISO-8601 or Slack ts). "
                    "Watermarks are NOT advanced when set."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        return await run_whats_new(app, limit=limit, dry_run=dry_run, since=since)
