"""The fixer (the pharmacist): the ONLY container that holds the Docker master key.

It is not smart. It knows 6 fixed actions and refuses everything else:

    rollback gateway | orders | inventory | payments   ->  deployctl rollback <service> --by sre-agent
    start redis | postgres                               ->  docker compose start <container>

The AI (sre-agent container) has NO Docker access. It can only ASK, after a human clicked Approve:

    POST /run   {"action": "rollback orders"}

No shell: every command is a fixed list of words. Browsers are refused (no Origin header allowed),
so a web page can never press this button.
"""

import asyncio
import os
import subprocess
import time

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

REPO = os.getenv("REPO_ROOT", "/repo")
PORT = int(os.getenv("FIXER_PORT", "8090"))
TIMEOUT_S = 180                                   # a rollback waits for the health check

COMPOSE = ["docker", "compose", "-f", f"{REPO}/docker-compose.yml", "--project-directory", REPO]

# action text -> command (a fixed list of words, never a shell line)
COMMANDS: dict[str, list[str]] = {}
for _service in ("gateway", "orders", "inventory", "payments"):
    COMMANDS[f"rollback {_service}"] = ["deployctl", "rollback", _service, "--by", "sre-agent"]
for _container in ("redis", "postgres"):
    COMMANDS[f"start {_container}"] = [*COMPOSE, "start", _container]

app = FastAPI(title="fixer")


class RunRequest(BaseModel):
    action: str


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=TIMEOUT_S)


@app.get("/actions")
async def list_actions() -> list[str]:
    return list(COMMANDS)


@app.post("/run")
async def run(body: RunRequest, request: Request) -> dict:
    # Only programs call the fixer, never a web browser (browsers always send an Origin header)
    if request.headers.get("origin") is not None:
        raise HTTPException(status_code=403, detail="Browsers may not call the fixer.")

    now = time.strftime("%H:%M:%S")
    if body.action not in COMMANDS:
        print(f"[{now}] REFUSED: {body.action!r}")
        return {"ok": False, "output": f"REFUSED: '{body.action}' is not one of the {len(COMMANDS)} allowed actions."}

    command = COMMANDS[body.action]
    print(f"[{now}] RUN {body.action!r}: {' '.join(command)}")
    try:
        # subprocess.run blocks, so run it in a thread: the server stays responsive
        result = await asyncio.to_thread(_run, command)
    except subprocess.TimeoutExpired:
        return {"ok": False, "output": f"'{body.action}' did not finish within {TIMEOUT_S}s. A human must check."}

    output = (result.stdout + result.stderr).strip()
    ok = result.returncode == 0
    print(f"[{time.strftime('%H:%M:%S')}] {'OK' if ok else 'FAILED'} {body.action!r}\n{output}")
    status = "OK" if ok else f"FAILED (exit code {result.returncode})"
    return {"ok": ok, "output": f"fixer ran '{body.action}': {status}\n{output}"}


if __name__ == "__main__":
    print(f"fixer listening on port {PORT}. Allowed actions: {', '.join(COMMANDS)}")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
