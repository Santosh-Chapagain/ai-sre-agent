"""Small client for the Prometheus HTTP API.

The tools never build HTTP requests themselves; they call these functions.
That keeps each tool short: ask for data, then turn it into text for the LLM.
"""

import math

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from sre_mcp.config import HTTP_TIMEOUT_S, PROMETHEUS_URL


class PrometheusError(ToolError):
    """Prometheus could not be reached or rejected the request.

    It is a ToolError ("a failure we saw coming"), so MCP shows our message to the LLM.
    Any other exception counts as a crash, and the LLM would only see
    "Error executing tool <name>" with no reason it could act on.
    """


async def _get(path: str, params: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(base_url=PROMETHEUS_URL, timeout=HTTP_TIMEOUT_S) as client:
            response = await client.get(path, params=params)
    except httpx.HTTPError as exc:
        raise PrometheusError(f"Prometheus is not reachable at {PROMETHEUS_URL}: {exc}") from exc
    try:
        body = response.json()
    except ValueError as exc:
        raise PrometheusError(f"Prometheus answered HTTP {response.status_code} without JSON") from exc
    if body.get("status") != "success":
        # e.g. a PromQL typo: Prometheus explains what is wrong, pass that on word for word
        raise PrometheusError(f"Prometheus rejected the request: {body.get('error', 'unknown error')}")
    return body["data"]


async def instant(promql: str) -> dict:
    """Run any PromQL query (value right now) and return Prometheus' raw answer:
    {"resultType": "vector" | "scalar" | "matrix" | "string", "result": ...}"""
    return await _get("/api/v1/query", {"query": promql})


async def alerts() -> list[dict]:
    """Alerts Prometheus is evaluating right now: state 'firing' or 'pending'."""
    data = await _get("/api/v1/alerts")
    return data["alerts"]


async def query(promql: str) -> list[tuple[dict, float | None]]:
    """Run a PromQL query (value right now) and return a list of (labels, number).

    Example: 'sum by (service, dependency) (...)'
          -> [({"service": "orders", "dependency": "payments"}, 1.5), ...]
    """
    data = await instant(promql)
    rows = []
    for series in data["result"]:
        value = float(series["value"][1])  # value = [timestamp, "number as text"]
        rows.append((series["metric"], None if math.isnan(value) else value))
    return rows


async def query_by(promql: str, label: str = "service") -> dict[str, float | None]:
    """Run a PromQL query (value right now) and return {label value: number}.

    Example: 'sum by (service) (rate(http_requests_total[5m]))'
          -> {"orders": 2.1, "gateway": 5.0, ...}
    None means "no meaningful number" (Prometheus returns NaN, e.g. 0 divided by 0).
    """
    return {labels.get(label, "?"): value for labels, value in await query(promql)}
