FROM ghcr.io/astral-sh/uv:0.11.32 AS uv
FROM python:3.12-slim

COPY --from=uv /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CODEX_HOME=/codex-home \
    HOME=/home/codex

RUN apt-get update \
    && apt-get install -y --no-install-recommends bubblewrap ca-certificates git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin codex \
    && mkdir -p /app /workspace /codex-home \
    && chown -R codex:codex /app /workspace /codex-home

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY apps/api/src ./apps/api/src
COPY packages/codex_adapter/src ./packages/codex_adapter/src
COPY migrations ./migrations
COPY scripts ./scripts
COPY alembic.ini ./
RUN uv sync --locked --no-dev
COPY codex/config.toml /codex-home/config.toml
RUN chown codex:codex /codex-home/config.toml

USER 10001:10001
EXPOSE 8000
CMD ["uv", "run", "--locked", "--no-sync", "python", "-m", "uvicorn", "itr_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
