"""The case manager: runs the graph for one incident (a "case") and remembers where it is.

    investigating  ->  waiting_for_approval  ->  fixing   ->  done
                                             ->  closing  ->  done (not approved)

Rules:
  - ONE case at a time. An alert that arrives while a case is open is only noted on that case
    (e.g. gateway rings 5 s after orders for the same incident).
  - The graph pauses at ask_human. resume(case, "yes"/"no") continues it.

Used by:  server.py (alerts from Alertmanager, later the approval page)
          the terminal, for tests:   uv run python -m sre_agent.cases "HighErrorRate is firing for service=gateway"
"""

import asyncio
import sys
import time
import traceback
import uuid
from dataclasses import dataclass, field

from langgraph.types import Command

from sre_agent import memory
from sre_agent.agent import build_graph
from sre_agent.state import IncidentState

# One graph for all cases. Its checkpointer keeps every case's patient file, by case id.
GRAPH = build_graph()


@dataclass
class Case:
    id: str                                   # the case number, also the graph's thread_id
    alert: str                                # the alert that started it
    status: str = "investigating"             # investigating, waiting_for_approval, fixing, done, failed
    started_at: float = field(default_factory=time.time)
    question: str = ""                        # the approval question while the graph is paused
    state: IncidentState = field(default_factory=dict)   # copy of the patient file, for showing
    other_alerts: list[str] = field(default_factory=list)  # alerts that arrived while this case was open
    task: asyncio.Task | None = None          # the background job running the graph


CASES: dict[str, Case] = {}                   # all cases since the server started, by id

LONG_FIELDS = ("triage_report", "metrics_report", "logs_report", "changes_report", "diagnosis", "action_result")


def open_case() -> Case | None:
    """The case that is still open (not done or failed), if any."""
    for case in CASES.values():
        if case.status not in ("done", "failed"):
            return case
    return None


def new_case(alert: str) -> Case:
    case = Case(id=f"case-{uuid.uuid4().hex[:6]}", alert=alert)
    CASES[case.id] = case
    return case


async def run_until_pause(case: Case, graph_input) -> None:
    """Run the graph for this case until it PAUSES (needs approval) or ENDS. Prints each node."""
    config = {"configurable": {"thread_id": case.id}}
    case.question = ""
    try:
        # stream_mode="updates": after each node finishes, we get what it wrote into the patient file
        async for update in GRAPH.astream(graph_input, config, stream_mode="updates"):
            for node, written in update.items():
                seconds = time.time() - case.started_at
                if node == "__interrupt__":           # the graph paused: ask_human has a question
                    case.question = written[0].value
                    continue
                written = written or {}
                case.state.update(written)
                short_values = []
                for key, value in written.items():
                    if key in LONG_FIELDS:
                        short_values.append(f"{key} ({len(str(value))} chars)")
                    else:
                        short_values.append(f"{key}={value}")
                print(f"[{case.id} {seconds:6.1f}s] {node:9} done: {', '.join(short_values)}")
    except Exception:
        case.status = "failed"
        print(f"[{case.id}] FAILED:\n{traceback.format_exc()}")
        await remember(case, failed=True)
        return

    if case.question:
        case.status = "waiting_for_approval"
        print(f"[{case.id}] PAUSED, waiting for approval: {case.question}")
    else:
        case.status = "done"
        print(f"[{case.id}] DONE: {summary(case)}")
        await remember(case)


async def remember(case: Case, failed: bool = False) -> None:
    """Write the finished case into the memory book (pgvector). A database problem must
    never break the incident itself, so errors are only printed."""
    try:
        # Saving is synchronous, so run it in a thread: the server stays responsive
        await asyncio.to_thread(memory.save_incident, case.id, case.alert, dict(case.state), failed)
        print(f"[{case.id}] saved to memory")
    except Exception as exc:
        print(f"[{case.id}] could not save to memory: {exc!r}")


def summary(case: Case) -> str:
    """One line: how the case ended."""
    state = case.state
    if not state.get("alert_active", True):
        return "the alert was not active anymore: nothing to do."
    if state.get("fix_action", "none") == "none":
        return "the chief found no safe fix. A human must decide (see the diagnosis)."
    if not state.get("approved"):
        return f"not approved: '{state['fix_action']}' was NOT run. Nothing was changed."
    return f"'{state['fix_action']}' ran. Fixed: {state.get('fixed')} (after {state.get('round')} round(s))."


# --- Used by the server ----------------------------------------------------------------


def start(alert: str) -> Case | None:
    """Start a case in the background. If a case is already open, only note the alert there."""
    busy = open_case()
    if busy is not None:
        busy.other_alerts.append(alert)
        return None
    case = new_case(alert)
    # create_task: the team works in the background, so the server can answer Alertmanager at once
    case.task = asyncio.create_task(run_until_pause(case, {"alert": alert}))
    return case


def resume(case: Case, answer: str) -> None:
    """Continue a paused case with the human's answer ("yes" or "no"), in the background."""
    case.status = "fixing" if answer.strip().lower() in ("yes", "y") else "closing"
    case.task = asyncio.create_task(run_until_pause(case, Command(resume=answer)))


# --- Used in the terminal (for tests): ask the approval question with input() -----------


async def investigate_in_terminal(alert: str) -> Case:
    case = new_case(alert)
    await run_until_pause(case, {"alert": alert})
    while case.status == "waiting_for_approval":
        print("\n================ DIAGNOSIS ================")
        print(case.state.get("diagnosis", ""))
        print("\n=========== HUMAN APPROVAL NEEDED ==========")
        answer = await asyncio.to_thread(input, case.question + " ")
        await run_until_pause(case, Command(resume=answer))
    print("\n================ RESULT ===================")
    print(case.state.get("action_result", ""))
    return case


if __name__ == "__main__":
    alert_text = sys.argv[1] if len(sys.argv) > 1 else "HighErrorRate is firing for service=gateway"
    asyncio.run(investigate_in_terminal(alert_text))
