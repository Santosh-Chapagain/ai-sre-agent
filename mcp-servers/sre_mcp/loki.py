"""Small client for the Loki HTTP API (logs). Same idea as prometheus.py."""

import time

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from sre_mcp.config import HTTP_TIMEOUT_S, LOKI_URL


class LokiError(ToolError):
    """Loki could not be reached or rejected the query (shown to the LLM, see prometheus.py)."""


async def _get(path: str, params: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(base_url=LOKI_URL, timeout=HTTP_TIMEOUT_S) as client:
            response = await client.get(path, params=params)
    except httpx.HTTPError as exc:
        raise LokiError(f"Loki is not reachable at {LOKI_URL}: {exc}") from exc
    if response.status_code != 200:
        # Loki explains bad queries in plain text, e.g. "parse error at line 1, col 5"
        raise LokiError(f"Loki rejected the request: {response.text.strip()[:300]}")
    return response.json()["data"]


async def label_values(label: str) -> list[str]:
    """All values a label has, e.g. label_values("service") -> ["gateway", "orders", ...]."""
    return sorted(await _get(f"/loki/api/v1/label/{label}/values") or [])


async def lines(logql: str, since_seconds: int, limit: int) -> list[tuple[dict, int, str]]:
    """Log lines matching a LogQL query, newest first: [(labels, timestamp_ns, line), ...]."""
    end_ns = time.time_ns()
    data = await _get("/loki/api/v1/query_range", {
        "query": logql,
        "start": end_ns - since_seconds * 1_000_000_000,
        "end": end_ns,
        "limit": limit,
        "direction": "backward",  # newest first
    })
    if data["resultType"] != "streams":
        raise LokiError("That query returns numbers, not log lines. Use a plain selector like {service=\"orders\"}.")
    rows = [(stream["stream"], int(ts), line) for stream in data["result"] for ts, line in stream["values"]]
    rows.sort(key=lambda row: row[1], reverse=True)
    return rows
