"""Librarian (no AI): looks up the runbooks and similar past incidents for the chief.

It runs after the 3 specialists, so it can search with what they found, not only the alert.
The knowledge MCP server does the search and already drops chunks below its score cutoff.

Reads from the patient file:  alert, focus_service, metrics_report, logs_report, changes_report
Writes to the patient file:   knowledge (runbook sections + similar past incidents)

Test it alone:   uv run python -m sre_agent.agents.librarian_agent
"""

import asyncio

from sre_agent.state import IncidentState
from sre_agent.tools import load_tools


async def librarian_agent(state: IncidentState) -> dict:
    """Graph node: search the knowledge base and put the results into the patient file."""
    # 1. The search question: the alert plus what the specialists found
    question = "\n".join([
        state["alert"],
        f"Focus service: {state.get('focus_service', 'unknown')}",
        state.get("metrics_report", ""),
        state.get("logs_report", ""),
        state.get("changes_report", ""),
    ])

    # 2. Ask the knowledge server (it already drops chunks below the cutoff)
    search_runbooks, search_past_incidents = await load_tools(["search_runbooks", "search_past_incidents"])
    runbooks = await search_runbooks.ainvoke({"question": question})
    past = await search_past_incidents.ainvoke({"question": question})

    # 3. Put both into the patient file for the chief
    return {"knowledge": f"RUNBOOK GUIDANCE:\n{_text(runbooks)}\n\nSIMILAR PAST INCIDENTS:\n{_text(past)}"}


def _text(result) -> str:
    """An MCP tool answer can come back as plain text or as a list of text blocks."""
    if isinstance(result, list):
        return "\n".join(block.get("text", "") if isinstance(block, dict) else str(block) for block in result)
    return str(result)


# --- Test the librarian alone, with reports written by the specialists on 8 Dec 2026 ------

if __name__ == "__main__":
    test_state: IncidentState = {
        "alert": "HighErrorRate is firing for service=gateway (10% of requests failing)",
        "focus_service": "orders",
        "metrics_report": "Sick services: gateway 9.0% errors, orders 21.3% errors\n"
        "Failing calls: gateway -> orders: 21% error\nWhere it likely starts: orders",
        "logs_report": 'Main errors: orders ERROR "unhandled exception" KeyError (453 times, version 1.1.0)\n'
        "Most likely failing service: orders",
        "changes_report": "Recent changes: #63 DEPLOY orders v1.0.1 -> v1.1.0 by sam\n"
        "Container problems: none\nMost suspicious change: #63 orders 1.1.0 deploy",
    }
    print(asyncio.run(librarian_agent(test_state))["knowledge"])
