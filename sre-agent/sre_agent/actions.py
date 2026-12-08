"""The hands of the team: turn one SAFE action into a real command and run it.

The chief only writes text like "rollback orders". This file is the ONLY place where such
text becomes a real change, and only for actions on the list below:

    rollback <service>   ->  uv run deployctl rollback <service> --by sre-agent   (in ops/)
    start <container>    ->  docker compose start <container>                     (in the repo root)

No shell, no free text: the AI can never invent a command.
The graph only calls this AFTER a human said "yes".

Test it alone (shows the commands, changes nothing):   uv run python -m sre_agent.actions
"""

import asyncio
import os
import subprocess
from pathlib import Path

from sre_agent.agents.chief_agent import APP_SERVICES, INFRA_CONTAINERS

REPO_ROOT = Path(__file__).resolve().parents[2]   # .../Multi Agent System
OPS_DIR = REPO_ROOT / "ops"
TIMEOUT_S = 180                                   # a rollback waits for the health check

# action text -> (folder to run in, command as a list)
COMMANDS: dict[str, tuple[Path, list[str]]] = {}
for _service in APP_SERVICES:
    COMMANDS[f"rollback {_service}"] = (OPS_DIR, ["uv", "run", "deployctl", "rollback", _service, "--by", "sre-agent"])
for _container in INFRA_CONTAINERS:
    COMMANDS[f"start {_container}"] = (REPO_ROOT, ["docker", "compose", "start", _container])


def _run(folder: Path, command: list[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("VIRTUAL_ENV", None)              # let ops/ use its own virtual environment
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        command, cwd=folder, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=TIMEOUT_S,
    )


async def run_action(action: str) -> str:
    """Run one action from the safe list. Returns a short text for the patient file."""
    if action not in COMMANDS:
        return f"REFUSED: '{action}' is not on the safe list. Nothing was changed."

    folder, command = COMMANDS[action]
    try:
        # subprocess.run blocks, so run it in a thread: the graph stays responsive
        result = await asyncio.to_thread(_run, folder, command)
    except subprocess.TimeoutExpired:
        return f"'{action}' did not finish within {TIMEOUT_S}s. A human must check."
    except FileNotFoundError as exc:
        return f"'{action}' could not start: {exc}"

    output = (result.stdout + result.stderr).strip()
    status = "OK" if result.returncode == 0 else f"FAILED (exit code {result.returncode})"
    return f"Ran '{' '.join(command)}': {status}\n{output}"


# --- Test this file alone: show the safe list, try one bad action (nothing is changed) ---

if __name__ == "__main__":
    for action, (folder, command) in COMMANDS.items():
        print(f"{action:18} -> {' '.join(command)}   (in {folder.name}/)")
    print()
    print(asyncio.run(run_action("rm -rf /")))
