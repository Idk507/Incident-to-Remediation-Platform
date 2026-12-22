# Implementation Progress

## 2026-12-21 — Phase 0 foundation and Phase 1 incident core

**Status:** Phase 0 and Phase 1 gates passed. A read-only Codex app-server investigation PoC is implemented; its full Phase 4 gate and Phases 2–3 remain open.

**Implemented:** Python 3.12 project and lockfile; FastAPI factory; validated configuration; liveness/readiness endpoints with bounded DB checks; async SQLAlchemy engine/session factory; Alembic; typed API errors; correlation IDs; structured redacting logs; OpenTelemetry FastAPI spans; PostgreSQL Compose service; CI; basic architecture/ADRs; durable workflow protocol boundary; and focused tests.

**Commands and results:**

- `uv sync --locked` — passed.
- `uv run ruff format --check apps tests migrations` — passed.
- `uv run ruff check .` — passed.
- `uv run mypy apps/api/src` — passed.
- `uv run pytest` — 7 passed; 86.13% line/branch coverage, above the 65% threshold.
- `uv audit --locked` — passed; no known vulnerabilities in 66 packages. The initial audit found pytest advisories, so pytest was upgraded to 9.2.0 and pytest-asyncio to 1.5.0.
- `ITR_DATABASE_URL=postgresql+asyncpg://itr:itr_dev_only@127.0.0.1:55432/itr uv run alembic upgrade head` — passed against the Compose PostgreSQL 16 service.
- `uv run alembic upgrade head` — passed with the existing local `.env` configuration (SQLite). Existing `.env` contents were not read or changed.
- Started the API locally and called `/health/live` and `/health/ready` — both returned successful responses.
- Started the API test client against Compose PostgreSQL; liveness and readiness both returned 200/ready.

**Phase 1 implementation:** Tenant, user, service, repository, incident, transition, investigation, audit, and outbox models; tenant-scoped migrations; explicit incident state machine; create/list/get/transition endpoints; idempotency and source-event deduplication; OIDC JWT validation with tenant membership and role enforcement; denied-action and duplicate auditing; transactional outbox writes. Development header authentication is explicitly development-only and production is the default.

**Phase 1 verification:**

- `uv run ruff format --check apps tests migrations scripts` — passed.
- `uv run ruff check .` — passed.
- `uv run mypy apps/api/src` — passed.
- `uv run pytest -q` — 16 passed, 1 PostgreSQL-only concurrency test skipped; 79.39% coverage.
- `ITR_TEST_DATABASE_URL=postgresql+asyncpg://itr:itr_dev_only@127.0.0.1:55432/itr uv run pytest -q tests/unit/test_incidents.py` — 8 passed, including serialized concurrent status updates; 76.31% suite coverage.
- `uv audit --locked` — passed; no known vulnerabilities across 70 resolved packages.
- `ITR_DATABASE_URL=postgresql+asyncpg://itr:itr_dev_only@127.0.0.1:55432/itr uv run alembic upgrade head` — passed against PostgreSQL 16.
- Independent Phase 1 security review — no remaining high or medium findings.

The test DB URL is deliberately opt-in. The full suite’s skip is expected without that variable; the PostgreSQL integration test was run explicitly and passed.

The Compose service maps to host port `55432` because the common host port `5432` was already occupied. This avoids disturbing the existing local service.

## 2026-12-21 — Codex harness rebuild

**Implemented:** Replaced the one-shot runner with the pinned `openai-codex==0.179.0` async SDK lifecycle: persistent app-server threads, streamed and durable events, resume, interrupt, and bounded startup recovery. Added the per-workspace `AGENTS.md` policy, the `incident-triage` skill passed as `SkillInput`, and two project-scoped read-only Codex subagents. The tenant-scoped MCP server exposes incident, signed CI, stored observability, workspace knowledge, and bounded workspace-file reads with audit records. Added a signed GitHub Actions failure webhook, persisted evidence/hypothesis provenance, and bounded evidence context passed into each Codex turn. The Docker profile is resource-bounded, non-root, read-only, and drops all capabilities; bubblewrap fails closed unless its isolation probe succeeds. See [ADR-001](adr/ADR-001-codex-runtime-boundary.md).

**Verification:** Latest full suite with PostgreSQL configured: 27 passed; Ruff, mypy, and `uv audit --locked` passed. Alembic 0007 passed on PostgreSQL and SQLite. A bounded evidence assessment stays insufficient until it has both supporting and contradicting links. The rebuilt live container is healthy; a fresh investigation completed with collaboration events and audited workspace-file, incident, knowledge, and observability reads. Earlier live checks covered sandbox, SSE, resume, and interrupt.

Custom Codex subagents are explicitly enabled and required. A completed turn without a collaboration event is marked failed rather than silently accepted. The latest live investigation emitted collaboration and subagent activity events.

**Limits:** The application-owned read-only MCP tools are explicitly approved; all other tools remain denied. Local GitHub App registration, secret-manager wiring, external observability provider access, write-enabled remediation, real PR creation, and multi-replica recovery require credentials or infrastructure not present in this workspace.
