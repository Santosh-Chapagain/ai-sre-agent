"""Deploy history, stored in its own Postgres database `cicd`.

Why a separate database: in a real company the deploy history lives in the CI/CD system
(GitHub Actions, ArgoCD), not in the shop's database. Keeping it apart mirrors that.
The AI's Change Agent will read this table (through an MCP tool) to answer
"what changed right before the incident?". Grafana reads it to draw deploy markers.
"""

from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from cicd.config import ADMIN_DSN, CICD_DSN
from cicd.state import ServiceState

SCHEMA = """
CREATE TABLE IF NOT EXISTS deployments (
    id            BIGSERIAL   PRIMARY KEY,
    service       TEXT        NOT NULL,
    kind          TEXT        NOT NULL,   -- baseline | deploy | config | rollback
    from_version  TEXT,
    to_version    TEXT        NOT NULL,
    from_config   JSONB       NOT NULL DEFAULT '{}',
    to_config     JSONB       NOT NULL DEFAULT '{}',
    description   TEXT,
    deployed_by   TEXT        NOT NULL,
    status        TEXT        NOT NULL,   -- in_progress | succeeded | failed
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_deployments_service_started ON deployments (service, started_at DESC);
"""


def ensure_schema() -> None:
    """Create the cicd database and table if they do not exist yet (safe to run every time)."""
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = 'cicd'").fetchone()
        if not exists:
            conn.execute("CREATE DATABASE cicd")
    with psycopg.connect(CICD_DSN, autocommit=True) as conn:
        conn.execute(SCHEMA)


def _connect() -> psycopg.Connection:
    return psycopg.connect(CICD_DSN, autocommit=True, row_factory=dict_row)


def has_history(service: str) -> bool:
    with _connect() as conn:
        return conn.execute("SELECT 1 FROM deployments WHERE service = %s LIMIT 1", (service,)).fetchone() is not None


def record_baseline(service: str, state: ServiceState) -> None:
    """First entry for a service: what was running before deployctl managed it."""
    with _connect() as conn:
        conn.execute(
            "INSERT INTO deployments (service, kind, to_version, to_config, description, deployed_by, status, finished_at) "
            "VALUES (%s, 'baseline', %s, %s, 'State when deploy tracking started', 'deployctl', 'succeeded', now())",
            (service, state.version, Jsonb(state.config)),
        )


def start(service: str, kind: str, old: ServiceState, new: ServiceState, description: str, actor: str) -> int:
    with _connect() as conn:
        row = conn.execute(
            "INSERT INTO deployments (service, kind, from_version, to_version, from_config, to_config, "
            "description, deployed_by, status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'in_progress') RETURNING id",
            (service, kind, old.version, new.version, Jsonb(old.config), Jsonb(new.config), description, actor),
        ).fetchone()
    return row["id"]


def finish(deployment_id: int, status: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE deployments SET status = %s, finished_at = now() WHERE id = %s", (status, deployment_id)
        )


def last_change(service: str) -> dict[str, Any] | None:
    """Most recent successful change (not the baseline): the one a rollback would undo."""
    with _connect() as conn:
        return conn.execute(
            "SELECT * FROM deployments WHERE service = %s AND kind <> 'baseline' AND status = 'succeeded' "
            "ORDER BY started_at DESC LIMIT 1",
            (service,),
        ).fetchone()


def history(service: str | None, limit: int) -> list[dict[str, Any]]:
    with _connect() as conn:
        if service:
            sql = "SELECT * FROM deployments WHERE service = %s ORDER BY started_at DESC LIMIT %s"
            return conn.execute(sql, (service, limit)).fetchall()
        return conn.execute("SELECT * FROM deployments ORDER BY started_at DESC LIMIT %s", (limit,)).fetchall()
