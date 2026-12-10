"""The bridge between the AI and the 4 MCP tool servers.

The AI (Ollama) and the MCP servers don't know each other. This file is the MCP client in
the middle: it fetches the tool menu from the servers and hands an agent the tools it may use.

    load_tools()                          all 13 tools
    load_tools(["get_service_health"])    only the tools named (for a specialist agent)

Try it:   uv run python -m sre_agent.tools
"""

import asyncio

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from sre_agent.config import KNOWLEDGE_MCP_URL, LOGS_MCP_URL, METRICS_MCP_URL, PLATFORM_MCP_URL

# Server name -> address. The names are only labels for us (and for the test printout).
SERVERS = {
    "metrics": METRICS_MCP_URL,
    "logs": LOGS_MCP_URL,
    "platform": PLATFORM_MCP_URL,
    "knowledge": KNOWLEDGE_MCP_URL,
}


def _client() -> MultiServerMCPClient:
    """One MCP client that knows all 4 servers. "streamable_http" = MCP over HTTP at /mcp."""
    connections = {}
    for name, url in SERVERS.items():
        connections[name] = {"transport": "streamable_http", "url": url}
    return MultiServerMCPClient(connections)


async def load_tools(names: list[str] | None = None) -> list[BaseTool]:
    """Fetch the tools from the 4 servers. With `names`, return only those tools, in that order.

    Each tool returned remembers which server it belongs to: calling it sends the request
    to the right server. The AI only ever sees the tool's name, description and inputs.
    """
    tools = await _client().get_tools()
    if names is None:
        return tools

    by_name = {tool.name: tool for tool in tools}
    unknown = [name for name in names if name not in by_name]
    if unknown:
        raise ValueError(f"Unknown tools: {unknown}. Available: {sorted(by_name)}")
    return [by_name[name] for name in names]


# --- Tests for step 2 (run this file) ---------------------------------------------------


async def _show_menu() -> None:
    """2a: the full menu, grouped by the server that owns each tool."""
    client = _client()
    total = 0
    for server in SERVERS:
        tools = await client.get_tools(server_name=server)
        total += len(tools)
        print(f"{server} ({len(tools)} tools): {', '.join(tool.name for tool in tools)}")
    print(f"Total: {total} tools\n")


async def _show_filter() -> None:
    """2b: a specialist gets only its own tools; a wrong name gives a clear error."""
    metrics_tools = await load_tools(["get_service_health", "get_dependency_health", "get_resource_usage"])
    print(f"Metrics specialist gets {len(metrics_tools)} tools: {[tool.name for tool in metrics_tools]}")
    try:
        await load_tools(["get_service_helth"])
    except ValueError as error:
        print(f"Wrong name -> {str(error)[:60]}...\n")


async def _show_ai_choice() -> None:
    """2c: give the AI the menu, ask a question, and see which tool it asks for (not run yet)."""
    from sre_agent.llm import get_llm

    llm_with_menu = get_llm().bind_tools(await load_tools())
    for question in [
        "Are there any alerts firing right now?",
        "Did anyone deploy or change something in the last hour?",
        "Show me the error logs of the orders service from the last 15 minutes.",
    ]:
        reply = await llm_with_menu.ainvoke(question)
        print(f"Question: {question}")
        if reply.tool_calls:
            for call in reply.tool_calls:
                print(f"  AI asks for: {call['name']}({call['args']})")
        else:
            print(f"  AI answered without a tool: {reply.content[:100]}")


async def _main() -> None:
    await _show_menu()
    await _show_filter()
    await _show_ai_choice()


if __name__ == "__main__":
    asyncio.run(_main())
