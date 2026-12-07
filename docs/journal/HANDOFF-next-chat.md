# Handoff for the next chat (written 2026-12-06, Day 2 of 8)

Read this first in a new chat. It says where the project stands, how we work, and what to do next.

## 1. The project in one minute

"AI SRE – Autonomous Incident Response System". A resume-grade project: an AI agent (LangGraph, Day 3+)
that investigates incidents in a small shop app, using MCP tools, RAG, human approval, evals.

Hospital picture (the user likes this, keep using it):
- ShopLite (target-app/) = the patient: gateway, orders, inventory, payments, Postgres, Redis
- Prometheus, Loki, Grafana, Alertmanager (observability/) = the monitors
- deployctl (ops/) = the medicine record: deploy, config change, rollback, history in Postgres db "cicd"
- ops/scenarios/*.yaml = drill sheets: make the patient sick on purpose (trigger, signals, hidden answer, reset)
- mcp-servers/ = the doctor's eyes (read-only tools)
- the agent (Day 3) = the doctor

## 2. How to work with this user (important)

- First project of this size. Explain in very simple words with analogies. Long technical explanations were "too complex".
- Build in small steps: one tool or one failure at a time. Explain what and why, build, test, then ask before the next step.
- Plain readable code, no compact tricks.
- After each finished step, update the Word guide (see section 6).
- The user does all git commits. Never commit.
- Don't stop the user's other containers (Twenty CRM uses port 3000; Grafana is on 3001).
- Keep .env out of git. docs/ stays private until the project is done (user manages .gitignore).
- Budget: OpenAI $5 only + local Ollama (qwen2.5:7b, llama3.1:8b, phi4-mini). 16 GB RAM, RTX 4060 8 GB.

## 3. Progress

| Day | Status |
|---|---|
| Day 1: ShopLite + monitoring stack | done |
| Day 2: deployctl, scenarios, MCP servers | MCP servers done + in Docker; manual investigation left |
| Day 3: LangGraph agent | next |
| Day 4-8 | RAG runbooks, human-in-the-loop, evals, chaos tool (Day 6), deploy, polish |

Scenarios built (ops/scenarios/): bad-deploy (orders 1.1.0, KeyError on quantity 3), bad-config
(orders HTTP_TIMEOUT_S=0.05), db-connection-leak (orders 1.2.0), memory-leak (inventory 1.1.0, OOM),
redis-down (decoy deploy inventory 1.0.1, then `docker stop ai-sre-redis-1`). All fixes = rollback,
except redis-down = `docker start ai-sre-redis-1`.

## 4. MCP servers (mcp-servers/, MCP Python SDK v2.3.0)

They run in Docker (compose services metrics-mcp 8101, logs-mcp 8102, platform-mcp 8103; path /mcp). By hand: `cd mcp-servers; uv run sre-mcp-metrics` etc. (stop the container first, same port).

| Server | File | Tools | Status |
|---|---|---|---|
| metrics | sre_mcp/metrics_server.py (+ prometheus.py) | get_active_alerts, get_service_health, get_dependency_health, get_resource_usage, query_promql | done, tested |
| logs | sre_mcp/logs_server.py (+ loki.py) | get_error_logs, search_logs, trace_request | done, tested |
| platform | sre_mcp/platform_server.py (+ deploys.py, containers.py) | get_recent_changes, get_container_status, get_service_map | done, tested (incl. OOM) |

Shared helpers: sre_mcp/config.py (URLs, ports, hidden containers, visible settings), sre_mcp/formatting.py (time and number text).

SDK v2 facts: `from mcp.server import MCPServer` (FastMCP was renamed), `@mcp.tool()`,
`mcp.run(transport="streamable-http", host, port)`. Client: `from mcp import Client`, `async with Client(url)`,
`call_tool(name, args)`. Errors the LLM should see must subclass `ToolError` (mcp.server.mcpserver.exceptions);
other exceptions show only "Error executing tool X".

Tool design rules we follow: summarize don't dump; compare with 1 hour ago; code does math, LLM reasons
(UNUSUAL flags); limited inputs (Literal enums); docstring = prompt; errors the model can fix; log text is
untrusted (prompt-injection banner); read-only; no cheating (agent never sees /admin/faults, scenario files, source code).

Windows gotchas: psycopg async fails on Windows event loop, so we use sync psycopg + asyncio.to_thread.
PowerShell 5.1 breaks quotes in curl PromQL/LogQL, so test through Python scripts.
Test client script: C:\Users\Acer\AppData\Local\Temp\claude\s\008204639217\scratchpad\mcp_client_test.py
(args: URL TOOL JSON_ARGS). The scratchpad may be cleared; rewrite it if missing.

## 5. Next steps, in order

DONE 2026-12-07:
- get_service_map (platform tool 3): who calls whom from dependency_request_duration_seconds, DB/cache users, blast radius.
- OOM test passed. Two findings: (a) Docker added 256m swap, so the leak never crashed; fixed with
  `memswap_limit: 256m` in the compose app anchor. (b) Docker resets State.OOMKilled after a restart and its
  event history keeps only ~250 events, so get_container_status now uses Prometheus history:
  max_over_time(process_resident_memory_bytes[1h]) >= 90% of limit + changes(process_start_time_seconds[1h]) > 0
  = "likely an OOM kill". Leak speed ~24 MiB/min, OOM ~9 min after deploying inventory 1.1.0.
- containers.py only counts Compose-created containers (label oneoff=False); HIDDEN_CONTAINERS also hides
  the MCP servers and docker-proxy.
- MCP servers run in Docker: mcp-servers/Dockerfile (one image sre-mcp:local), compose services metrics-mcp,
  logs-mcp, platform-mcp on 127.0.0.1:8101-8103, non-root. sre_mcp/serve.py adds a host allow-list
  (MCP_ALLOWED_HOSTS; unknown host = 421). platform-mcp reaches Docker only via docker-proxy
  (tecnativa/docker-socket-proxy:v0.4.1, CONTAINERS=1, POST=0; stop request = 403, tested).
  Rebuild after code changes: `docker compose up -d --build metrics-mcp logs-mcp platform-mcp`.
- Word guide updated (15 pages) with platform tools, Docker safety, 3 new problems solved.

NEXT:
1. **User investigates an incident by hand** with only the MCP tools (MCP Inspector:
   `npx @modelcontextprotocol/inspector`, or the client script). Proves the tools are enough.
2. Optional: read-only Postgres user for "cicd" (today: read-only transaction with the app user).
3. Day 2 journal docs/journal/day-02.md.
4. Then Day 3: LangGraph agent using these 11 tools; agent webhook = http://sre-agent:8080/webhooks/alertmanager
   (already set in infra/alertmanager/alertmanager.yml).

## 6. Word guide

- Content lives in docs/guide/build-guide.js (docx npm library). Output: docs/guide/AI-SRE-Project-Guide.docx (15 pages).
- Build: `$env:NODE_PATH="<folder with node_modules/docx>"; node docs/guide/build-guide.js`.
  The old NODE_PATH was the scratchpad node_modules; if it's gone, `npm install docx` in a scratch folder.
- Check it: export to PDF with Word (COM, `DisplayAlerts = 0`, in a job with a timeout; Word COM can hang), then look at page images.
- Sections: pitch, big picture, stack, repo map, ShopLite, observability, deployctl, scenarios, MCP, how to run,
  glossary, recruiter Q&A, problems solved, roadmap. Title line says "Last updated: ...": change it each update.

## 7. Uncommitted work right now

Modified: docker-compose.yml, docs/guide/*, mcp-servers/pyproject.toml, config.py, formatting.py, uv.lock.
New: mcp-servers/Dockerfile, .dockerignore, sre_mcp/containers.py, deploys.py, logs_server.py, loki.py, platform_server.py, serve.py.
The user will commit when ready.
