# Runbook: HighLatencyP95

Alert: HighLatencyP95 (severity warning)
Fires when: the slowest 5% of a service's requests take longer than 1 second for 2 minutes.

## What it means

The service still answers, but slowly. Users wait, and slow requests may turn into timeouts and
errors soon. Like errors, slowness travels up the call chain: a slow dependency makes every caller slow.

## Possible causes

- A slow dependency: another service, the database or the cache.
- The cache is down, so every read goes to the database (slower but still working).
- The database connection pool is almost full, so requests wait for a free connection.
- A recent deploy made the code slower, or a config change (for example a timeout or pool size) hurts.
- More traffic than usual.
- Memory pressure or a process that keeps restarting.

## How to tell the causes apart

- Use get_dependency_health: which calls between services are slow? The slowest call deep in the
  chain is the likely source.
- Use get_resource_usage: is the database pool near full? Are cache lookups failing? Is memory high?
- Use get_service_health: did the request rate go up compared with one hour ago?
- Use get_recent_changes: did a deploy or config change of the slow service happen shortly before?
- Use get_error_logs and search_logs for "timeout": timeouts show where requests are waiting.

## Safe first aid

- A recent deploy or config change of the slow service matches the timing: rollback that service.
- The cache (redis) or the database (postgres) container is stopped: start it.
- Higher traffic without any error: usually no action; tell a human if it keeps growing.
- Otherwise: no action, hand over to a human.

## Escalate to a human when

- Latency is high but no change, no infrastructure problem and no resource limit explains it.
- Latency keeps growing slowly over many minutes (a leak or a growing queue): see the
  DBPoolSaturated and HighMemoryUsage runbooks.

## After the incident

Find which step of the request became slow (database query, cache, call to another service) and fix
it there. Add a latency check to the release process.
