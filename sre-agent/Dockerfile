# The AI SRE: the LangGraph team, the webhook and the approval page (sre_agent/server.py).
# It has NO Docker access: fixes go through the fixer container.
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
COPY sre_agent ./sre_agent
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" \
    SERVER_HOST=0.0.0.0

# Never run as root
RUN useradd --create-home --uid 1000 agent
USER agent

EXPOSE 8080
CMD ["sre-agent-server"]
