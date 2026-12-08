"""Chief agent (the main doctor): reads all reports and DECIDES root cause and fix.

It has NO tools: it does not look at the system itself. It only reasons over the evidence
the triage nurse and the 3 specialists wrote into the patient file.

Reads from the patient file:  alert, triage_report, metrics_report, logs_report, changes_report,
                              action_result and round (when a fix was already tried)
Writes to the patient file:   diagnosis, fix_action

Test it alone:   uv run python -m sre_agent.agents.chief_agent
"""

import asyncio

from sre_agent.llm import get_llm
from sre_agent.state import IncidentState

# The ONLY fixes the chief may choose. Anything else becomes "none" (a human decides).
APP_SERVICES = ["gateway", "orders", "inventory", "payments"]
INFRA_CONTAINERS = ["redis", "postgres"]
ALLOWED_ACTIONS = (
    [f"rollback {service}" for service in APP_SERVICES]
    + [f"start {container}" for container in INFRA_CONTAINERS]
    + ["none"]
)

INSTRUCTIONS = f"""You are the CHIEF SRE. Your team investigated an alert and wrote reports:
a triage note and reports from the metrics, logs and changes specialists.
ShopLite is an online shop made of 4 services: gateway, orders, inventory, payments.

Your job: read ALL reports, find the ROOT CAUSE, and choose ONE fix.

How to decide:
- Find the service where the problem STARTS. Services that only call a broken service are victims.
- Put the evidence together: numbers (metrics) + error messages (logs) + what changed (changes).
  The strongest case is when all three point to the same service.
- A recent deploy or config change on the failing service is usually the cause: roll it back.
- A stopped infrastructure container (redis, postgres) is fixed by starting it, not by a rollback.
- If the specialists disagree or the evidence is weak, say so and lower your confidence.
- If a fix was already tried and did not work, do not repeat it: think again.

Choose the fix ONLY from this list (write it exactly):
{chr(10).join("  " + action for action in ALLOWED_ACTIONS)}

Write your answer with exactly these lines:
Root cause: <service> - <what is wrong, in one sentence>
Victims: <services that only suffer from it, or "none">
Evidence: <3 to 5 short points, each from a report, with numbers, versions or times>
Action: <one action from the list above>
Confidence: <high, medium or low> - <why>
"""


def _action_from(diagnosis: str) -> str:
    """Read the 'Action:' line and keep it only if it is on the allowed list. Otherwise 'none'."""
    for line in diagnosis.splitlines():
        clean = line.strip().strip("*-# ").lower()
        if clean.startswith("action"):
            value = clean[len("action"):].strip(" :*`").strip()
            for action in ALLOWED_ACTIONS:
                if value.startswith(action):
                    return action
    return "none"


async def chief_agent(state: IncidentState) -> dict:
    """Graph node: read all reports, write the diagnosis and the chosen fix into the patient file."""
    # 1. Put all reports from the patient file into one message
    reports = f"""ALERT:
{state['alert']}

TRIAGE NOTE (focus service: {state.get('focus_service', 'unknown')}):
{state.get('triage_report', 'missing')}

METRICS REPORT:
{state.get('metrics_report', 'missing')}

LOGS REPORT:
{state.get('logs_report', 'missing')}

CHANGES REPORT:
{state.get('changes_report', 'missing')}
"""
    if state.get("action_result"):
        reports += f"""
FIX ALREADY TRIED (round {state.get('round', 1)}), BUT THE ALERT IS STILL FIRING:
{state['action_result']}
"""

    # 2. Ask the AI (no tools: it only reasons over the reports)
    reply = await get_llm().ainvoke([("system", INSTRUCTIONS), ("user", reports)])
    diagnosis = reply.content

    # 3. Turn the "Action:" line into a safe, plain value for the action node
    return {"diagnosis": diagnosis, "fix_action": _action_from(diagnosis)}


# --- Test this agent alone, with reports written by the specialists on 8 Dec 2026 -------

if __name__ == "__main__":
    test_state: IncidentState = {
        "alert": "HighErrorRate is firing for service=gateway (10% of requests failing)",
        "focus_service": "orders",
        "triage_report": "Alert active: yes\nFocus service: orders\nWhy: HighErrorRate fires for orders "
        "and gateway. gateway calls orders, so orders is deeper in the call chain.",
        "metrics_report": "Sick services: gateway 9.0% errors, orders 21.3% errors\nHealthy services: "
        "inventory, payments\nFailing calls: gateway -> orders: 21% error\nResources: normal\n"
        "Where it likely starts: orders",
        "logs_report": 'Main errors: orders ERROR "unhandled exception" KeyError (453 times, version 1.1.0); '
        'gateway ERROR "dependency call failed" dependency=orders HTTP 500 (453 times)\n'
        "Exception: KeyError: 3 in order_total, line 53 of /app/shoplite/orders.py\n"
        "Services only reporting failed calls: gateway\nMost likely failing service: orders",
        "changes_report": "Recent changes: #63 16:20:32 UTC DEPLOY orders v1.0.1 -> v1.1.0 by sam "
        "(Refactor order total calculation, add multi-item discount); #60 14:08:54 UTC ROLLBACK "
        "inventory v1.1.0 -> v1.0.0\nContainer problems: none\nMost suspicious change: #63 orders "
        "1.1.0 deploy",
    }
    output = asyncio.run(chief_agent(test_state))
    print(output["diagnosis"])
    print(f"\n--> fix_action = {output['fix_action']}")
