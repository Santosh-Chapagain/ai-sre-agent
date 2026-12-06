"""Where the tool servers find their data sources, and where they listen.

Defaults point at localhost, so you can run a server straight on your machine.
In Docker, docker-compose.yml overrides the URLs with container names (http://prometheus:9090).
"""

import os

# Data sources (read-only)
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
# Prometheus job name of the application being watched (prometheus.yml: job_name)
APP_JOB = os.getenv("APP_JOB", "shoplite")
# Memory limit of each app container (docker-compose.yml: mem_limit). Above it = OOM kill.
APP_MEMORY_LIMIT_BYTES = int(os.getenv("APP_MEMORY_LIMIT_MB", "256")) * 1024 * 1024

# Where each MCP server listens (Streamable HTTP, path /mcp)
HOST = os.getenv("MCP_HOST", "127.0.0.1")
METRICS_PORT = int(os.getenv("METRICS_MCP_PORT", "8101"))

# Every call to a data source gives up after this many seconds
HTTP_TIMEOUT_S = 10.0
