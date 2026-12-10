"""The shared "patient file" of one incident.

Every agent (node in the graph) reads this file and writes its own part of it.
Agents never talk to each other directly: they talk through this file.

    who writes what:
      alert            the webhook (from Alertmanager), at the start
      alert_active     triage agent (no -> the graph stops, nobody else wakes up)
      focus_service    triage agent
      triage_report    triage agent
      metrics_report   metrics agent
      logs_report      logs agent
      changes_report   changes agent
      knowledge        librarian (runbook sections + similar past incidents, no AI)
      diagnosis        chief agent
      fix_action       chief agent (one action from a safe list, e.g. "rollback orders")
      approved         the HUMAN (ask_human node): yes/no before any real change
      action_result    action node
      fixed            verify node
      round            verify node (counts the loops)
"""

from typing import TypedDict


class IncidentState(TypedDict, total=False):
    # total=False: a field may be missing until the agent that writes it has run.

    # --- Input -----------------------------------------------------------------
    alert: str              # the alert text, e.g. "HighErrorRate firing for gateway (10% errors)"

    # --- Written by the agents ---------------------------------------------------
    alert_active: bool      # triage: is any alert still firing? (False = stop here)
    focus_service: str      # triage: the service to look at first, e.g. "orders"
    triage_report: str      # triage: which alerts fire, who calls whom, why this focus
    metrics_report: str     # metrics agent: who is sick, how, where it starts
    logs_report: str        # logs agent: the error messages and when they started
    changes_report: str     # changes agent: deploys/config changes, container state
    knowledge: str          # librarian: matching runbook sections + similar past incidents (RAG)
    diagnosis: str          # chief agent: incident report (what, why, impact, immediate + permanent fix)
    fix_action: str         # chief agent: "rollback <service>", "start <container>" or "none"

    # --- The fix and the check ---------------------------------------------------
    approved: bool          # human: True only if a person said "yes" to the chief's fix
    action_result: str     # what the action did, e.g. "rolled back orders to 1.0.1"
    fixed: bool             # verify: are the alerts quiet again?
    round: int              # how many investigate-fix-check rounds so far (stop after 2)
