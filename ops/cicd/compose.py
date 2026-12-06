"""Thin wrapper around the `docker compose` command line."""

import subprocess
import time

from cicd.config import COMPOSE_FILE, REPO_ROOT


class ComposeError(Exception):
    pass


def _run(*args: str) -> str:
    cmd = ["docker", "compose", "-f", str(COMPOSE_FILE), "--project-directory", str(REPO_ROOT), *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ComposeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def recreate(service: str) -> None:
    """Restart ONE service with its new settings. --no-deps: leave every other container alone."""
    _run("up", "-d", "--no-deps", service)


def health(service: str) -> str:
    container_id = _run("ps", "-q", service)
    if not container_id:
        return "not running"
    result = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Health.Status}}", container_id], capture_output=True, text=True
    )
    return result.stdout.strip() or "unknown"


def wait_healthy(service: str, timeout_s: float) -> tuple[str, float]:
    """Poll the container's health check until healthy or timeout. Returns (status, seconds waited)."""
    started = time.monotonic()
    status = "unknown"
    while time.monotonic() - started < timeout_s:
        status = health(service)
        if status == "healthy":
            break
        time.sleep(1)
    return status, time.monotonic() - started
