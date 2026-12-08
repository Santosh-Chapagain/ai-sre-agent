# The fixer: runs the 6 approved fixes (deployctl rollback, docker compose start).
# Built from the PROJECT ROOT (it needs ops/ for deployctl): see docker-compose.yml.
FROM python:3.12-slim

# uv: fast Python package manager. Docker CLI + compose plugin: copied from the official image
COPY --from=ghcr.io/astral-sh/uv:0.8.14 /uv /bin/uv
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# deployctl (the ops project) and its libraries, plus the small web server
COPY ops/pyproject.toml ops/uv.lock ./ops/
COPY ops/cicd ./ops/cicd
RUN cd ops && uv sync --frozen --no-dev && uv pip install --python .venv/bin/python "fastapi>=0.115" "uvicorn>=0.32"

COPY fixer/fixer.py ./fixer.py

# REPO_ROOT: the project folder is mounted here (compose file, releases, runtime/ state)
ENV PATH="/app/ops/.venv/bin:$PATH" \
    REPO_ROOT=/repo

# Runs as root on purpose: it holds the Docker socket, which is root-equivalent anyway.
# Its safety comes from the fixed action list, no shell, and no port for browsers.
EXPOSE 8090
CMD ["python", "fixer.py"]
