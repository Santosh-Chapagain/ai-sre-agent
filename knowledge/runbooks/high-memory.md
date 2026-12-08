# Runbook: HighMemoryUsage

Alert: HighMemoryUsage (severity warning)
Fires when: a service uses more than 200 MiB of memory for 1 minute (its container limit is 256 MiB).

## What it means

The service is close to its memory limit. If it reaches the limit, Docker kills it (out-of-memory
kill) and it restarts. After the restart memory is low again, which can hide the problem.

## Possible causes

- A memory leak: the service keeps data it never frees (for example a cache that only grows).
  Memory climbs steadily, the process is killed, restarts, and climbs again: a sawtooth pattern.
  Often starts after a deploy.
- A real need for more memory (bigger data, more traffic): memory follows the load and levels off.
- A single heavy request or job.

## How to tell the causes apart

- Use get_resource_usage: memory trend and uptime. A short uptime with memory climbing again means
  the service was restarted, likely killed for memory.
- Use get_container_status: does it report restarts or a likely out-of-memory kill in the last hour?
- Use get_recent_changes: did a deploy of this service happen before the climb started?
- Use get_service_health: did traffic go up at the same time? If not, a leak is more likely.

## Safe first aid

- Memory climbs after a recent deploy of this service: rollback that service.
- The restarts are not a fix: they only reset the clock until the next crash.
- No change and memory follows traffic: no action, tell a human (capacity planning).

## Escalate to a human when

- Memory climbs with no recent change.
- Memory keeps climbing after a rollback.

## After the incident

Engineers must find what keeps growing (a cache without a size limit or expiry, a list that is never
cleared) and fix it. Watch the memory trend after the next release.
