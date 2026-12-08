# Runbook: HighErrorRate

Alert: HighErrorRate (severity critical)
Fires when: more than 5% of a service's HTTP requests return a 5xx error for over 1 minute.

## What it means

Users are getting errors right now. This is a symptom, not a cause. The service named in the alert
may be the source of the errors, or only a victim that passes on errors from a service it calls
(a dependency). Callers of a broken service usually alert too, with a lower error rate.

## Possible causes

- A recent deploy introduced a bug (new version of the failing service).
- A recent configuration change (pool size, timeout or another setting) broke the service.
- A dependency is failing: another ShopLite service, the database (postgres) or the cache (redis).
- A resource is exhausted: database connections, memory, CPU.
- Something new that none of the above explains.

## How to tell the causes apart

- Find the source first. Use get_dependency_health and get_service_map: if a service only fails
  when it calls another service, the called service is the likely source and the caller is a victim.
  The deepest failing service in the call chain is the best suspect.
- Check what changed. Use get_recent_changes: did the source service get a deploy or a config change
  shortly before the errors started? Compare the change time with the "first seen" time of the errors.
- Read the errors. Use get_error_logs: an exception with a stack trace inside the service points to
  its own code (often a new version). "Timeout" or "connection refused" errors point to a dependency
  or a setting.
- Check the infrastructure. Use get_container_status: is postgres or redis stopped, restarting or
  unhealthy? If so, the application services are victims.
- Check resources. Use get_resource_usage: a full database pool or memory near the limit is its own
  problem (see the DBPoolSaturated and HighMemoryUsage runbooks).
- Do not blame the most recent change only because it is recent. It must match the failing service
  and the timing. A change to a service that is healthy is probably innocent.

## Safe first aid

- If a recent deploy or config change of the source service matches the timing: rollback that service.
  A rollback restores the last version and settings that worked.
- If an infrastructure container (postgres, redis) is stopped: start it. Do not roll back the
  application services for an infrastructure problem.
- If neither fits: choose no action and hand the incident to a human with the evidence.

## Escalate to a human when

- There was no recent change and no infrastructure problem.
- The evidence points to different services and you cannot find one source.
- A rollback was already tried and the errors continue.

## After the incident

The rollback is first aid only. Engineers must find and fix the bug or setting in the failed change,
add a test that would have caught it, and only then deploy again.
