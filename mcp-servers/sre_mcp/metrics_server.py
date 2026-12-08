"""Metrics MCP server: "what is the system doing?"

Read-only tools over Prometheus. Each tool returns short text written for an LLM:
summarized, with units and context, never a raw JSON dump.

Run on your machine:   uv run sre-mcp-metrics      (listens on http://127.0.0.1:8101/mcp)
"""

import asyncio
import math
from typing import Literal

from mcp.server import MCPServer

from sre_mcp import prometheus, serve
from sre_mcp.config import APP_JOB, APP_MEMORY_LIMIT_BYTES, METRICS_PORT
from sre_mcp.formatting import duration, latency, mebibytes, parse_time, per_second, percent, since

# Time windows a tool may average over. A fixed list keeps queries small and cheap,
# and the LLM sees exactly which values are allowed.
Window = Literal["1m", "5m", "15m", "1h"]

mcp = MCPServer(
    "shoplite-metrics",
    instructions=(
        "Read-only access to ShopLite metrics and alerts (Prometheus). "
        "Start an investigation with get_active_alerts to see which service is affected."
    ),
)


@mcp.tool()
async def get_active_alerts() -> str:
    """List alerts that are firing now, and pending ones about to fire.

    'firing'  = the alert condition has been true long enough; someone is being paged.
    'pending' = the condition is true but has not lasted its required time yet (early warning).

    Use this first in any investigation: it tells you which service is affected,
    what kind of problem it is (errors, latency, memory, ...) and since when.
    """
    alerts = await prometheus.alerts()
    if not alerts:
        return "No active alerts. All alert rules are quiet."

    firing = [a for a in alerts if a["state"] == "firing"]
    pending = [a for a in alerts if a["state"] == "pending"]
    lines = [f"{len(firing)} firing, {len(pending)} pending:"]
    for alert in firing + pending:  # firing first: they matter most
        labels = alert["labels"]
        lines.append(
            f"- [{alert['state'].upper()}] {labels['alertname']} "
            f"service={labels.get('service', '-')} severity={labels.get('severity', '-')} "
            f"active for {since(parse_time(alert['activeAt']))}\n"
            f"    {alert['annotations'].get('summary', '')}"
        )
    return "\n".join(lines)


def _red_queries(window: str, offset: str = "") -> dict[str, str]:
    """PromQL for the three RED numbers per service: Rate, Errors, Duration.

    offset="1h" asks for the same numbers as they were one hour ago (the baseline).
    """
    shift = f" offset {offset}" if offset else ""
    requests = f'http_requests_total{{job="{APP_JOB}"}}'
    failures = f'http_requests_total{{job="{APP_JOB}", status=~"5.."}}'
    buckets = f'http_request_duration_seconds_bucket{{job="{APP_JOB}"}}'
    return {
        "rate": f"sum by (service) (rate({requests}[{window}]{shift}))",
        "errors": f"sum by (service) (rate({failures}[{window}]{shift}))",
        "p95": f"histogram_quantile(0.95, sum by (service, le) (rate({buckets}[{window}]{shift})))",
    }


async def _red_numbers(window: str, offset: str = "") -> dict[str, dict[str, float | None]]:
    """Run the three queries in parallel: {"rate": {service: value}, "errors": ..., "p95": ...}."""
    queries = _red_queries(window, offset)
    results = await asyncio.gather(*(prometheus.query_by(q) for q in queries.values()))
    return dict(zip(queries, results))


def _error_ratio(numbers: dict, service: str) -> float | None:
    rate = numbers["rate"].get(service)
    if not rate:
        return None
    return numbers["errors"].get(service, 0.0) / rate  # no 5xx series at all = 0 errors


def _unusual(now_err, base_err, now_p95, base_p95, now_rate, base_rate) -> list[str]:
    """Simple rules that flag numbers far from the baseline, so the LLM does not have to guess."""
    flags = []
    if now_err is not None and now_err >= 0.01 and now_err > 2 * (base_err or 0) + 0.005:
        flags.append("error rate")
    if now_p95 is not None and now_p95 >= 0.25 and now_p95 > 2 * (base_p95 or 0):
        flags.append("latency")
    if now_rate is not None and base_rate and base_rate > 0.5 and now_rate < 0.5 * base_rate:
        flags.append("traffic dropped")
    return flags


@mcp.tool()
async def get_service_health(service: str | None = None, window: Window = "5m") -> str:
    """Traffic, error rate and p95 latency per service, now vs the same time one hour ago.

    Use this to see WHICH services are unhealthy and HOW: failing (errors), slow
    (latency) or not receiving traffic. Services with unusual numbers are listed first
    and marked UNUSUAL. Remember that a service calling a broken service also shows
    errors: the service with the problem is not always the one with the most errors.

    Args:
        service: one service name, e.g. "orders". Leave empty to see all services.
        window: how much recent time to average over. "1m" reacts fastest to a new
            problem, "15m" or "1h" give steadier numbers.
    """
    service = service or None  # an empty "" (small models send it) means "all services"
    now, before = await asyncio.gather(_red_numbers(window), _red_numbers(window, offset="1h"))

    known = sorted(now["rate"])
    if service is not None and service not in known:
        return f"Unknown service '{service}'. Known services: {', '.join(known)}."
    services = [service] if service else known

    blocks = []
    for name in services:
        now_err, base_err = _error_ratio(now, name), _error_ratio(before, name)
        now_p95, base_p95 = now["p95"].get(name), before["p95"].get(name)
        now_rate, base_rate = now["rate"].get(name), before["rate"].get(name)
        flags = _unusual(now_err, base_err, now_p95, base_p95, now_rate, base_rate)
        title = f"{name}: UNUSUAL ({', '.join(flags)})" if flags else f"{name}: normal"
        blocks.append((not flags, "\n".join([
            title,
            f"  traffic  {per_second(now_rate):>10}   (1h ago: {per_second(base_rate)})",
            f"  errors   {percent(now_err):>10}   (1h ago: {percent(base_err)})",
            f"  p95      {latency(now_p95):>10}   (1h ago: {latency(base_p95)})",
        ])))

    blocks.sort(key=lambda block: block[0])  # unusual services first
    header = f"Service health, average over the last {window} compared with the same {window} one hour ago:"
    return "\n".join([header, *(text for _, text in blocks)])


# --- Tool 3: get_dependency_health -----------------------------------------------------


async def _call_numbers(window: str, offset: str = "") -> dict[tuple[str, str], dict]:
    """Calls between services, grouped by link (caller, callee).

    Returns e.g. {("orders", "payments"): {"outcomes": {"ok": 0.6, "timeout": 0.9}, "p95": 0.05}}
    outcomes = calls per second for each result; p95 = latency in seconds.
    """
    shift = f" offset {offset}" if offset else ""
    calls_query = (
        "sum by (service, dependency, outcome) "
        f"(rate(dependency_request_duration_seconds_count[{window}]{shift}))"
    )
    p95_query = (
        "histogram_quantile(0.95, sum by (service, dependency, le) "
        f"(rate(dependency_request_duration_seconds_bucket[{window}]{shift})))"
    )
    calls, p95s = await asyncio.gather(prometheus.query(calls_query), prometheus.query(p95_query))

    links: dict[tuple[str, str], dict] = {}
    for labels, value in calls:
        link = (labels["service"], labels["dependency"])  # service = the caller
        links.setdefault(link, {"outcomes": {}, "p95": None})
        links[link]["outcomes"][labels["outcome"]] = value or 0.0
    for labels, value in p95s:
        link = (labels["service"], labels["dependency"])
        if link in links:
            links[link]["p95"] = value
    return links


def _failure_ratio(link: dict | None) -> float | None:
    """Share of calls that did NOT end 'ok' (error + timeout + unreachable)."""
    if not link:
        return None
    total = sum(link["outcomes"].values())
    if not total:
        return None
    return (total - link["outcomes"].get("ok", 0.0)) / total


def _outcome_mix(link: dict | None) -> str:
    """{"ok": 0.6, "timeout": 0.9} -> 'timeout 60%, ok 40%'."""
    if not link:
        return "no calls"
    total = sum(link["outcomes"].values())
    if not total:
        return "no calls"
    parts = sorted(link["outcomes"].items(), key=lambda item: item[1], reverse=True)
    return ", ".join(f"{outcome} {value / total:.0%}" for outcome, value in parts if value > 0)


@mcp.tool()
async def get_dependency_health(service: str | None = None, window: Window = "5m") -> str:
    """How calls BETWEEN services go (caller -> callee), now vs one hour ago.

    Each call ends with one outcome:
      ok          the callee answered normally
      error       the callee answered with an HTTP 5xx error
      timeout     the caller stopped waiting (callee too slow, or caller's timeout too short)
      unreachable the caller could not connect at all (callee down or restarting)
    A callee that is completely down can also show up as 'timeout' (the connection
    attempt hangs), so confirm with the callee's own health or container status.

    Use this after get_service_health to find WHERE a failure starts: errors usually
    travel from callee back to caller. Compare with the callee's own health: if the callee
    looks normal but its callers see failures, the problem may be on the caller's side.

    Args:
        service: show only calls made by or to this service, e.g. "orders". Empty = all.
        window: how much recent time to average over ("1m" reacts fastest).
    """
    service = service or None  # an empty "" (small models send it) means "all services"
    now, before = await asyncio.gather(_call_numbers(window), _call_numbers(window, offset="1h"))

    known = sorted({name for link in now for name in link})
    if service is not None and service not in known:
        return f"Unknown service '{service}'. Services with calls: {', '.join(known)}."
    links = [link for link in sorted(now) if service is None or service in link]

    unusual_cards, normal_cards = [], []
    for caller, callee in links:
        current, earlier = now[(caller, callee)], before.get((caller, callee))
        failed_now, failed_before = _failure_ratio(current), _failure_ratio(earlier)
        p95_now, p95_before = current["p95"], earlier["p95"] if earlier else None

        problems = []
        if failed_now is not None and failed_now >= 0.01 and failed_now > 2 * (failed_before or 0) + 0.005:
            problems.append("failing calls")
        if p95_now is not None and p95_now >= 0.25 and p95_now > 2 * (p95_before or 0):
            problems.append("slow calls")

        title = f"{caller} -> {callee}: " + (f"UNUSUAL ({', '.join(problems)})" if problems else "normal")
        card = "\n".join([
            title,
            f"  calls     {per_second(sum(current['outcomes'].values()))}",
            f"  outcomes  {_outcome_mix(current)}   (1h ago: {_outcome_mix(earlier)})",
            f"  p95       {latency(p95_now)}   (1h ago: {latency(p95_before)})",
        ])
        (unusual_cards if problems else normal_cards).append(card)

    header = f"Calls between services, last {window} compared with one hour ago:"
    return "\n".join([header, *unusual_cards, *normal_cards])


# --- Tool 4: get_resource_usage --------------------------------------------------------


async def _resource_numbers() -> dict[str, dict]:
    """Fetch every resource number at once. Each entry is {service: value}."""
    job = f'job="{APP_JOB}"'
    queries = {
        "memory": f"process_resident_memory_bytes{{{job}}}",
        # deriv = how fast a value changes per second, over the last 2 minutes; * 60 = per minute
        # (2m, not 5m: right after a restart a longer window still mixes in the old process)
        "memory_growth": f"deriv(process_resident_memory_bytes{{{job}}}[2m]) * 60",
        "uptime": f"time() - process_start_time_seconds{{{job}}}",
        "pool_used": "db_pool_connections_in_use",
        "pool_used_5m_ago": "db_pool_connections_in_use offset 5m",
        "pool_max": "db_pool_connections_max",
    }
    results = await asyncio.gather(*(prometheus.query_by(q) for q in queries.values()))
    numbers = dict(zip(queries, results))

    # Cache lookups per result: {"inventory": {"hit": 2.1, "miss": 0.2, "error": 0.0}}
    cache: dict[str, dict[str, float]] = {}
    for labels, value in await prometheus.query(
        "sum by (service, result) (rate(cache_requests_total[5m]))"
    ):
        cache.setdefault(labels["service"], {})[labels["result"]] = value or 0.0
    numbers["cache"] = cache
    return numbers


def _resource_card(name: str, n: dict) -> tuple[list[str], str]:
    """Build one service's card. Returns (problems found, card text)."""
    problems = []
    lines = []

    memory, growth = n["memory"].get(name), n["memory_growth"].get(name)
    if memory is not None:
        used = memory / APP_MEMORY_LIMIT_BYTES
        trend = f"{growth / 1024 / 1024:+.1f} MiB/min" if growth is not None else "n/a"
        lines.append(f"  memory   {mebibytes(memory)} of {mebibytes(APP_MEMORY_LIMIT_BYTES)} limit ({used:.0%}), trend {trend}")
        if used >= 0.8:
            problems.append("memory near limit")
        if growth is not None and growth > 5 * 1024 * 1024:
            problems.append("memory growing")

    uptime = n["uptime"].get(name)
    if uptime is not None:
        lines.append(f"  uptime   {duration(uptime)} since the process (re)started")

    used, used_before, size = n["pool_used"].get(name), n["pool_used_5m_ago"].get(name), n["pool_max"].get(name)
    if used is not None and size:
        lines.append(f"  DB pool  {used:.0f} of {size:.0f} connections in use (5 min ago: {used_before:.0f})"
                     if used_before is not None else f"  DB pool  {used:.0f} of {size:.0f} connections in use")
        if used / size >= 0.9:
            problems.append("DB pool almost full")
        if used_before is not None and used - used_before >= 3:
            problems.append("DB pool climbing")

    cache = n["cache"].get(name)
    if cache:
        total = sum(cache.values())
        mix = ", ".join(f"{result} {value / total:.0%}" for result, value in sorted(cache.items()) if value > 0)
        lines.append(f"  cache    {mix or 'no lookups'}")
        if total and cache.get("error", 0) / total >= 0.1:
            problems.append("cache errors")

    title = f"{name}: " + (f"UNUSUAL ({', '.join(problems)})" if problems else "normal")
    return problems, "\n".join([title, *lines])


@mcp.tool()
async def get_resource_usage(service: str | None = None) -> str:
    """Memory, uptime, database connection pool and cache per service.

    Use this to find resource problems that build up slowly or hide behind other symptoms:
      memory growing    a memory leak; at the limit the container is killed (OOM) and restarts
      short uptime      the process restarted recently (a deploy, a crash or an OOM kill)
      DB pool climbing  connections are borrowed and not returned (a connection leak)
      cache errors      the cache (Redis) is failing; reads fall back to the database
    Numbers are current values. Memory trend covers the last 2 minutes, DB pool the last 5.

    Args:
        service: one service name, e.g. "inventory". Leave empty to see all services.
    """
    service = service or None  # an empty "" (small models send it) means "all services"
    numbers = await _resource_numbers()

    known = sorted(numbers["memory"])
    if service is not None and service not in known:
        return f"Unknown service '{service}'. Known services: {', '.join(known)}."

    unusual_cards, normal_cards = [], []
    for name in [service] if service else known:
        problems, card = _resource_card(name, numbers)
        (unusual_cards if problems else normal_cards).append(card)

    return "\n".join(["Resource usage per service (current values and recent trends):",
                      *unusual_cards, *normal_cards])


# --- Tool 5: query_promql (raw fallback) ----------------------------------------------

MAX_SERIES = 30  # never hand the LLM more lines than this


def _series_name(labels: dict) -> str:
    """{"__name__": "up", "service": "orders"} -> 'up{service="orders"}'."""
    name = labels.get("__name__", "")
    inner = ", ".join(f'{key}="{value}"' for key, value in sorted(labels.items()) if key != "__name__")
    return f"{name}{{{inner}}}"


def _number(text: str) -> float | None:
    value = float(text)
    return None if math.isnan(value) else value


@mcp.tool()
async def query_promql(query: str) -> str:
    """Run your own PromQL query (current value). A fallback for questions the other tools
    do not answer; prefer them first, they already compare with the normal baseline.

    Available metrics (labels in brackets):
      http_requests_total                 [service, method, route, status]   counter
      http_request_duration_seconds       [service, method, route]           histogram
      dependency_request_duration_seconds [service, dependency, outcome]     histogram
      db_query_duration_seconds           [service, query]                   histogram
      db_pool_connections_in_use / _max   [service]                          gauge
      cache_requests_total                [service, result]                  counter
      process_resident_memory_bytes       [service]                          gauge
      app_info                            [service, version]                 always 1
      up                                  [service]                          1 = scrape works

    Tips: counters only grow, wrap them in rate(...[5m]); histograms need
    histogram_quantile(0.95, sum by (le, ...) (rate(..._bucket[5m]))). Use "offset 1h"
    to look at the past. At most 30 series are returned, largest values first.

    Args:
        query: a PromQL expression, e.g.
            topk(5, sum by (route) (rate(http_requests_total{service="orders", status=~"5.."}[5m])))
    """
    data = await prometheus.instant(query)
    kind, result = data["resultType"], data["result"]

    if kind == "scalar":
        return f"{query}\n= {_number(result[1])}"
    if kind == "matrix":
        return ("This query returns raw samples over a time range, not one value per series. "
                "Wrap it in a function, e.g. rate(metric[5m]) for counters or "
                "avg_over_time(metric[5m]) / max_over_time(metric[5m]) for gauges.")
    if not result:
        return ("No data: the query matched no series. Check the metric and label names "
                "against the list in this tool's description.")

    rows = [(_number(series["value"][1]), _series_name(series["metric"])) for series in result]
    rows.sort(key=lambda row: (row[0] is None, -(row[0] or 0)))  # largest first, NaN last
    lines = [f"{len(rows)} series, largest value first:"]
    for value, name in rows[:MAX_SERIES]:
        lines.append(f"  {name}  {'NaN' if value is None else f'{value:.4g}'}")
    if len(rows) > MAX_SERIES:
        lines.append(f"  ... {len(rows) - MAX_SERIES} more not shown. Narrow the query with "
                     "sum by (...), a label filter or topk().")
    return "\n".join(lines)


def main() -> None:
    serve.run(mcp, METRICS_PORT)


if __name__ == "__main__":
    main()
