"""Paths and settings for deployctl."""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "docker-compose.yml"
RUNTIME_DIR = REPO_ROOT / "runtime"                     # per-service deployed state (git-ignored)
DEFAULTS_FILE = REPO_ROOT / "ops" / "deploy-defaults.env"
RELEASES_FILE = REPO_ROOT / "ops" / "releases.yaml"

SERVICES = ("gateway", "orders", "payments", "inventory")

# Settings that may be changed with a config deploy (allow-list: anything else is refused)
CONFIG_KEYS = ("DB_POOL_SIZE", "HTTP_TIMEOUT_S")

_PG_USER = os.getenv("POSTGRES_USER", "shoplite")
_PG_PASSWORD = os.getenv("POSTGRES_PASSWORD", "shoplite")
_PG_HOST = os.getenv("CICD_DB_HOST", "localhost:5433")
ADMIN_DSN = f"postgresql://{_PG_USER}:{_PG_PASSWORD}@{_PG_HOST}/postgres"
CICD_DSN = f"postgresql://{_PG_USER}:{_PG_PASSWORD}@{_PG_HOST}/cicd"

HEALTH_TIMEOUT_S = 60
DEFAULT_ACTOR = "ci-pipeline"
