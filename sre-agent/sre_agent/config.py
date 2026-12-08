"""Settings of the agent. Defaults work on your machine; Docker overrides them with env variables."""

import os

# Ollama runs the local models on your GPU (free). In Docker: http://host.docker.internal:11434
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

# Which model the agents use. qwen2.5:7b is good at calling tools and fits in 8 GB of GPU memory.
AGENT_MODEL = os.getenv("AGENT_MODEL", "qwen2.5:7b")

# The 3 MCP tool servers ("the doctor's eyes"). In Docker: http://metrics-mcp:8101/mcp etc.
METRICS_MCP_URL = os.getenv("METRICS_MCP_URL", "http://localhost:8101/mcp")
LOGS_MCP_URL = os.getenv("LOGS_MCP_URL", "http://localhost:8102/mcp")
PLATFORM_MCP_URL = os.getenv("PLATFORM_MCP_URL", "http://localhost:8103/mcp")
