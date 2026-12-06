# One image for all ShopLite services; docker-compose picks the service via the start command.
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

# Then the source code (changes often, cheap layer)
COPY shoplite ./shoplite
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"

# Never run app containers as root
RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "shoplite.gateway:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
