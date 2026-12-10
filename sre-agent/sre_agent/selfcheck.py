"""Self-check: can the agent reach everything it needs? Changes nothing.

    uv run python -m sre_agent.selfcheck                              (on Windows)
    docker compose exec sre-agent python -m sre_agent.selfcheck       (in the container)
"""

import asyncio

import httpx

from sre_agent.actions import run_action
from sre_agent.config import AGENT_MODEL, OLLAMA_BASE_URL
from sre_agent.tools import load_tools


async def main() -> None:
    # 1. The brain: Ollama, with our model downloaded
    try:
        models = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5).json()["models"]
        names = [m["name"] for m in models]
        print(f"Ollama  {OLLAMA_BASE_URL}: OK, {AGENT_MODEL} {'found' if AGENT_MODEL in names else 'MISSING'}")
    except Exception as exc:
        print(f"Ollama  {OLLAMA_BASE_URL}: FAILED ({exc!r})")

    # 2. The eyes and the library: all tools from the 4 MCP servers (13 tools)
    try:
        tools = await load_tools()
        print(f"MCP tools: OK, {len(tools)} tools")
    except Exception as exc:
        print(f"MCP tools: FAILED ({exc!r})")

    # 3. The hands: the fixer must answer, and refuse a bad action
    print(f"Fixer: {await run_action('selfcheck: not a real action')}")


if __name__ == "__main__":
    asyncio.run(main())
