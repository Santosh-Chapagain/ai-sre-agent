# Handoff for the next chat (updated 2026-12-08, Day 3 of 8)

Read this first in a new chat. It says where the project stands, how we work, and what to do next.

## 1. The project in one minute

"AI SRE – Autonomous Incident Response System". A resume-grade project: a LangGraph multi-agent team
that investigates and fixes incidents in a small shop app, using MCP tools, RAG (Day 4), human approval, evals.

Hospital picture (the user likes this, keep using it):
- ShopLite (target-app/) = the patient: gateway, orders, inventory, payments, Postgres, Redis
- Prometheus, Loki, Grafana, Alertmanager (infra/) = the monitors
- deployctl (ops/) = the medicine record: deploy, config change, rollback, history in Postgres db "cicd"
- ops/scenarios/*.yaml = drill sheets: make the patient sick on purpose (trigger, signals, hidden answer, reset)
- mcp-servers/ = the doctor's eyes (read-only tools)
- sre-agent/ = the doctors: triage nurse, 3 specialists, chief; consent form (ask_human); surgery (action); check-up (verify)

## 2. How to work with this user (important)

- First project of this size. Explain in very simple words with analogies. Long technical explanations were "too complex".
- Build in small steps. BEFORE coding: explain the plan and the files, wait for OK ("don't blast random code";
  the user wants full control of core parts). Then build, test, ask before the next step.
- Plain readable code, no compact tricks. The user rejected a hand-made agent loop and a "single-agent baseline"
  as too complex: ONE FILE PER AGENT, agent.py = ONLY the graph (nodes, edges, conditions).
- After each finished step, update the Word guide (see section 7) and this file.
- The user does all git commits. Never commit.
- Don't stop the user's other containers (Twenty CRM uses port 3000; Grafana is on 3001).
- Keep .env out of git. docs/ stays private until the project is done (user manages .gitignore).
- Budget: OpenAI $5 only + local Ollama (qwen2.5:7b, llama3.1:8b, phi4-mini). 16 GB RAM, RTX 4060 8 GB.

## 3. Progress

| Day | Status |
|---|---|
| Day 1: ShopLite + monitoring stack | done |
| Day 2: deployctl, scenarios, 3 MCP servers in Docker, sre-ask CLI, manual investigation | done |
| Day 3: LangGraph team + human approval + real rollback + verify | done (live incident fixed 2026-12-08) |
| Next | Alertmanager webhook, sre-agent in Docker, then Day 4 RAG |
| Day 5-8 | all 5 scenarios end to end, evals + model comparison + chaos tool (Day 6), dashboard/tracing (Day 7), CI/README/demo (Day 8) |

Scenarios (ops/scenarios/): bad-deploy (orders 1.1.0, KeyError on quantity 3), bad-config
(orders HTTP_TIMEOUT_S=0.05), db-connection-leak (orders 1.2.0), memory-leak (inventory 1.1.0, OOM),
redis-down (decoy deploy inventory 1.0.1, then `docker stop ai-sre-redis-1`). All fixes = rollback,
except redis-down = start redis.

Live state now: orders was rolled back by the agent to v1.0.1 (deployment #64, by sre-agent): healthy, no incident.
To test again: `cd ops; uv run deployctl deploy orders 1.1.0` (bad-deploy). Errors start within a minute.

## 4. MCP servers (mcp-servers/, MCP Python SDK v2.3.0)

Docker compose services metrics-mcp 8101, logs-mcp 8102, platform-mcp 8103 (path /mcp, 127.0.0.1 only).
Rebuild after code changes: `docker compose up -d --build metrics-mcp logs-mcp platform-mcp`.
Ask one tool by hand: `cd mcp-servers; uv run sre-ask` (list), `uv run sre-ask help <tool>`, `uv run sre-ask <tool> name=value`.

| Server | Tools |
|---|---|
| metrics | get_active_alerts, get_service_health, get_dependency_health, get_resource_usage, query_promql |
| logs | get_error_logs, search_logs, trace_request |
| platform | get_recent_changes, get_container_status, get_service_map |

Facts: tools treat `service=""` as all services (small models send it). OOM detection uses Prometheus memory peak +
restart, not Docker's OOMKilled flag. platform-mcp reaches Docker only through docker-proxy (read-only, POST=0).
serve.py adds a host allow-list (unknown host = 421). SDK v2: `from mcp.server import MCPServer`; errors the LLM
should see subclass ToolError.

## 5. The agent (sre-agent/, LangGraph 1.x, langchain 1.x, langchain-mcp-adapters, langchain-ollama)

Run: `cd sre-agent; uv run python -m sre_agent.agent "HighErrorRate is firing for service=gateway"`
(it pauses and asks `Approve? (yes/no)`). Test one agent alone: `uv run python -m sre_agent.agents.<name>`.

```
START -> triage -(alert active?)-> [metrics, logs, changes] in parallel -> chief -> ask_human
ask_human -(yes)-> action -> verify -(fixed)-> END ; not fixed -> triage (max 2 rounds) ; no -> END
```

| File | Job |
|---|---|
| sre_agent/config.py | OLLAMA_BASE_URL, AGENT_MODEL (qwen2.5:7b), the 3 MCP URLs |
| sre_agent/llm.py | get_llm(): ChatOllama temperature=0, num_ctx=16384, num_predict=1024 |
| sre_agent/tools.py | MultiServerMCPClient (streamable_http); load_tools(names) gives each agent only its tools |
| sre_agent/state.py | IncidentState TypedDict (total=False): the "patient file", one owner per field |
| sre_agent/agents/triage_agent.py | get_active_alerts + get_service_map; writes alert_active, focus_service (deepest service in call chain) |
| sre_agent/agents/metrics_agent.py | health, dependency, resources; window 5m; "A -> B means A calls B" |
| sre_agent/agents/logs_agent.py | get_error_logs (15m), search_logs, trace_request |
| sre_agent/agents/changes_agent.py | get_recent_changes (24h), get_container_status |
| sre_agent/agents/chief_agent.py | no tools; ALLOWED_ACTIONS = rollback <4 app services>, start redis/postgres, none; _action_from() |
| sre_agent/actions.py | COMMANDS table: rollback -> `uv run deployctl rollback X --by sre-agent` in ops/; start -> `docker compose start X`. No shell. Unknown = REFUSED |
| sre_agent/agent.py | ONLY the graph: ask_human (interrupt), take_action, verify (polls alerts every 20 s, max 180 s), conditions is_alert_real / is_approved / is_fixed, InMemorySaver checkpointer, investigate() loop resumes with Command(resume=answer) |

Each specialist = TOOLS list + INSTRUCTIONS + node using `langchain.agents.create_agent` (recursion_limit 15) + a test in `__main__`.
(`create_react_agent` is deprecated in LangGraph v1.)

Results 2026-12-08 on bad-deploy: correct root cause (orders KeyError after deploy #63), victim gateway, action
rollback orders, confidence high. Specialists in parallel ~41 s vs ~115 s one by one. With "yes": rollback took
~14 s, verify saw alerts clear after ~47 s, total ~2 min, fixed=True.

Lessons: PowerShell pipe adds \ufeff before text ("yes" was read as "no"); ask_human strips it.
Unclear human answer = no; unclear triage answer = investigate anyway.

## 6. Next steps, in order

1. Alertmanager webhook: small HTTP server in sre-agent (POST /webhooks/alertmanager on 8080, already set in
   infra/alertmanager/alertmanager.yml) that starts investigate() for a firing alert. Approval must then come
   from somewhere other than the terminal (simple web page or CLI that resumes the thread_id; needs a lasting
   checkpointer, e.g. Postgres saver). Explain the plan to the user first.
2. sre-agent in Docker (reach Ollama at host.docker.internal:11434; MCP servers by compose name; deployctl needs docker access, so think about safety: the action runner is the only part that may change things).
3. Day 4: RAG over runbooks and past incidents (pgvector).
4. Optional ideas the user may want: confidence score, a "look again" loop, model comparison, automated tests.

## 7. Word guide

- Content lives in docs/guide/build-guide.js (docx npm library). Output: docs/guide/AI-SRE-Project-Guide.docx (19 pages).
- Build: `$env:NODE_PATH="C:\Users\Acer\AppData\Local\Temp\claude\s\008204639217\scratchpad\node_modules"; node docs/guide/build-guide.js`.
  If that folder is gone, `npm install docx` in a scratch folder.
- Check it: export to PDF with Word COM (DisplayAlerts = 0, in a Start-Job with a timeout; Word can hang), then
  render pages with `uv run --with pymupdf python` and look at the images.
- Sections: 1 pitch, 2 big picture, 3 stack, 4 repo map, 5-9 Parts 1-5 (ShopLite, observability, deployctl,
  scenarios, MCP), 10 Part 6 AI team, 11 how to run, 12 glossary, 13 recruiter Q&A, 14 problems solved, 15 roadmap.
  Title line says "Last updated: ...": change it each update.

## 8. Uncommitted work right now

Modified: mcp-servers/sre_mcp/logs_server.py, metrics_server.py, platform_server.py (empty service = all), docs/*.
New: the whole sre-agent/ folder.
The user will commit when ready.
