"""Platform MCP server: "what changed, and is it running?"

Read-only tools over the deploy history (database "cicd", written by deployctl) and,
next, the containers. Most incidents start right after a change, so this is often the
first place an on-call engineer looks.

Run on your machine:   uv run sre-mcp-platform      (listens on http://127.0.0.1:8103/mcp)
"""

import asyncio
from datetime import UTC, datetime
from typing import Literal

from mcp.server import MCPServer

from sre_mcp import containers, deploys, prometheus, serve
from sre_mcp.config import APP_JOB, APP_MEMORY_LIMIT_BYTES, PLATFORM_PORT
from sre_mcp.formatting import ago, duration, mebibytes, parse_time, per_second

mcp = MCPServer(
    "shoplite-platform",
    instructions=(
        "Read-only access to ShopLite's deploy history and containers. "
        "Use get_recent_changes to answer 'what changed right before the problem started?', "
        "get_container_status for 'is it running?' and get_service_map for 'who calls whom?'."
    ),
)

Since = Literal["15m", "1h", "6h", "24h"]
SECONDS = {"15m": 900, "1h": 3600, "6h": 21600, "24h": 86400}
MAX_CHANGES = 30


# --- Tool 1: get_recent_changes --------------------------------------------------------


def _what_changed(change: dict) -> str:
    """'v1.0.1 -> v1.1.0' and/or 'HTTP_TIMEOUT_S 3 -> 0.05' (same idea as deployctl's history)."""
    parts = []
    if change["from_version"] != change["to_version"]:
        parts.append(f"v{change['from_version']} -> v{change['to_version']}")
    old, new = change["from_config"] or {}, change["to_config"] or {}
    for key in sorted(set(old) | set(new)):
        if old.get(key) != new.get(key):
            parts.append(f"{key} {old.get(key)} -> {new.get(key)}")
    return ", ".join(parts) or "no visible change"


def _note(change: dict) -> str:
    """deployctl stores 'summary | note'; keep the note (release notes, rollback reason)."""
    description = change["description"] or ""
    return description.split(" | ", 1)[1] if " | " in description else description


@mcp.tool()
async def get_recent_changes(service: str | None = None, since: Since = "1h") -> str:
    """Deploys, config changes and rollbacks, newest first, with time, author and result.

    Most incidents start shortly after a change. Compare the change times with when the
    errors or alerts started. Notes:
      - DEPLOY changes the code version; CONFIG changes settings only (same version);
        ROLLBACK goes back to what ran before a change.
      - Slow problems (memory or connection leaks) can start minutes after the change.
      - A change close in time is a suspect, not proof: check that its service is the one
        that is failing, and look at logs and metrics before blaming it.

    Args:
        service: only changes to this service, e.g. "orders". Leave empty for all services.
        since: how far back to look.
    """
    service = service or None  # an empty "" (small models send it) means "all services"
    if service is not None:
        known = await deploys.services()
        if service not in known:
            return f"Unknown service '{service}'. Services with deploy history: {', '.join(known)}."

    changes = await deploys.changes(service, SECONDS[since], MAX_CHANGES)
    scope = service or "all services"
    if not changes:
        return (f"No deploys, config changes or rollbacks in the last {since} ({scope}). "
                "If the problem started in this window, a change is an unlikely cause "
                "(slow leaks can start later, so look further back if needed).")

    lines = [f"{len(changes)} changes in the last {since} ({scope}), newest first:"]
    for change in changes:
        took = ""
        if change["finished_at"]:
            took = f", took {duration((change['finished_at'] - change['started_at']).total_seconds())}"
        lines.append(
            f"- #{change['id']} {ago(change['started_at'])}: {change['kind'].upper()} {change['service']} "
            f"{_what_changed(change)}\n"
            f"    result {change['status']}{took}, by {change['deployed_by']}. {_note(change)}"
        )
    if len(changes) == MAX_CHANGES:
        lines.append(f"(only the newest {MAX_CHANGES} shown)")
    return "\n".join(lines)


# --- Tool 2: get_container_status ------------------------------------------------------

RECENT_START_S = 300  # started less than 5 minutes ago = "recently (re)started"


OOM_SUSPECT_RATIO = 0.9  # memory peak at 90%+ of the limit


async def _memory_history() -> tuple[dict, dict]:
    """From Prometheus (keeps 3 days): each app service's memory peak and process restarts
    in the last hour. Needed because Docker forgets an OOM kill once the container restarts
    (State.OOMKilled goes back to False) and a redeploy resets its restart count.
    If Prometheus is down we still report what Docker knows, so errors give empty results.
    """
    job = f'job="{APP_JOB}"'
    try:
        peaks = await prometheus.query_by(f"max_over_time(process_resident_memory_bytes{{{job}}}[1h])")
        restarts = await prometheus.query_by(f"changes(process_start_time_seconds{{{job}}}[1h])")
    except prometheus.PrometheusError:
        return {}, {}
    return peaks, restarts


def _container_card(c: dict) -> tuple[list[str], str]:
    """One container as text. Returns (problems found, card text)."""
    problems, notes = [], []
    kind = "app" if "APP_VERSION" in c["settings"] else "infrastructure"

    if c["status"] == "running":
        uptime = (datetime.now(UTC) - parse_time(c["started_at"])).total_seconds()
        state = f"running, up {duration(uptime)}"
        if uptime < RECENT_START_S:
            notes.append("recently (re)started")
    else:
        state = f"{c['status'].upper()} (exit code {c['exit_code']})"
        if c["finished_at"] and not c["finished_at"].startswith("0001"):
            state += f", stopped at {ago(parse_time(c['finished_at']))}"
        problems.append("not running")

    if c["health"]:
        state += f", health {c['health']}"
        if c["health"] == "unhealthy":
            problems.append("failing its health check")
    if c["restarts"]:
        problems.append(f"restarted {c['restarts']} times by Docker after crashing")
    if c["oom_killed"]:
        problems.append("last stop was an OOM kill (ran out of memory)")
    elif c["memory_peak"] is not None and c["memory_peak"] >= OOM_SUSPECT_RATIO * APP_MEMORY_LIMIT_BYTES:
        peak = f"memory reached {mebibytes(c['memory_peak'])} (limit {mebibytes(APP_MEMORY_LIMIT_BYTES)}) in the last hour"
        if c["process_restarts"]:
            problems.append(f"{peak}, then the process restarted: likely an OOM kill")
        else:
            problems.append(f"{peak}: close to an OOM kill")

    settings = ", ".join(f"{k}={v}" for k, v in c["settings"].items())
    title = f"{c['service']} ({kind}): " + (f"PROBLEM ({'; '.join(problems)})" if problems else "ok")
    lines = [title, f"  {state}" + (f" [{', '.join(notes)}]" if notes else "")]
    lines.append(f"  image {c['image']}" + (f", {settings}" if settings else ""))
    return problems, "\n".join(lines)


@mcp.tool()
async def get_container_status(service: str | None = None) -> str:
    """State of each container: running or not, health check, uptime, crash restarts,
    out-of-memory kills, and for app services the running version and settings.

    Use it to answer "is it actually running?". It covers infrastructure too (postgres,
    redis, prometheus, ...): an incident can be caused by infrastructure, not only by app
    code. Signs to look for:
      not running          the container stopped or crashed (check its exit code)
      restarts > 0         Docker restarted it after a crash; repeated = a crash loop
      OOM kill             it used more memory than its limit and was killed. Docker forgets
                           this after a restart, so memory history is checked too
      recently (re)started a deploy, a manual restart or a crash a few minutes ago

    Args:
        service: one container's service name, e.g. "redis". Leave empty to see all.
    """
    service = service or None  # an empty "" (small models send it) means "all services"
    found = await containers.list_containers()
    known = [c["service"] for c in found]
    peaks, restarts = await _memory_history()
    for c in found:
        c["memory_peak"] = peaks.get(c["service"])
        c["process_restarts"] = restarts.get(c["service"], 0)
    if service is not None and service not in known:
        return f"Unknown service '{service}'. Known: {', '.join(known)}."

    problem_cards, ok_cards = [], []
    for c in found:
        if service is None or c["service"] == service:
            problems, card = _container_card(c)
            (problem_cards if problems else ok_cards).append(card)

    header = f"Containers: {len(problem_cards)} with problems, {len(ok_cards)} ok. Problems first."
    return "\n".join([header, *problem_cards, *ok_cards])


# --- Tool 3: get_service_map -----------------------------------------------------------

# Every app service records its outgoing calls in this metric, labelled (service, dependency).
CALLS_LAST_HOUR = "sum by (service, dependency) (rate(dependency_request_duration_seconds_count[1h]))"
CALLS_NOW = "sum by (service, dependency) (rate(dependency_request_duration_seconds_count[5m]))"
# Services with a database connection pool talk to Postgres; services with cache metrics talk to Redis.
USES_DATABASE = "max by (service) (db_pool_connections_max)"
USES_CACHE = "sum by (service) (rate(cache_requests_total[1h]))"


def _callers_of(target: str, calls: dict[str, list[str]]) -> list[str]:
    """Everyone who depends on `target`, directly or through others (walks up the call chain)."""
    affected = []
    to_check = [target]
    while to_check:
        current = to_check.pop()
        for caller, callees in calls.items():
            if current in callees and caller not in affected:
                affected.append(caller)
                to_check.append(caller)
    return sorted(affected)


@mcp.tool()
async def get_service_map() -> str:
    """Who calls whom: the app services, the calls between them, and which infrastructure
    (database, cache) each one uses. Learned from the last hour of real traffic.

    Use it to follow a chain reaction. A failing service often only passes on the failure
    of something it calls: if gateway and orders both have errors and orders calls
    payments, check payments first. The "if it breaks" list shows which services would
    feel a problem in each service, so you can tell the cause (deepest) from the victims.
    """
    last_hour, now, database, cache = await asyncio.gather(
        prometheus.query(CALLS_LAST_HOUR),
        prometheus.query(CALLS_NOW),
        prometheus.query(USES_DATABASE),
        prometheus.query(USES_CACHE),
    )
    if not last_hour:
        return "No calls between services in the last hour, so the map cannot be drawn (is traffic flowing?)."

    # calls["orders"] = ["inventory", "payments"]
    calls: dict[str, list[str]] = {}
    for labels, _rate in last_hour:
        calls.setdefault(labels["service"], []).append(labels["dependency"])
        calls.setdefault(labels["dependency"], [])  # make sure callees appear too
    rate_now = {(labels["service"], labels["dependency"]): value or 0.0 for labels, value in now}

    called_by_someone = {callee for callees in calls.values() for callee in callees}
    entry_points = sorted(name for name in calls if name not in called_by_someone)

    lines = [f"Service map (from the last hour of traffic). Entry point for users: {', '.join(entry_points)}.", "", "Calls:"]
    for service in sorted(calls):
        if not calls[service]:
            lines.append(f"  {service} -> (calls no other app service)")
            continue
        targets = []
        for callee in sorted(calls[service]):
            current = rate_now.get((service, callee), 0.0)
            note = per_second(current) + " now" if current > 0 else "NO calls in the last 5 min"
            targets.append(f"{callee} ({note})")
        lines.append(f"  {service} -> {', '.join(targets)}")

    lines += ["", "Infrastructure:"]
    lines.append(f"  postgres (database) used by: {', '.join(sorted(l['service'] for l, _ in database)) or 'unknown'}")
    lines.append(f"  redis (cache) used by: {', '.join(sorted(l['service'] for l, v in cache if v)) or 'unknown'}")

    lines += ["", "If it breaks, who feels it (callers up the chain):"]
    for service in sorted(calls):
        affected = _callers_of(service, calls)
        lines.append(f"  {service}: {', '.join(affected) if affected else 'only its own users'}")
    return "\n".join(lines)


def main() -> None:
    serve.run(mcp, PLATFORM_PORT)


if __name__ == "__main__":
    main()
