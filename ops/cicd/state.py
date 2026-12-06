"""Desired state of each service: its version and deployable settings.

Stored as simple env files:
  ops/deploy-defaults.env   defaults for every service
  runtime/<service>.env     what deployctl last deployed for that service

docker-compose.yml loads both files into the container (runtime last, so it wins).
Changing the file and re-running `docker compose up` recreates only that container.
"""

from dataclasses import dataclass, field

from cicd.config import CONFIG_KEYS, DEFAULTS_FILE, RUNTIME_DIR


@dataclass(frozen=True)
class ServiceState:
    version: str
    config: dict[str, str] = field(default_factory=dict)

    def describe(self) -> str:
        settings = ", ".join(f"{k}={v}" for k, v in sorted(self.config.items()))
        return f"v{self.version} ({settings})"


def _read_env_file(path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def runtime_file(service: str):
    return RUNTIME_DIR / f"{service}.env"


def current(service: str) -> ServiceState:
    merged = _read_env_file(DEFAULTS_FILE) | _read_env_file(runtime_file(service))
    return ServiceState(
        version=merged.get("APP_VERSION", "unknown"),
        config={k: merged[k] for k in CONFIG_KEYS if k in merged},
    )


def write(service: str, state: ServiceState) -> None:
    RUNTIME_DIR.mkdir(exist_ok=True)
    lines = [
        "# Managed by deployctl. Do not edit by hand: use `deployctl deploy|config|rollback`.",
        f"APP_VERSION={state.version}",
        *(f"{k}={v}" for k, v in sorted(state.config.items())),
    ]
    runtime_file(service).write_text("\n".join(lines) + "\n", encoding="utf-8")
