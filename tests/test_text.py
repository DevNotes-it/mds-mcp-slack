"""Text handling: mention resolution, URL extraction, broadcast detection."""

from __future__ import annotations

from mds_mcp_slack.util.text import extract_urls, format_text, mentions_broadcast, mentions_user

_USERS = {"U1": "Alice", "U2": "Bob"}
_CHANNELS = {"C1": "general"}


def _user(user_id: str) -> str | None:
    return _USERS.get(user_id)


def _channel(channel_id: str) -> str | None:
    return _CHANNELS.get(channel_id)


def test_user_mention_resolved():
    assert format_text("<@U1> ready?", user=_user) == "@Alice ready?"


def test_user_mention_with_label():
    assert format_text("cc <@U1|here>", user=_user) == "cc @here"


def test_unknown_user_falls_back_to_id():
    assert format_text("<@U9>", user=_user) == "@U9"


def test_user_mention_without_resolver():
    assert format_text("<@U1> hi") == "@U1 hi"


def test_channel_link_with_and_without_label():
    assert format_text("see <#C1|general>", channel=_channel) == "see #general"
    assert format_text("<#C1>", channel=_channel) == "#general"


def test_special_mentions():
    assert format_text("<!channel> party", user=_user) == "@channel party"
    assert format_text("<!here> and <!everyone>", user=_user) == "@here and @everyone"


def test_subteam_mention():
    assert format_text("<!subteam^S1|@eng> review this", user=_user) == "@eng review this"


def test_links_render_label_or_url():
    assert format_text("docs <https://ex.com|here> ok", user=_user) == "docs here ok"
    assert format_text("<https://ex.com>", user=_user) == "https://ex.com"


def test_email_mention():
    assert format_text("mail <email:a@b.com|Alice>", user=_user) == "mail Alice"


def test_html_entities_unescaped():
    assert format_text("a &lt;https://x.y&gt; b &amp; c", user=_user) == "a <https://x.y> b & c"


def test_empty_text():
    assert format_text(None, user=_user) == ""
    assert format_text("", user=_user) == ""


def test_extract_urls_mrdwn_and_plain_deduped():
    text = "look <https://ex.com/a|docs> then https://ex.com/b, again https://ex.com/a"
    assert extract_urls(text) == ["https://ex.com/a", "https://ex.com/b"]


def test_extract_urls_strips_trailing_punctuation():
    assert extract_urls("go to https://ex.com/a.") == ["https://ex.com/a"]


def test_mentions_user_exact_id():
    assert mentions_user("<@U1> hi", "U1")
    assert mentions_user("cc <@U1|x>", "U1")
    assert not mentions_user("<@U12> hi", "U1")
    assert not mentions_user("no mentions here", "U1")
    assert not mentions_user(None, "U1")


def test_mentions_broadcast():
    assert mentions_broadcast("<!channel> hey")
    assert mentions_broadcast("<!subteam^S1|@eng> hey")
    assert not mentions_broadcast("<@U1> hey")
    assert not mentions_broadcast("plain text")
