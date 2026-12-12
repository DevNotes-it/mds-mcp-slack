"""Thin async Slack Web API client.

Read-only enforcement: every call goes through :meth:`SlackClient.call`, which
refuses any method not on the :data:`~mds_mcp_slack.slack.methods.ALLOWED_METHODS`
allowlist before touching the network. Tools only ever see this class, so there
is no way to call a write method from tool code.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from .methods import ALLOWED_METHODS, is_allowed_method

SLACK_API_BASE = "https://slack.com/api"

DEFAULT_TIMEOUT_S = 30.0
DEFAULT_MAX_RETRIES = 3
MAX_RATE_LIMIT_WAIT_S = 30.0


class SlackApiError(RuntimeError):
    """A Slack Web API call returned ``ok: false``."""

    def __init__(self, code: str, messages: list[str] | None = None, http_status: int | None = None):
        detail = f" — {'; '.join(messages)}" if messages else ""
        super().__init__(f"Slack API error: {code}{detail}")
        self.code = code
        self.messages = messages or []
        self.http_status = http_status


class MethodNotAllowedError(RuntimeError):
    """Raised when a method outside the read-only allowlist is attempted."""


class SlackClient:
    def __init__(
        self,
        token: str,
        *,
        client: httpx.AsyncClient | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ):
        self._token = token
        self._client = client or httpx.AsyncClient(timeout=timeout_s)
        self._max_retries = max_retries
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a Slack Web API method. Refuses anything off the allowlist."""
        if not is_allowed_method(method):
            raise MethodNotAllowedError(
                f'Refused: "{method}" is not on the read-only allowlist. '
                f"This server may only call: {', '.join(ALLOWED_METHODS)}."
            )

        for attempt in range(self._max_retries + 1):
            response = await self._client.post(
                f"{SLACK_API_BASE}/{method}",
                json=params or {},
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/json; charset=utf-8",
                },
            )
            data: dict[str, Any] = response.json()

            if data.get("ok"):
                return data

            error = str(data.get("error", "unknown_error"))
            if error == "ratelimited" and attempt < self._max_retries:
                retry_after = response.headers.get("retry-after")
                try:
                    wait_s = min(float(retry_after), MAX_RATE_LIMIT_WAIT_S) if retry_after else 2.0
                except ValueError:
                    wait_s = 2.0
                await asyncio.sleep(max(wait_s, 0.0))
                continue

            messages = data.get("messages")
            raise SlackApiError(
                error,
                messages if isinstance(messages, list) else None,
                response.status_code,
            )

        # Unreachable: the loop either returns or raises.
        raise SlackApiError("ratelimited")  # pragma: no cover
