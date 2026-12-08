# Runbook: Investigating any problem (no specific runbook fits)

Use this when the alert is unknown, when several alerts fire at once, or when the specific runbook
does not explain what you see. New kinds of failures happen; this is the method for all of them.

## Step 1: Is it still happening?

Use get_active_alerts. Problems can stop by themselves (a short blip, a deploy gap of a few seconds).
If nothing fires any more, record what happened and stop.

## Step 2: Find where it starts

Problems travel up the call chain: a broken service makes its callers fail too.
Use get_service_map and get_dependency_health. Look for the deepest service, database or cache that
is failing. Everything above it is probably a victim. Fixing a victim does not help.

## Step 3: What changed?

Use get_recent_changes. Most incidents start shortly after a change (a deploy, a config change, a
rollback). A change is a good suspect only if it touches the failing service AND its time fits the
start of the problem. Look further back for slow problems (leaks take many minutes or hours).

## Step 4: Is the infrastructure healthy?

Use get_container_status. Is every container running? Any restarts or out-of-memory kills? A stopped
database or cache makes the application services look broken.

## Step 5: What do the errors say?

Use get_error_logs, then search_logs or trace_request for details. Exceptions with stack traces point
to code. Timeouts and refused connections point to dependencies or settings.

## Step 6: Decide

- Evidence from numbers, logs and changes points to one source and one safe action fits: propose it.
- Evidence is weak or points in different directions: propose no action, explain what is known and
  what is not, and hand over to a human. A wrong fix can make an incident worse.

## Step 7: Write it down

Write what happened, the root cause (or "unknown"), the evidence, what was done and whether it worked.
The next team (or the next agent) will search these records when something similar happens.
