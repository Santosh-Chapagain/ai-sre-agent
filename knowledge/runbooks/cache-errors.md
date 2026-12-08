# Runbook: CacheErrors

Alert: CacheErrors (severity warning)
Fires when: more than 0.5 cache (redis) lookups per second fail for 1 minute.

## What it means

The cache sits in front of the database to make reads fast. When cache lookups fail, the services
fall back to the database: requests still work but are slower, and the database gets more load.
Users may feel slowness, usually not errors.

## Possible causes

- The redis container is stopped, crashed or restarting.
- Redis is unreachable (network problem) or out of memory.
- A configuration change points the services at the wrong cache address.

## How to tell the causes apart

- Use get_container_status: is redis running and healthy?
- Use get_resource_usage: cache error rate and hit rate for the services that use the cache.
- Use get_service_map: which services use the cache? Only they are affected.
- Use get_recent_changes, but carefully: a deploy that happened around the same time is not
  automatically the cause. If redis itself is down, the application deploy is probably innocent.
- Use get_error_logs and search_logs for "redis" or "cache".

## Safe first aid

- Redis is stopped: start redis. Do not roll back an application service for a cache outage.
- Redis runs but errors continue: no action, hand over to a human.

## Escalate to a human when

- Redis is running and healthy but lookups still fail.
- Redis stops again after being started.

## After the incident

Find out why redis stopped (crash, memory, someone stopped it) and add an alert or restart policy
that covers it.
