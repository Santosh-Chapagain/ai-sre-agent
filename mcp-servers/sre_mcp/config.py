"""Where the tool servers find their data sources, and where they listen.

Defaults point at localhost, so you can run a server straight on your machine.
In Docker, docker-compose.yml overrides the URLs with container names (http://prometheus:9090).
"""

import os

# Data sources (read-only)
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100")
# Deploy history written by deployctl (Postgres database "cicd"). Only ever read.
CICD_DSN = os.getenv(
    "CICD_DSN",
    f"postgresql://{os.getenv('POSTGRES_USER', 'shoplite')}:{os.getenv('POSTGRES_PASSWORD', 'shoplite')}"
    "@localhost:5433/cicd",
)
# RAG: the knowledge base (runbooks, past incidents) in Postgres database "knowledge" (pgvector).
# LangChain's PGVector wants the "postgresql+psycopg://" form of the address.
KNOWLEDGE_DB_URL = os.getenv(
    "KNOWLEDGE_DB_URL",
    f"postgresql+psycopg://{os.getenv('POSTGRES_USER', 'shoplite')}:{os.getenv('POSTGRES_PASSWORD', 'shoplite')}"
    "@localhost:5433/knowledge",
)
# Runbook files (markdown). In Docker the knowledge/ folder is mounted here.
RUNBOOKS_DIR = os.getenv("RUNBOOKS_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "knowledge", "runbooks"))
# Embeddings: Ollama's nomic-embed-text makes a 768-number "meaning fingerprint" of a text
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")

# Docker Compose project whose containers the platform server may look at (docker-compose.yml: name)
COMPOSE_PROJECT = os.getenv("COMPOSE_PROJECT", "ai-sre")
# Containers that are part of our test lab, not of the "company": the agent never sees them
# ...nor the AI SRE's own containers (these tool servers and the Docker gatekeeper)
HIDDEN_CONTAINERS = {"loadgen", "metrics-mcp", "logs-mcp", "platform-mcp", "docker-proxy"}
# The only container settings the agent may see. Others (e.g. DATABASE_URL) can hold passwords.
VISIBLE_SETTINGS = ("APP_VERSION", "DB_POOL_SIZE", "HTTP_TIMEOUT_S")
# Prometheus job name of the application being watched (prometheus.yml: job_name)
APP_JOB = os.getenv("APP_JOB", "shoplite")
# Memory limit of each app container (docker-compose.yml: mem_limit). Above it = OOM kill.
APP_MEMORY_LIMIT_BYTES = int(os.getenv("APP_MEMORY_LIMIT_MB", "256")) * 1024 * 1024

# Where each MCP server listens (Streamable HTTP, path /mcp)
HOST = os.getenv("MCP_HOST", "127.0.0.1")
# Host names a request may be addressed to (see serve.py). Compose adds the container names.
ALLOWED_HOSTS = os.getenv("MCP_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
METRICS_PORT = int(os.getenv("METRICS_MCP_PORT", "8101"))
LOGS_PORT = int(os.getenv("LOGS_MCP_PORT", "8102"))
PLATFORM_PORT = int(os.getenv("PLATFORM_MCP_PORT", "8103"))
KNOWLEDGE_PORT = int(os.getenv("KNOWLEDGE_MCP_PORT", "8104"))

# Every call to a data source gives up after this many seconds
HTTP_TIMEOUT_S = 10.0
