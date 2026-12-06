# ADR-0001: Monorepo + Docker Compose for local runtime

- Status: accepted
- Date: 2026-12-05

## Context
The project has three parts that change together: the target app, its observability configs and
the agent platform. Development machine: 16 GB RAM, Windows 11 + WSL2. Timeline: 8 days.

## Decision
- One repository (monorepo) for all parts.
- Docker Compose is the runtime for development and the demo. Kubernetes is a stretch goal.
- All four ShopLite services share **one image**; `SERVICE_NAME` and the start command pick the service.
- Every container has a memory limit.

## Consequences
- `git clone && docker compose up` runs everything; easy for reviewers.
- Compose uses ~3 GB less RAM than a local Kubernetes cluster with the same workloads.
- Remediation actions (restart, rollback, scale) go through the Docker API instead of `kubectl`.
  The action layer will be an interface, so a Kubernetes backend can be added later.
- Memory limits make out-of-memory incidents realistic (the kernel kills the container,
  Docker restarts it, restart count rises): a real symptom for the agent to find.
