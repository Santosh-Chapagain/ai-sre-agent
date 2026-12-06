# Day 1 — Target system + observability

**Goal:** build a realistic system the AI will later investigate, plus the monitoring an SRE team
would have. No AI yet. An incident agent is only as believable as the system it watches.

## What was built

| Piece | Role | Where |
|---|---|---|
| ShopLite gateway / orders / payments / inventory | Business services (FastAPI) | `target-app/shoplite/` |
| Shared `common/` package | Same logs, metrics, errors, fault hooks in every service | `target-app/shoplite/common/` |
| Load generator | ~5 req/s of fake customers | `target-app/shoplite/loadgen.py` |
| Postgres 17 + pgvector, Redis | Data + cache (pgvector used for RAG on Day 4) | `infra/postgres/` |
| Prometheus + 6 alert rules | Stores metrics, decides when something is wrong | `infra/prometheus/` |
| Alertmanager | Groups alerts, sends webhook to the agent (Day 3) | `infra/alertmanager/` |
| Alloy → Loki | Ships and stores logs | `infra/alloy/`, Loki default config |
| Grafana | Dashboard for humans | `infra/grafana/` |

## Concepts to understand (interview material)

**1. Observability: metrics vs logs**
- *Metrics* are numbers over time: cheap, aggregated, great for "is something wrong and since when?"
- *Logs* are individual events: detailed, great for "what exactly failed and why?"
- Agents use metrics to detect and narrow down, then logs to explain. Humans do the same.

**2. RED method**: for each service, watch **R**ate (traffic), **E**rrors, **D**uration (latency).
Our `http_requests_total` and `http_request_duration_seconds` give all three.

**3. Metric types**: counter (only up, take `rate()`), gauge (up/down, current value),
histogram (buckets, gives percentiles). Labels need low cardinality: use the route template,
not the real URL.

**4. Percentiles over averages**: p95 = "95% of requests are faster than this". Averages hide the
slow tail that users complain about.

**5. Structured logs + request id**: JSON lines can be filtered by field. One `request_id` per
customer request, forwarded on every internal call, lets you follow it across services.

**6. Symptom vs cause** (seen in the Day 1 test): breaking only `payments` made alerts fire for
payments, orders and gateway. Logs showed the chain `gateway → orders 502 → payments 500 →
InternalProcessingError`. Finding the bottom of that chain is root-cause analysis.

**7. Alert `for:` duration**: an alert must stay true for a period before firing. That filters
out blips and avoids alert fatigue. States: inactive → pending → firing.

**8. Docker Compose basics**
- Service name = DNS hostname inside the network (`http://orders:8000`).
- `healthcheck` + `depends_on: condition: service_healthy` = start order that actually waits.
- `mem_limit` = realistic out-of-memory incidents.
- Named volumes (`pgdata`) survive `down`; `down -v` deletes them.
- Same image tag built by several services in parallel races: build once, reuse with `pull_policy: never`.

**9. Infrastructure as code**: Grafana datasources and dashboards come from files
(provisioning). A fresh machine gets an identical setup with no clicking.

**10. The "no cheating" rule**: `/admin/faults` is hidden from logs and metrics, and agents never
get access to it. Otherwise the evaluation would measure nothing.

## Useful commands

```powershell
docker compose up -d --build          # start / apply changes
docker compose ps                     # status
docker compose logs -f orders         # follow one service's logs
docker compose restart payments       # restart one service
docker compose down                   # stop (keeps data)
docker compose down -v                # stop and delete data volumes

# Manually break / repair a service (Day 2 wraps this in a chaos CLI)
curl.exe -X PUT http://localhost:8002/admin/faults -H "Content-Type: application/json" -d '{\"error_rate\": 0.5}'
curl.exe -X DELETE http://localhost:8002/admin/faults
```

Ports: gateway 8000 · orders 8001 · payments 8002 · inventory 8003 · Grafana 3001 ·
Prometheus 9090 · Alertmanager 9093 · Loki 3100 · Alloy UI 12345 · Postgres 5433

## Try it yourself (15 minutes, worth it)

1. Open Grafana (http://localhost:3001) and watch the dashboard for a minute.
2. Inject `latency_ms: 2000` into inventory (port 8003). Which panels change first?
   Does `HighLatencyP95` go pending → firing at http://localhost:9090/alerts ?
3. In Grafana → Explore → Loki, run `{service="orders"} | json | status >= 500`.
4. In Prometheus, run `histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[2m])))`.
5. Reset the fault with DELETE and watch everything recover.

## Issues hit and fixed
- Parallel builds of one image tag raced: build once in `gateway`, other services reuse it.
- Host port 3000 was taken by another local project: Grafana moved to 3001.
