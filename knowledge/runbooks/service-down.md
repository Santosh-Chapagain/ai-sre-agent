# Runbook: ServiceDown

Alert: ServiceDown (severity critical)
Fires when: Prometheus cannot reach a ShopLite service for 30 seconds (crashed, restarting or hung).

## What it means

The service does not answer at all. Every caller of this service will fail too, so expect
HighErrorRate alerts on its callers shortly after.

## Possible causes

- The container stopped or crashed (exit, out-of-memory kill).
- The container is restarting again and again (crash loop), often after a bad deploy.
- The process hangs and does not answer (deadlock, blocked on a dependency).
- A deploy is in progress (a short gap of a few seconds is normal and not an incident).

## How to tell the causes apart

- Use get_container_status: is the container running, restarting, or stopped? How many restarts?
  Was it likely killed for using too much memory?
- Use get_recent_changes: did a deploy of this service just happen? A deploy followed by repeated
  crashes points to the new version.
- Use get_error_logs for this service: the last lines before a crash usually show the reason.
- Use get_resource_usage: memory close to the limit before the crash means an out-of-memory kill
  (see the HighMemoryUsage runbook).

## Safe first aid

- The service crashes after a recent deploy or config change: rollback that service.
- postgres or redis is the container that is down: start it.
- A short gap during a deploy that recovered by itself: no action.
- Otherwise: no action, hand over to a human. Restarting a crashing service without knowing why
  only hides the problem.

## Escalate to a human when

- The container is stopped and there was no recent change (someone or something stopped it).
- It keeps crashing after a rollback.

## After the incident

Find why the process crashed or hung, fix it, and add a health check or test that catches it.
