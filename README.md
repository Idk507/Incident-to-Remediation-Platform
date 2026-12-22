# Incident-to-Remediation Platform

A governed workflow for investigating GitHub CI and service incidents, verifying code remediations in isolated workspaces, and creating reviewable pull requests. The application owns workflow and authority; Codex provides agent execution behind an adapter.

## Current status

This repository contains a read-only incident investigation PoC built on the official OpenAI Codex app-server Python SDK. See [`todo.md`](todo.md) for scope and remaining gates, [`docs/requirements.md`](docs/requirements.md) for requirements, and [`docs/progress.md`](docs/progress.md) for executed verification.

## Quick start

Requires Python 3.12 and `uv`.

```shell
uv sync --locked
docker compose up -d postgres
```

Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell, or `cp .env.example .env` in Bash), then run:

```shell
uv run alembic upgrade head
uv run python scripts/dev_seed.py
uv run uvicorn itr_api.main:app --app-dir apps/api/src --reload
```

Open `http://127.0.0.1:8000/health/live` and `/health/ready`. Set `ITR_DATABASE_URL` in `.env` to the URL shown in `.env.example` (host port 55432).

## Development checks

```powershell
uv run pytest
uv run ruff format --check apps tests migrations
uv run ruff check .
uv run mypy apps/api/src
uv audit --locked
```

The default `.env.example` URL uses local PostgreSQL. For lightweight API tests, tests configure isolated SQLite databases. Never put credentials in tracked files; `.env` is ignored.

Incident routes require `X-Tenant-ID` and `X-Actor-ID` only when `ITR_ENV=development`; the seed command prints the local IDs. Other environments require an RS256 OIDC bearer token, configured issuer/audience/JWKS settings, and a matching tenant membership in PostgreSQL. Do not expose the development mode to untrusted networks.

## Codex app-server PoC

The `POST /api/v1/incidents/{incident_id}/investigations` route starts a persisted Codex app-server thread through the official Python SDK. The Codex profile runs in a resource-bounded Linux container with a read-only workspace, bubblewrap preflight, and deny-all turn approvals. Its application-owned MCP server exposes scoped incident, signed CI, stored observability, knowledge, and bounded workspace-file reads. The workspace supplies an `AGENTS.md` policy, two read-only subagents, and an `incident-triage` skill. Start it with `docker compose --profile codex up --build api-codex-poc` after setting `ITR_CODEX_AUTH_FILE` to a supported Codex `auth.json` path.

The API provides persisted investigation status, SSE event replay, resume, and interruption endpoints, plus bounded startup recovery for interrupted turns. MCP reads write audit records. The signed GitHub Actions webhook maps provisioned repository IDs to tenants and deduplicates by signed repository/run IDs. Evidence and hypothesis provenance is persisted and supplied to Codex as bounded untrusted context. The PoC remains read-only and does not edit code, create pull requests, or deploy. See [Codex harness research](docs/research/codex-harness.md), [GitHub webhook contract](docs/research/github-webhook-local.md), and [progress](docs/progress.md).

