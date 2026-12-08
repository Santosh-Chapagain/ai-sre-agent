# Handoff for the next chat (updated 2026-12-08, Day 4 of 8)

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
| Day 3: Alertmanager webhook + approval web page | done (fully automatic incident, one click, 2026-12-08) |
| Day 3: chief incident report + sre-agent and fixer in Docker | done (automatic incident in Docker, one click, deployment #76) |
| Day 4 (in progress) | runbooks written, incident memory table, basic RAG search works (see section 5b) |
| Next | knowledge-mcp server, librarian agent, past-incident search |
| Day 5-8 | all 5 scenarios end to end, evals + model comparison + chaos tool (Day 6), dashboard/tracing (Day 7), CI/README/demo (Day 8) |

Scenarios (ops/scenarios/): bad-deploy (orders 1.1.0, KeyError on quantity 3), bad-config
(orders HTTP_TIMEOUT_S=0.05), db-connection-leak (orders 1.2.0), memory-leak (inventory 1.1.0, OOM),
redis-down (decoy deploy inventory 1.0.1, then `docker stop ai-sre-redis-1`). All fixes = rollback,
except redis-down = start redis.

Live state now: orders was rolled back by the agent (in Docker, via the fixer) to v1.0.1 (deployment #76, by sre-agent): healthy, no incident.
Alertmanager re-sends the same alert only after 1 h (repeat_interval), so a new test needs the old alert resolved first.
To test again: `cd ops; uv run deployctl deploy orders 1.1.0` (bad-deploy). Errors start within a minute.

## 4. MCP servers (mcp-servers/, MCP Python SDK v2.3.0)

Docker compose services metrics-mcp 8101, logs-mcp 8102, platform-mcp 8103, knowledge-mcp 8104 (path /mcp, 127.0.0.1 only).
Rebuild after code changes: `docker compose up -d --build metrics-mcp` then `docker compose up -d logs-mcp platform-mcp knowledge-mcp`.
Ask one tool by hand: `cd mcp-servers; uv run sre-ask` (list), `uv run sre-ask help <tool>`, `uv run sre-ask <tool> name=value`.

| Server | Tools |
|---|---|
| metrics | get_active_alerts, get_service_health, get_dependency_health, get_resource_usage, query_promql |
| logs | get_error_logs, search_logs, trace_request |
| platform | get_recent_changes, get_container_status, get_service_map |
| knowledge | search_runbooks, search_past_incidents (RAG, see 5b) |

Facts: tools treat `service=""` as all services (small models send it). OOM detection uses Prometheus memory peak +
restart, not Docker's OOMKilled flag. platform-mcp reaches Docker only through docker-proxy (read-only, POST=0).
serve.py adds a host allow-list (unknown host = 421). SDK v2: `from mcp.server import MCPServer`; errors the LLM
should see subclass ToolError.

## 5. The agent (sre-agent/, LangGraph 1.x, langchain 1.x, langchain-mcp-adapters, langchain-ollama)

Runs in Docker: compose services `sre-agent` (127.0.0.1:8080, approval page http://localhost:8080, non-root, NO Docker
access) and `fixer` (127.0.0.1:8090, root, holds /var/run/docker.sock, repo mounted at /repo:ro + ./runtime rw).
Only Ollama runs on Windows (host.docker.internal:11434). Alertmanager calls http://sre-agent:8080/webhooks/alertmanager.
Rebuild after code changes: `docker compose up -d --build sre-agent fixer`. Logs: `docker compose logs -f sre-agent`.
Self-check: `docker compose exec sre-agent python -m sre_agent.selfcheck` (Ollama, 11 tools, fixer).
Reload Alertmanager config: POST http://localhost:9093/-/reload.
Run once in the terminal (Windows, uses fixer on localhost:8090): `cd sre-agent; uv run python -m sre_agent.cases "HighErrorRate is firing for service=gateway"`.
Running the server on Windows instead: stop the container, set the Alertmanager URL to host.docker.internal:8080.
Test one agent alone: `uv run python -m sre_agent.agents.<name>`.

fixer/ (fixer.py, Dockerfile, Dockerfile.dockerignore; built from the project root because it needs ops/):
POST /run {"action": ...} -> COMMANDS: rollback X = `deployctl rollback X --by sre-agent`; start redis/postgres =
`docker compose -f /repo/docker-compose.yml --project-directory /repo start X`. Unknown = REFUSED; any Origin header = 403.
ops/cicd/config.py: REPO_ROOT from env (fixer sets /repo). Known side effect: after a fixer rollback, Compose's config
hash differs (/repo vs D:\...), so the next `docker compose up -d` from Windows recreates that service once (harmless).
Page times are UTC (container has no TZ).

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
| sre_agent/agents/chief_agent.py | no tools; ALLOWED_ACTIONS = rollback <4 app services>, start redis/postgres, none. Writes an INCIDENT REPORT: What happened / Root cause / Why it happens / Impact / Victims / Evidence / Immediate fix (safe list) / Permanent fix (advice for engineers) / Prevention / Confidence. Honesty rules (only from evidence, "likely", "unknown"). _action_from() reads "Immediate fix:" |
| sre_agent/actions.py | run_action(action): POST to the fixer (FIXER_URL, default localhost:8090; in Docker http://fixer:8090). No commands run here |
| sre_agent/selfcheck.py | Checks Ollama + model, all MCP tools, fixer refuses a fake action. Changes nothing |
| sre_agent/agent.py | ONLY the graph: ask_human (interrupt), take_action, verify (polls alerts every 20 s, max 180 s), conditions is_alert_real / is_approved / is_fixed, InMemorySaver checkpointer |
| sre_agent/cases.py | Case manager: one GRAPH, CASES dict, Case dataclass (status investigating / waiting_for_approval / fixing / closing / done / failed). start(alert) = background task, ONE open case at a time (later alerts go to case.other_alerts). run_until_pause(), resume(case, answer) with Command(resume=...). investigate_in_terminal() for tests |
| sre_agent/server.py | FastAPI on 127.0.0.1:8080 (SERVER_HOST/PORT in config.py): POST /webhooks/alertmanager (firing starts a case, resolved ignored, replies at once), GET / approval page (refresh 5 s, html.escape everything), POST /cases/{id}/approve and /reject (Origin check = 403 from other sites; 409 if not waiting; 404 unknown), GET /cases JSON |

Each specialist = TOOLS list + INSTRUCTIONS + node using `langchain.agents.create_agent` (recursion_limit 15) + a test in `__main__`.
(`create_react_agent` is deprecated in LangGraph v1.)

Results 2026-12-08 on bad-deploy: correct root cause (orders KeyError after deploy #63), victim gateway, action
rollback orders, confidence high. Specialists in parallel ~41 s vs ~115 s one by one. With "yes": rollback took
~14 s, verify saw alerts clear after ~47 s, total ~2 min, fixed=True.

Webhook run 2026-12-08 (no typing): bad deploy -> alert call after ~90 s -> case started (gateway alert first,
orders noted) -> triage focus orders -> chief rollback orders at +53 s -> user clicked Approve -> deployment #70
-> verify fixed=True at +127 s. Weak spot: chief listed inventory and payments as victims too (only gateway is).

Lessons: PowerShell pipe adds \ufeff before text ("yes" was read as "no"); ask_human strips it.
Unclear human answer = no; unclear triage answer = investigate anyway.
Cases live in memory (InMemorySaver): a server restart forgets paused cases. A lasting checkpointer (Postgres) is a later option.

## 5b. Day 4 RAG (in progress)

- knowledge/runbooks/: 8 markdown files, symptom-based (one per alert: high-error-rate, high-latency, service-down,
  db-pool-saturated, high-memory, cache-errors) + generic-investigation.md + remediation-policy.md. Sections:
  What it means / Possible causes / How to tell the causes apart / Safe first aid / Escalate / After. They contain
  NO scenario answers (no versions, no KeyError...): the agent must still find the cause from evidence.
- sre-agent/sre_agent/memory.py (~35 lines, simplified on the user's request, no SQL): every finished case is
  one LangChain Document in PGVector, collection "incidents" (same database and tables as the runbooks).
  Text (embedded) = "Alert: ..." + chief's report; metadata = case_id, focus_service, fix_action, outcome.
  ids=[case_id] so saving the same case again updates it. cases.py remember() calls save_incident(case.id,
  case.alert, state, failed) in a thread; errors only printed. Tested on Windows and inside the sre-agent
  container (test rows deleted, so the memory is empty now). Database "knowledge" + vector extension are created by
  infra/postgres/init/01-init.sql (only on a fresh volume; it already exists here).
- mcp-servers/sre_mcp/knowledge.py: BASIC RAG, kept deliberately simple (~50 lines, the user rejected a 150-line
  hand-made version). LangChain pieces only: MarkdownHeaderTextSplitter (# title, ## section) then
  RecursiveCharacterTextSplitter(800, 100) -> OllamaEmbeddings(nomic-embed-text) -> PGVector (collection "runbooks",
  pre_delete_collection=True; LangChain's own tables langchain_pg_collection / langchain_pg_embedding) ->
  similarity_search_with_relevance_scores (cosine, 1.0 = same meaning). No nomic search_query/search_document
  prefixes (add back only if evaluation shows a need). config.py: KNOWLEDGE_DB_URL (postgresql+psycopg://...).
  Commands (mcp-servers/): `uv run sre-knowledge-load` (56 chunks), `uv run sre-knowledge-search "question"`.
  search_past_incidents(question, k=3): same search on collection "incidents" (written by sre-agent memory.py).
  Test with 2 fake incidents (deleted after): right incident 0.77-0.78, wrong one 0.48-0.54 (close to 0.55!),
  cake 0.30-0.34. Incidents may need their own threshold: decide with the retriever eval.
- mcp-servers/sre_mcp/knowledge_server.py: 4th MCP server "shoplite-knowledge", port 8104, compose service
  knowledge-mcp (same sre-mcp image; KNOWLEDGE_DB_URL postgres:5432, OLLAMA_URL host.docker.internal:11434,
  ./knowledge mounted read-only at /knowledge, RUNBOOKS_DIR=/knowledge/runbooks; ~118 MB of 256 MB).
  Tools search_runbooks(question), search_past_incidents(question): MIN_SCORE 0.55 filter IN THE TOOL, text out
  ("[score 0.82] title / section" + chunk; "No runbook fits..." / "No similar past incident." when nothing passes).
  sre-ask knows all 4 servers. Load runbooks in Docker: `docker compose exec knowledge-mcp sre-knowledge-load`.
  Tested 2026-12-08: redis question -> 3 CacheErrors chunks 0.78-0.82; cake -> "No runbook fits"; empty memory ->
  "No similar past incident". sre-agent does NOT use these tools yet (librarian is the next step).
- Design decisions (user confirmed 2026-12-08): retrieved chunks go STRAIGHT into the chief's prompt (chief = the
  generator, no summarizing LLM). Librarian = plain Python node (no LLM): builds query from alert + focus service +
  findings, calls both search tools via knowledge-mcp, drops chunks below threshold, writes state["knowledge"].
  Chief rule: evidence beats the library. RAG eval = retriever only (Hit@3, MRR, negative rejection, optional
  DeepEval contextual metrics); faithfulness / correctness are measured on the chief's report in the agent eval (Day 6).
- Test 2026-12-08: deploy errors -> HighErrorRate 0.70 (top 1); db pool -> DBPoolSaturated 0.80; redis down ->
  CacheErrors 0.82; restarting/OOM -> ServiceDown 0.78 + HighMemoryUsage 0.74; cake question -> 0.38 max.
  So a "nothing relevant" threshold around 0.55 looks right (confirm with the retrieval set).
- Evaluation decision (user): DeepEval, not RAGAS. Day 6: contextual relevancy/precision/recall, faithfulness,
  answer relevancy, GEval for root cause + action correctness (judge gpt-4o-mini), plus Hit@k/MRR/negative check.

## 6. Next steps, in order

1. Day 4 rest (explain each step first, wait for OK): small labelled retrieval set
   to pick the threshold, librarian agent (after the specialists, before the chief; state field knowledge_report),
   chief uses it, librarian saves DeepEval test cases. Test: a second incident finds the first.
2. Day 6 (user's decision): evaluate first, then improve weak spots, e.g. the logs agent should pass the stack-trace
   code line (`{1: 0, 2: 5}[quantity]`) so the chief can explain "why" deeper; chief sometimes names extra victims.
3. Optional ideas the user may want: confidence score, a "look again" loop, model comparison, automated tests.

## 7. Word guide

- Content lives in docs/guide/build-guide.js (docx npm library). Output: docs/guide/AI-SRE-Project-Guide.docx (22 pages).
- Build: `$env:NODE_PATH="C:\Users\Acer\AppData\Local\Temp\claude\s\008204639217\scratchpad\node_modules"; node docs/guide/build-guide.js`.
  If that folder is gone, `npm install docx` in a scratch folder.
- Check it: export to PDF with Word COM (DisplayAlerts = 0, in a Start-Job with a timeout; Word can hang), then
  render pages with `uv run --with pymupdf python` and look at the images.
- Sections: 1 pitch, 2 big picture, 3 stack, 4 repo map, 5-9 Parts 1-5 (ShopLite, observability, deployctl,
  scenarios, MCP), 10 Part 6 AI team, 11 how to run, 12 glossary, 13 recruiter Q&A, 14 problems solved, 15 roadmap.
  Title line says "Last updated: ...": change it each update.

## 8. Uncommitted work right now

Day 3 was committed by the user. Uncommitted Day 4 work: knowledge/ (runbooks), mcp-servers/sre_mcp/knowledge.py,
mcp-servers config.py + pyproject.toml + uv.lock, sre-agent memory.py + cases.py (remember) + config.py +
pyproject/uv.lock, infra/postgres/init/01-init.sql (knowledge database), docker-compose.yml, docs/*. The user will commit when ready.
