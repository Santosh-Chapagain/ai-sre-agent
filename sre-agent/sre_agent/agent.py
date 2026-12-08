"""The SRE team as one LangGraph graph: who works when, and who waits for whom.

    START --> triage --(alert active?)--+--> metrics --+
                 ^          no: END     +--> logs    --+--> chief --> ask_human --(yes)--> action --> verify --+--> END (fixed)
                 |                      +--> changes --+                 |no: END                              |
                 +--------------------------- not fixed (max 2 rounds) ----------------------------------------+

ask_human PAUSES the graph (LangGraph "interrupt") and waits for a person to say yes or no.
Nothing in ShopLite changes without that yes.

Each agent lives in its own file in agents/. The real commands live in actions.py.
This file only connects them.

Run it:   uv run python -m sre_agent.agent "HighErrorRate is firing for service=gateway"
"""

import asyncio
import sys
import time
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from sre_agent.actions import run_action
from sre_agent.agents.changes_agent import changes_agent
from sre_agent.agents.chief_agent import chief_agent
from sre_agent.agents.logs_agent import logs_agent
from sre_agent.agents.metrics_agent import metrics_agent
from sre_agent.agents.triage_agent import triage_agent
from sre_agent.state import IncidentState
from sre_agent.tools import load_tools

MAX_ROUNDS = 2          # investigate -> fix -> check, at most twice; then a human takes over
VERIFY_WAIT_S = 180     # after a fix, wait up to 3 minutes for the alerts to go quiet
VERIFY_EVERY_S = 20


# --- The three nodes that are not agents -------------------------------------------------


async def ask_human(state: IncidentState) -> dict:
    """PAUSE the graph and ask a person to approve the chief's fix."""
    action = state.get("fix_action", "none")
    if action == "none":
        return {"approved": False}      # nothing to approve: the report goes to a human
    # interrupt(): the graph stops here and hands this question out.
    # It continues when someone resumes it with Command(resume="yes" or "no").
    answer = interrupt(f"The chief wants to run: '{action}'. Approve? (yes/no)")
    clean = str(answer).strip().lstrip("﻿").lower()   # ﻿: invisible mark some terminals add
    return {"approved": clean in ("yes", "y")}


async def take_action(state: IncidentState) -> dict:
    """Run the approved fix (actions.py only runs actions from the safe list)."""
    return {"action_result": await run_action(state["fix_action"])}


async def verify(state: IncidentState) -> dict:
    """Check if the problem is solved: are all alerts quiet? Counts the rounds."""
    round_number = state.get("round", 0) + 1
    [alerts_tool] = await load_tools(["get_active_alerts"])
    waited = 0
    while waited <= VERIFY_WAIT_S:
        result = str(await alerts_tool.ainvoke({}))
        if "No active alerts" in result:
            return {"fixed": True, "round": round_number}
        print(f"           verify: alerts still firing, checking again in {VERIFY_EVERY_S}s ...")
        await asyncio.sleep(VERIFY_EVERY_S)
        waited += VERIFY_EVERY_S
    return {"fixed": False, "round": round_number}


# --- The three conditions (they decide which arrow to follow) ----------------------------


def is_alert_real(state: IncidentState):
    """After triage: alert still firing -> wake up the 3 specialists (in parallel). Else stop."""
    if state.get("alert_active", True):
        return ["metrics", "logs", "changes"]
    return END


def is_approved(state: IncidentState):
    """After ask_human: yes -> run the fix. No (or nothing to run) -> stop with the report."""
    if state.get("approved"):
        return "action"
    return END


def is_fixed(state: IncidentState):
    """After verify: fixed -> done. Not fixed -> one more round, unless we tried enough."""
    if state.get("fixed"):
        return END
    if state.get("round", 0) >= MAX_ROUNDS:
        return END      # tried enough: a human takes over
    return "triage"


# --- The graph: nodes and connections ----------------------------------------------------


def build_graph():
    graph = StateGraph(IncidentState)

    # nodes
    graph.add_node("triage", triage_agent)
    graph.add_node("metrics", metrics_agent)
    graph.add_node("logs", logs_agent)
    graph.add_node("changes", changes_agent)
    graph.add_node("chief", chief_agent)
    graph.add_node("ask_human", ask_human)
    graph.add_node("action", take_action)
    graph.add_node("verify", verify)

    # connections
    graph.add_edge(START, "triage")
    graph.add_conditional_edges("triage", is_alert_real, ["metrics", "logs", "changes", END])
    graph.add_edge(["metrics", "logs", "changes"], "chief")   # chief WAITS for all three reports
    graph.add_edge("chief", "ask_human")
    graph.add_conditional_edges("ask_human", is_approved, ["action", END])
    graph.add_edge("action", "verify")
    graph.add_conditional_edges("verify", is_fixed, ["triage", END])

    # checkpointer = the bookmark: saves the patient file at every step, so a paused graph can continue
    return graph.compile(checkpointer=InMemorySaver())


# --- Run one incident and watch the team work -------------------------------------------

LONG_FIELDS = ("triage_report", "metrics_report", "logs_report", "changes_report", "diagnosis", "action_result")


async def investigate(alert: str) -> IncidentState:
    """Start the graph with an alert. Prints each agent as it finishes, asks the human when the
    graph pauses, and returns the patient file."""
    graph = build_graph()
    config = {"configurable": {"thread_id": f"incident-{uuid.uuid4().hex[:8]}"}}   # the case number
    started = time.perf_counter()
    final_state: IncidentState = {"alert": alert}

    next_input = {"alert": alert}
    while next_input is not None:
        question = None
        # stream_mode="updates": after each node finishes, we get what it wrote into the patient file
        async for update in graph.astream(next_input, config, stream_mode="updates"):
            for node, written in update.items():
                seconds = time.perf_counter() - started
                if node == "__interrupt__":          # the graph paused: ask_human has a question
                    question = written[0].value
                    continue
                written = written or {}
                final_state.update(written)
                short_values = []
                for key, value in written.items():
                    if key in LONG_FIELDS:
                        short_values.append(f"{key} ({len(str(value))} chars)")
                    else:
                        short_values.append(f"{key}={value}")
                print(f"[{seconds:6.1f}s] {node:9} done: {', '.join(short_values)}")

        if question is None:
            next_input = None                    # the graph reached END
        else:
            print("\n================ DIAGNOSIS ================")
            print(final_state.get("diagnosis", ""))
            print("\n=========== HUMAN APPROVAL NEEDED ==========")
            answer = await asyncio.to_thread(input, question + " ")
            next_input = Command(resume=answer)  # continue the paused graph with the answer

    print("\n================ RESULT ===================")
    if not final_state.get("alert_active", True):
        print("The alert was not active anymore: nothing to do.")
    elif final_state.get("fix_action", "none") == "none":
        print("The chief found no safe fix. A human must decide (see the diagnosis).")
    elif not final_state.get("approved"):
        print(f"Not approved: '{final_state['fix_action']}' was NOT run. Nothing was changed.")
    else:
        print(final_state.get("action_result", ""))
        print(f"\nFixed: {final_state.get('fixed')} (after {final_state.get('round')} round(s))")
    return final_state


if __name__ == "__main__":
    alert = sys.argv[1] if len(sys.argv) > 1 else "HighErrorRate is firing for service=gateway"
    asyncio.run(investigate(alert))
