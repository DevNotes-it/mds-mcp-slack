"""Shared test helper: a mock Slack backend routed by Web API method.

Nothing reaches the network: httpx.MockTransport answers from canned routes
and records every call, so tests can assert which methods were used.
"""

from __future__ import annotations

import json
from typing import Any, Callable

import httpx

from mds_mcp_slack.slack.client import SlackClient

RouteResult = dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]


class MockSlack:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.routes: dict[str, RouteResult] = {}
        self.raw: dict[str, list[tuple[int, dict[str, Any], dict[str, str]]]] = {}

    def route(self, method: str, result: RouteResult) -> "MockSlack":
        self.routes[method] = result
        return self

    def raw_responses(
        self, method: str, responses: list[tuple[int, dict[str, Any], dict[str, str] | None]]
    ) -> "MockSlack":
        self.raw[method] = [(status, payload, headers or {}) for status, payload, headers in responses]
        return self

    async def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.removeprefix("/api/")
        params = json.loads(request.content.decode() or "{}")
        self.calls.append((method, params))

        queue = self.raw.get(method)
        if queue:
            status, payload, headers = queue.pop(0) if len(queue) > 1 else queue[0]
            return httpx.Response(status, json=payload, headers=headers)

        route = self.routes.get(method)
        if route is None:
            return httpx.Response(200, json={"ok": False, "error": "method_not_routed_in_mock"})
        result = route(params) if callable(route) else route
        return httpx.Response(200, json=result)

    def client(self) -> SlackClient:
        return SlackClient("xoxp-test-token", client=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))

    def methods_called(self) -> set[str]:
        return {method for method, _ in self.calls}
