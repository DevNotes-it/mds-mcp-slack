"""Slack mrkdwn text handling: resolve mentions/channels/links, unescape
entities, extract URLs. Mirrors the formatting the Slack UI shows the user."""

from __future__ import annotations

import re
from typing import Callable

UserResolver = Callable[[str], str | None]
ChannelResolver = Callable[[str], str | None]

_HTML_ENTITIES = {"&lt;": "<", "&gt;": ">", "&amp;": "&"}

_URL_RE = re.compile(r"https?://[^\s<>)\]]+")
_MRKDWN_LINK_RE = re.compile(r"<(https?://[^|>]+)(?:\|[^>]*)?>")
_USER_MENTION_RE = re.compile(r"<@(?P<id>[UW][A-Z0-9]+)(?:\|(?P<label>[^>]*))?>")
_SPECIAL_MENTION_RE = re.compile(r"<!(?P<kind>channel|here|everyone)>")
_SUBTEAM_RE = re.compile(r"<!subteam\^(?P<id>[^|>]+)(?:\|(?P<label>[^>]*))?>")
_CHANNEL_LINK_RE = re.compile(r"<#(?P<id>[CWG][A-Z0-9]+)(?:\|(?P<label>[^>]*))?>")
_LINK_RE = re.compile(r"<(?P<url>https?://[^|>]+)(?:\|(?P<label>[^>]*))?>")
_EMAIL_RE = re.compile(r"<(?:email|mailto):(?P<addr>[^|>]+)(?:\|(?P<label>[^>]*))?>")


def _unescape_entities(text: str) -> str:
    for entity, char in _HTML_ENTITIES.items():
        text = text.replace(entity, char)
    return text


def format_text(
    text: str | None,
    *,
    user: UserResolver | None = None,
    channel: ChannelResolver | None = None,
) -> str:
    """Convert Slack mrkdwn into readable plain text.

    - ``<@U123>`` / ``<@U123|label>`` → ``@DisplayName`` (or ``@label``)
    - ``<#C123|general>`` / ``<#C123>`` → ``#channel-name``
    - ``<!channel>`` / ``<!here>`` / ``<!everyone>`` → ``@channel`` / ...
    - ``<!subteam^S123|@eng>`` → ``@eng``
    - ``<https://x|label>`` → ``label`` (URLs are collected by :func:`extract_urls`)
    - ``<email:a@b|Name>`` → ``Name``
    Then unescapes ``&lt;`` ``&gt;`` ``&amp;``.
    """
    if not text:
        return ""

    def replace_user(match: re.Match) -> str:
        label = match.group("label")
        if label:
            return f"@{label}"
        name = user(match.group("id")) if user else None
        return f"@{name or match.group('id')}"

    def replace_subteam(match: re.Match) -> str:
        return match.group("label") or match.group("id")

    def replace_channel(match: re.Match) -> str:
        label = match.group("label")
        if label:
            return f"#{label}"
        name = channel(match.group("id")) if channel else None
        return f"#{name or match.group('id')}"

    def replace_link(match: re.Match) -> str:
        return match.group("label") or match.group("url")

    def replace_email(match: re.Match) -> str:
        return match.group("label") or match.group("addr")

    text = _USER_MENTION_RE.sub(replace_user, text)
    text = _SPECIAL_MENTION_RE.sub(lambda m: f"@{m.group('kind')}", text)
    text = _SUBTEAM_RE.sub(replace_subteam, text)
    text = _CHANNEL_LINK_RE.sub(replace_channel, text)
    text = _LINK_RE.sub(replace_link, text)
    text = _EMAIL_RE.sub(replace_email, text)
    return _unescape_entities(text).strip()


def extract_urls(text: str | None) -> list[str]:
    """Extract plain http(s) URLs from raw message text, deduplicated.

    Handles mrkdwn link syntax (``<https://x|label>``) by unwrapping it first.
    """
    if not text:
        return []
    text = _MRKDWN_LINK_RE.sub(r"\1", text)
    seen: set[str] = set()
    urls: list[str] = []
    for match in _URL_RE.findall(text):
        cleaned = match.rstrip(".,;:!?")
        if cleaned not in seen:
            seen.add(cleaned)
            urls.append(cleaned)
    return urls


def mentions_user(raw_text: str | None, user_id: str) -> bool:
    """True when the raw text explicitly mentions the given user id."""
    if not raw_text or not user_id:
        return False
    pattern = re.compile(rf"<@{re.escape(user_id)}(?:\||>)")
    return bool(pattern.search(raw_text))


def mentions_broadcast(raw_text: str | None) -> bool:
    """True when the raw text contains @channel/@here/@everyone/@usergroup."""
    if not raw_text:
        return False
    return bool(re.search(r"<!channel>|<!here>|<!everyone>|<!subteam\^", raw_text))
