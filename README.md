# AI SRE — Autonomous Incident Response System

A multi-agent system that investigates production incidents the way an on-call engineer does:
it reads metrics and logs, checks recent deploys, consults runbooks, proposes a fix, asks a human
before risky actions, executes the fix and verifies recovery.

> Status: **Day 1 — target system + observability stack.** Agent platform starts Day 3.

## Architecture (target state)

```
ShopLite microservices ──► Prometheus / Alertmanager / Loki / Grafana
                                        │ alert webhook
                                        ▼
                     AI SRE platform (FastAPI + LangGraph)
     triage → orchestrator → [log | infra | change | knowledge] agents
           → root cause → remediation → human approval → verify → postmortem
                                        │
                     MCP tool servers · pgvector RAG · cost/trace tracking
```

Details: [docs/architecture.md](docs/architecture.md) · Decisions: [docs/adr/](docs/adr/)

## Repository layout

| Path | What it is |
|---|---|
| `target-app/` | **ShopLite** — demo e-commerce microservices (gateway, orders, payments, inventory) + load generator. This is the system that breaks. |
| `ops/` | Company-side tooling: **deployctl** (deploy simulator: versions, config changes, rollback, history) and, next, the chaos CLI |
| `infra/` | Configs for Postgres, Prometheus, Alertmanager, Loki, Alloy, Grafana |
| `docker-compose.yml` | Runs the whole stack locally |
| `docs/` | Architecture, ADRs, daily build journal |
| `sre-agent/` | *(Day 3+)* the multi-agent incident responder |

## Quick start

Requirements: Docker Desktop (WSL2 backend), ~4 GB free RAM.

```bash
docker compose up -d --build
docker compose ps
```

| URL | What |
|---|---|
| http://localhost:8000/docs | ShopLite API (gateway) |
| http://localhost:3001 | Grafana — dashboard "ShopLite – Service Overview" (admin / admin) |
| http://localhost:9090 | Prometheus (try *Status → Targets* and *Alerts*) |
| http://localhost:9093 | Alertmanager |

Stop: `docker compose down` · Wipe data too: `docker compose down -v`

### Deploying (simulated CI/CD)

```bash
cd ops
uv run deployctl status                           # what runs now
uv run deployctl releases orders                  # deployable versions + release notes
uv run deployctl deploy orders 1.0.1              # ship a version
uv run deployctl config payments --set DB_POOL_SIZE=5   # config-only change
uv run deployctl rollback payments                # undo the last change
uv run deployctl history                          # who changed what, when
```

Every change is stored in the `cicd` database and drawn as a marker on the Grafana dashboard.

## Roadmap

- [x] Day 1 — ShopLite, observability stack, alert rules
- [ ] Day 2 — chaos scenarios, MCP tool servers
- [ ] Day 3 — LangGraph core, first end-to-end investigation
- [ ] Day 4 — RAG knowledge agent, change agent
- [ ] Day 5 — remediation, human approval, verification
- [ ] Day 6 — evaluation harness (RCA accuracy, cost, latency)
- [ ] Day 7 — dashboard UI, agent tracing
- [ ] Day 8 — CI/CD, docs, demo
