# ADR-0002: Prometheus + Loki + Alloy + Grafana for observability

- Status: accepted
- Date: 2026-12-05

## Context
Agents need real telemetry to investigate. The stack must be industry-standard (resume value),
open source, and light enough for 16 GB RAM alongside the app and a local LLM.

## Decision
| Need | Tool | Why this one |
|---|---|---|
| Metrics + alert rules | Prometheus | De-facto standard; PromQL is what SREs use; pull model is simple |
| Alert routing | Alertmanager | Groups/deduplicates alerts and sends a webhook: the trigger for our agent |
| Log storage + query | Loki | Indexes only labels, not full text: very low RAM; LogQL is close to PromQL |
| Log shipping | Grafana Alloy | Successor to Promtail (Promtail is end-of-life); reads Docker logs via the socket |
| Dashboards | Grafana | Humans verify what agents claim |

Rejected for now: Tempo (tracing): `request_id` in logs covers cross-service correlation at lower
cost. Elasticsearch/ELK: too heavy for this machine. cAdvisor: the Docker API (Day 2 MCP tool) gives
container restarts and stats without another container.

## Consequences
- Agents get two query languages (PromQL, LogQL) through MCP tools.
- Scrape interval is 5s (production is often 15–30s) so incidents are detected fast in demos.
