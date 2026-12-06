# Architecture

## 1. Layers

```
┌──────────────── TARGET SYSTEM (the thing that breaks) ─────────────────┐
│ gateway ─► orders ─► inventory ─► Postgres / Redis                     │
│               └────► payments ──► Postgres                             │
│ loadgen (synthetic customers)                                          │
└──────────────┬─────────────────────────────────────────────────────────┘
               │ /metrics (pull)          stdout JSON logs (push via Alloy)
┌──────────────▼──────────── OBSERVABILITY ──────────────────────────────┐
│ Prometheus (metrics + alert rules) ─► Alertmanager ─► webhook          │
│ Alloy ─► Loki (logs)                 Grafana (humans look here)        │
└──────────────┬─────────────────────────────────────────────────────────┘
               │ alert webhook
┌──────────────▼──────────── AI SRE PLATFORM (Day 3+) ───────────────────┐
│ FastAPI intake ─► LangGraph incident graph ─► MCP tools ─► actions     │
│ pgvector knowledge base · Postgres checkpoints · cost + trace logging  │
└────────────────────────────────────────────────────────────────────────┘
```

## 2. ShopLite request flow

`POST /api/orders` (gateway) →
1. `orders` asks `inventory` to **reserve** stock (atomic `UPDATE ... WHERE stock >= qty`)
2. `orders` inserts an order row (`pending`)
3. `orders` asks `payments` to **charge** (2% of cards are declined, by design)
4. `orders` marks the order `paid` (or `payment_declined` / `failed` and releases stock)

Because one user request touches 3–4 services, a fault in `payments` shows up as errors in
`orders` and `gateway` too. Telling **symptom** from **cause** is the core skill the agents need.

## 3. Telemetry contract

Every ShopLite service exposes the same signals, so agents can query any service the same way.

**Metrics** (`/metrics`, scraped every 5s)

| Metric | Type | Labels | Answers |
|---|---|---|---|
| `http_requests_total` | counter | service, method, route, status | traffic + errors |
| `http_request_duration_seconds` | histogram | service, method, route | latency (p50/p95/p99) |
| `dependency_request_duration_seconds` | histogram | service, dependency, outcome | which downstream is slow/failing |
| `db_pool_connections_in_use` / `_max` | gauge | service | DB pool saturation |
| `db_query_duration_seconds` | histogram | service, query | slow queries |
| `cache_requests_total` | counter | service, result (hit/miss/error) | cache health |
| `app_info` | gauge | service, version | which version is running |
| `process_resident_memory_bytes` | gauge | (target labels) | memory / leaks |

**Logs**: one JSON object per line: `ts, level, service, version, msg, request_id, …fields`.
`request_id` is created at the gateway and forwarded on every internal call, so one request can
be followed across services.

## 4. The "no cheating" rule

Faults are injected through `/admin/faults`. That endpoint is **excluded from logs and metrics**,
and agent tools will never be given access to it. The agent must find problems from symptoms only,
exactly like a human on call. Otherwise accuracy numbers in the evaluation would be meaningless.
