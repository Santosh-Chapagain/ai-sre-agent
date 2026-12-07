"""Read-only view of the Docker containers of our Compose project.

Only "list" and "inspect" are ever called: nothing here can start, stop or change a container.
Secrets stay hidden: of each container's environment, only VISIBLE_SETTINGS are passed on.
"""

import asyncio

import docker
from docker.errors import DockerException
from mcp.server.mcpserver.exceptions import ToolError

from sre_mcp.config import COMPOSE_PROJECT, HIDDEN_CONTAINERS, VISIBLE_SETTINGS


class ContainerError(ToolError):
    """Docker could not be asked (shown to the LLM, see prometheus.py)."""


def _summary(attrs: dict) -> dict:
    """Keep only what an on-call engineer needs from `docker inspect`."""
    state = attrs["State"]
    env = dict(item.split("=", 1) for item in attrs["Config"].get("Env") or [] if "=" in item)
    return {
        "service": attrs["Config"]["Labels"].get("com.docker.compose.service", attrs["Name"].strip("/")),
        "status": state["Status"],                      # running | exited | restarting | ...
        "health": (state.get("Health") or {}).get("Status"),  # healthy | unhealthy | starting | None
        "started_at": state.get("StartedAt"),
        "finished_at": state.get("FinishedAt"),
        "exit_code": state.get("ExitCode"),
        "oom_killed": state.get("OOMKilled", False),
        "restarts": attrs.get("RestartCount", 0),
        "image": attrs["Config"].get("Image"),
        "settings": {key: env[key] for key in VISIBLE_SETTINGS if key in env},
    }


def _list_sync() -> list[dict]:
    try:
        client = docker.from_env(timeout=10)
        # Only containers that Compose itself created. "oneoff=False" skips strays started by hand
        # from our image (`docker run shoplite:local`): the image carries the project label too.
        labels = [f"com.docker.compose.project={COMPOSE_PROJECT}", "com.docker.compose.oneoff=False"]
        found = client.containers.list(all=True, filters={"label": labels})
        summaries = [_summary(container.attrs) for container in found]
    except DockerException as exc:
        raise ContainerError(f"Docker is not reachable: {exc}") from exc
    return sorted((s for s in summaries if s["service"] not in HIDDEN_CONTAINERS), key=lambda s: s["service"])


async def list_containers() -> list[dict]:
    """All containers of the project, one summary each. The Docker library is sync: run it in a thread."""
    return await asyncio.to_thread(_list_sync)
