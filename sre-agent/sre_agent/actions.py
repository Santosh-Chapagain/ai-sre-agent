"""The hands of the team: ASK the fixer to run one approved action.

The AI side holds no Docker access. The fixer container (fixer/fixer.py) is the only one with the
Docker master key, and it accepts only 6 fixed actions:

    rollback gateway | orders | inventory | payments      start redis | postgres

The graph only calls this AFTER a human said "yes".

Test it alone (asks for a bad action, changes nothing):   uv run python -m sre_agent.actions
"""

import asyncio

import httpx

from sre_agent.config import FIXER_URL

TIMEOUT_S = 200          # a rollback waits for the health check (the fixer allows 180 s)


async def run_action(action: str) -> str:
    """Ask the fixer to run one action. Returns a short text for the patient file."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            reply = await client.post(f"{FIXER_URL}/run", json={"action": action})
            reply.raise_for_status()
            return reply.json()["output"]
    except httpx.HTTPError as exc:
        return f"Could not reach the fixer at {FIXER_URL} ({exc!r}). Nothing was changed. A human must act."


# --- Test this file alone: the fixer must refuse a bad action (nothing is changed) --------

if __name__ == "__main__":
    print(asyncio.run(run_action("rm -rf /")))
