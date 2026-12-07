"""Read-only access to the deploy history written by deployctl (table `deployments`, database `cicd`).

Read-only is enforced twice:
  1. this module only contains SELECT queries,
  2. every connection is opened with default_transaction_read_only=on, so Postgres itself
     refuses any INSERT / UPDATE / DELETE, even if one slipped in by mistake.
"""

import asyncio

import psycopg
from mcp.server.mcpserver.exceptions import ToolError
from psycopg.rows import dict_row

from sre_mcp.config import CICD_DSN


class DeployHistoryError(ToolError):
    """The deploy history could not be read (shown to the LLM, see prometheus.py)."""


def _fetch_sync(sql: str, params: tuple) -> list[dict]:
    try:
        with psycopg.connect(
            CICD_DSN,
            row_factory=dict_row,
            connect_timeout=5,
            options="-c default_transaction_read_only=on",
        ) as conn:
            return conn.execute(sql, params).fetchall()
    except psycopg.Error as exc:
        raise DeployHistoryError(f"Deploy history query failed: {exc}") from exc


async def _fetch(sql: str, params: tuple = ()) -> list[dict]:
    # psycopg's own async mode does not work with Windows' default event loop,
    # so the plain (sync) version runs in a background thread instead.
    return await asyncio.to_thread(_fetch_sync, sql, params)


async def services() -> list[str]:
    """Every service that has deploy history."""
    rows = await _fetch("SELECT DISTINCT service FROM deployments ORDER BY service")
    return [row["service"] for row in rows]


async def changes(service: str | None, since_seconds: int, limit: int) -> list[dict]:
    """Deploys, config changes and rollbacks (not baselines), newest first."""
    return await _fetch(
        "SELECT id, service, kind, from_version, to_version, from_config, to_config, description, "
        "       deployed_by, status, started_at, finished_at "
        "FROM deployments "
        "WHERE kind <> 'baseline' "
        "  AND started_at >= now() - make_interval(secs => %s) "
        "  AND (%s::text IS NULL OR service = %s) "
        "ORDER BY started_at DESC LIMIT %s",
        (since_seconds, service, service, limit),
    )
