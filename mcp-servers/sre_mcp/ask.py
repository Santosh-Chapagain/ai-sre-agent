"""Play the agent: call any MCP tool from your terminal, exactly like the AI will.

    uv run sre-ask                                   list every tool (and its server)
    uv run sre-ask help get_service_health           show a tool's full description
    uv run sre-ask get_active_alerts                 call a tool
    uv run sre-ask get_service_health window=15m     call a tool with inputs (name=value)

You don't need to know which server has the tool: sre-ask asks all 4 and picks the right one.
The servers must be running (docker compose up -d).
"""

import asyncio
import logging
import sys

from mcp import Client

from sre_mcp.config import KNOWLEDGE_PORT, LOGS_PORT, METRICS_PORT, PLATFORM_PORT

SERVERS = {
    "metrics": f"http://127.0.0.1:{METRICS_PORT}/mcp",
    "logs": f"http://127.0.0.1:{LOGS_PORT}/mcp",
    "platform": f"http://127.0.0.1:{PLATFORM_PORT}/mcp",
    "knowledge": f"http://127.0.0.1:{KNOWLEDGE_PORT}/mcp",
}


async def _all_tools() -> dict:
    """{tool name: (server name, tool)} for the tools of all 3 servers."""
    found = {}
    for server, url in SERVERS.items():
        async with Client(url) as client:
            for tool in (await client.list_tools()).tools:
                found[tool.name] = (server, tool)
    return found


def _inputs(words: list[str]) -> dict:
    """["window=15m", "max_lines=5"] -> {"window": "15m", "max_lines": 5}"""
    inputs = {}
    for word in words:
        if "=" not in word:
            sys.exit(f"Inputs look like name=value, got '{word}'.")
        name, value = word.split("=", 1)
        inputs[name] = int(value) if value.isdigit() else value
    return inputs


async def main() -> None:
    words = sys.argv[1:]
    tools = await _all_tools()

    if not words:
        for name, (server, tool) in tools.items():
            first_line = (tool.description or "").strip().splitlines()[0]
            print(f"{server:9} {name:22} {first_line}")
        return

    if words[0] == "help":
        server, tool = tools[words[1]]
        inputs = ", ".join(tool.input_schema.get("properties", {})) or "none"
        print(f"{words[1]} (server: {server})\n\n{tool.description}\n\nInputs: {inputs}")
        return

    name = words[0]
    if name not in tools:
        sys.exit(f"No tool called '{name}'. Run `uv run sre-ask` to see them all.")
    server, _ = tools[name]
    async with Client(SERVERS[server]) as client:
        result = await client.call_tool(name, _inputs(words[1:]))
    for block in result.content:
        print(getattr(block, "text", block))


def run() -> None:
    logging.disable(logging.INFO)  # hide the "HTTP Request: POST ..." lines, show only answers
    asyncio.run(main())
