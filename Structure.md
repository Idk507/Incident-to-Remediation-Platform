# Repository Structure and Build Order

This repository is implemented in phases. Directories are added when their owner phase begins, avoiding nonfunctional placeholders.

```text
apps/api/                  FastAPI control-plane API (Phase 0)
apps/worker/               Durable workflow workers (later phase)
apps/codex-runner/         Isolated agent runtime process (later phase)
apps/web/                  Incident and review UI (later phase)
packages/domain/           Domain models and contracts
packages/workflow/         Deterministic state machine
packages/codex_adapter/    Platform-owned Codex integration boundary
packages/policy/           Authorization and action policy
packages/integrations/     GitHub and observability provider adapters
packages/contracts/        API and event schemas
mcp/                       Narrow domain tools for Codex
migrations/                Alembic database migrations
tests/                     Unit, integration, contract, security, and E2E tests
docs/                      Requirements, architecture, ADRs, and progress evidence
infrastructure/            Deployment and operational resources (later phase)
```

Phase 0 implements the API foundation and migration setup. Later phase directories should be introduced alongside working code and their acceptance gates.
