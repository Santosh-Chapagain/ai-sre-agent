# Runbook: DBPoolSaturated

Alert: DBPoolSaturated (severity warning)
Fires when: a service uses more than 90% of its database connection pool for 1 minute.

## What it means

Each service has a fixed number of database connections (its pool). Requests borrow a connection
and must give it back. When almost none are free, new requests wait, become slow, and then time out.
This alert is an early warning: users may not feel it yet.

## Possible causes

- A connection leak: code borrows connections and does not give them back. The pool fills up step by
  step and never goes down, even when traffic is calm. Often starts after a deploy.
- The pool is too small for the traffic (for example after a config change that lowered the pool size).
- Slow database queries hold connections for too long.
- The database itself is slow or overloaded.
- Much more traffic than usual.

## How to tell the causes apart

- Use get_resource_usage and look at the trend: a pool that climbs steadily like stairs and never
  drops is a leak. A pool that follows the traffic up and down is a capacity problem.
- Use get_recent_changes: a deploy or a pool-size change of this service shortly before the climb
  started is the main suspect. Look further back than for an error spike: a leak can take many
  minutes to fill the pool.
- Use get_service_health: did the request rate go up? Did latency go up?
- Use get_error_logs and search_logs for "pool" or "timeout".

## Safe first aid

- The climb started after a deploy or config change of this service: rollback that service.
- A restart frees the connections only for a while; the leak fills the pool again. It is not a fix.
- Capacity problem with no change: no action, tell a human (the pool size needs a planned change).

## Escalate to a human when

- The pool is full and there was no recent change.
- The database itself looks slow or unhealthy.

## After the incident

Engineers must find the code path that does not return its connection (often an error path or an
early return) and add a test for it. Monitor the pool after the next release.
