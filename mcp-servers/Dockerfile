# One image for all 4 MCP tool servers; docker-compose picks the server via the start command
# (sre-mcp-metrics, sre-mcp-logs, sre-mcp-platform or sre-mcp-knowledge). Same recipe as target-app/Dockerfile.
FROM python:3.12-slim

# uv: fast Python package manager. Copying the binary avoids installing it with pip.
COPY --from=ghcr.io/astral-sh/uv:0.8.14 /uv /bin/uv

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Install dependencies first (cached layer: only rebuilt when pyproject/uv.lock change)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Then our code (changes often, cheap layer)
COPY sre_mcp ./sre_mcp
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" \
    MCP_HOST=0.0.0.0

# Never run as root: these servers only read
RUN useradd --create-home --uid 1000 mcpuser
USER mcpuser

EXPOSE 8101 8102 8103 8104
CMD ["sre-mcp-metrics"]
